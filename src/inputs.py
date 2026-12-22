"""Loads every input into a DataFrame with a fixed schema.

Assets come from NetBox. The default is NetBox's own table export (Devices
and Racks lists, Export > Current view) saved as CSV, with at least the
columns in NETBOX_DEVICE_COLUMNS / NETBOX_RACK_COLUMNS visible. The optional
live adapter (src/netbox_adapter.py) returns exactly the same schema, so the
rest of the tool can't tell the two apart.

Everything else (commissioning records, punch list, capacity, gate targets,
waivers) lives in plain CSV files keyed to NetBox IDs. Nothing is written
back to NetBox.

The rules only see rows they recognise, so a value they don't know would be
skipped and the hall could pass. Every hall, level, status, category and ID is
therefore checked here. Case and outer spaces don't matter; anything else that
isn't a known value stops the run.
"""

from __future__ import annotations

import os
from dataclasses import dataclass

import pandas as pd
import yaml

# NetBox export column label -> this tool's column name.
NETBOX_DEVICE_COLUMNS = {
    "ID": "device_id",
    "Name": "name",
    "Status": "status",
    "Site": "site",
    "Location": "hall",
    "Rack": "rack",
    "Role": "role",
    "Manufacturer": "manufacturer",
    "Type": "device_type",
}
NETBOX_RACK_COLUMNS = {
    "ID": "rack_id",
    "Name": "name",
    "Status": "status",
    "Site": "site",
    "Location": "hall",
}
DEVICE_SCHEMA = list(NETBOX_DEVICE_COLUMNS.values())
RACK_SCHEMA = list(NETBOX_RACK_COLUMNS.values())

STATUSES = ("open", "closed")  # commissioning records and punch items
PUNCH_CATEGORIES = ("A", "B", "C")


def normalize_devices(df: pd.DataFrame) -> pd.DataFrame:
    """Fixed column order and types, sorted by NetBox ID."""
    df = df[DEVICE_SCHEMA].copy()
    df["device_id"] = df["device_id"].astype(int)
    for col in DEVICE_SCHEMA[1:]:
        df[col] = df[col].fillna("").astype(str).str.strip()
    return df.sort_values("device_id").reset_index(drop=True)


def normalize_racks(df: pd.DataFrame) -> pd.DataFrame:
    df = df[RACK_SCHEMA].copy()
    df["rack_id"] = df["rack_id"].astype(int)
    for col in RACK_SCHEMA[1:]:
        df[col] = df[col].fillna("").astype(str).str.strip()
    return df.sort_values("rack_id").reset_index(drop=True)


def load_netbox_devices_csv(path: str) -> pd.DataFrame:
    raw = pd.read_csv(path, dtype=str, keep_default_na=False)
    missing = set(NETBOX_DEVICE_COLUMNS) - set(raw.columns)
    if missing:
        raise ValueError(f"{path} is missing NetBox export columns: {sorted(missing)}")
    return normalize_devices(raw.rename(columns=NETBOX_DEVICE_COLUMNS))


def load_netbox_racks_csv(path: str) -> pd.DataFrame:
    raw = pd.read_csv(path, dtype=str, keep_default_na=False)
    missing = set(NETBOX_RACK_COLUMNS) - set(raw.columns)
    if missing:
        raise ValueError(f"{path} is missing NetBox export columns: {sorted(missing)}")
    return normalize_racks(raw.rename(columns=NETBOX_RACK_COLUMNS))


@dataclass
class Levels:
    order: list[str]
    energisation_level: str
    hall_level: str
    details: dict[str, dict]

    def index(self, level: str) -> int:
        return self.order.index(level)

    def name(self, level: str) -> str:
        return self.details[level]["name"]


def load_levels(path: str) -> Levels:
    with open(path, encoding="utf-8") as f:
        raw = yaml.safe_load(f)
    order = [lv["id"] for lv in raw["levels"]]
    if len({str(lv).casefold() for lv in order}) != len(order):
        raise ValueError(f"{path}: level ids must be unique (case is ignored), got {order}")
    for key in ("energisation_level", "hall_level"):
        if raw[key] not in order:
            raise ValueError(f"{path}: {key} {raw[key]!r} is not one of the levels {order}")
    if raw["hall_level"] != order[-1]:
        raise ValueError(f"{path}: hall_level has to be the last level ({order[-1]})")
    return Levels(
        order=order,
        energisation_level=raw["energisation_level"],
        hall_level=raw["hall_level"],
        details={lv["id"]: lv for lv in raw["levels"]},
    )


def load_settings(path: str) -> dict:
    with open(path, encoding="utf-8") as f:
        raw = yaml.safe_load(f)
    raw["status_date"] = pd.Timestamp(raw["status_date"])
    raw.setdefault("allow_waivers", False)
    if not isinstance(raw["allow_waivers"], bool):  # a quoted "false" is text, and counts as true
        raise ValueError(f"{path}: allow_waivers has to be true or false, got {raw['allow_waivers']!r}")
    return raw


def _read(path: str, int_cols: tuple[str, ...] = (), date_cols: tuple[str, ...] = ()) -> pd.DataFrame:
    df = pd.read_csv(path, dtype=str, keep_default_na=False)
    for col in int_cols:
        df[col] = pd.to_numeric(df[col].replace("", pd.NA)).astype("Int64")
    for col in date_cols:
        df[col] = pd.to_datetime(df[col].replace("", pd.NA))
    return df


def _stop_on(bad: pd.Series, path: str, column: str, expected: str) -> None:
    """Raises if `bad` (the offending values of one column) isn't empty, naming the first few."""
    if len(bad):
        shown = ", ".join(f"{'' if pd.isna(value) else str(value)!r} on line {i + 2}"
                          for i, value in bad.head(5).items())
        more = f" and {len(bad) - 5} more" if len(bad) > 5 else ""
        raise ValueError(f"{path}: {column} {shown}{more}. Expected {expected}.")


def _match(df: pd.DataFrame, column: str, allowed, path: str, expected: str | None = None) -> None:
    """Rewrites a text column to the spelling in `allowed`, ignoring case and outer spaces."""
    spelling = {str(value).casefold(): value for value in allowed}
    matched = df[column].str.strip().str.casefold().map(spelling)
    _stop_on(df[column][matched.isna()], path, column,
             expected or "one of " + ", ".join(repr(value) for value in allowed))
    df[column] = matched


def _match_hall(df: pd.DataFrame, halls: list[str], path: str, one_row_each: bool = False) -> None:
    _match(df, "hall", halls, path, "the name of a Location in the NetBox input")
    if one_row_each:
        _stop_on(df["hall"][df["hall"].duplicated()], path, "hall", "one row per hall")


def _check_ids(df: pd.DataFrame, column: str, assets: pd.DataFrame, path: str) -> None:
    """Every ID has to be in NetBox with a hall and, if the row names a hall, in that one."""
    ids = df[column].dropna()
    hall = ids.map(dict(zip(assets[column], assets["hall"]))).fillna("")
    wrong = hall == ""
    if "hall" in df:
        wrong |= hall != df.loc[ids.index, "hall"]
    _stop_on(ids[wrong], path, column, "an ID that NetBox has in a hall, the same hall as this row if it gives one")


def _numbers(df: pd.DataFrame, column: str, path: str) -> None:
    numbers = pd.to_numeric(df[column], errors="coerce").astype(float)
    _stop_on(df[column][numbers.isna()], path, column, "a number")
    df[column] = numbers


@dataclass
class Inputs:
    devices: pd.DataFrame
    racks: pd.DataFrame
    commissioning: pd.DataFrame
    punch: pd.DataFrame
    capacity: pd.DataFrame
    rack_load: pd.DataFrame
    gates: pd.DataFrame
    waivers: pd.DataFrame


def load_records(data_dir: str, devices: pd.DataFrame, racks: pd.DataFrame, levels: Levels) -> Inputs:
    """Everything except the NetBox assets, which are passed in already loaded.

    Raises ValueError on any value the rules wouldn't recognise.
    """
    halls = sorted((set(devices["hall"]) | set(racks["hall"])) - {""})
    if len({hall.casefold() for hall in halls}) != len(halls):
        raise ValueError(f"Two NetBox Locations differ only in case: {halls}")

    path = os.path.join(data_dir, "commissioning.csv")
    commissioning = _read(path, int_cols=("device_id",), date_cols=("signed_date",))
    _match_hall(commissioning, halls, path)
    _match(commissioning, "level", levels.order, path)
    _match(commissioning, "status", (*STATUSES, ""), path)  # blank reads as open
    _check_ids(commissioning, "device_id", devices, path)
    no_device = commissioning["device_id"].isna() & (commissioning["level"] != levels.hall_level)
    _stop_on(commissioning["device_id"][no_device], path, "device_id",
             f"an ID on every row except {levels.hall_level}, the hall-level test")

    path = os.path.join(data_dir, "punch_list.csv")
    punch = _read(path, int_cols=("device_id",))
    _match_hall(punch, halls, path)
    _match(punch, "category", PUNCH_CATEGORIES, path)
    _match(punch, "status", STATUSES, path)
    _check_ids(punch, "device_id", devices, path)

    path = os.path.join(data_dir, "hall_capacity.csv")
    capacity = _read(path)
    _match_hall(capacity, halls, path, one_row_each=True)
    for col in ("provisioned_power_kw", "provisioned_cooling_kw"):
        _numbers(capacity, col, path)

    path = os.path.join(data_dir, "rack_design_load.csv")
    rack_load = _read(path, int_cols=("rack_id",))
    _numbers(rack_load, "design_it_kw", path)
    _check_ids(rack_load, "rack_id", racks, path)

    path = os.path.join(data_dir, "hall_gates.csv")
    gates = _read(path, date_cols=("planned_date",))
    _match_hall(gates, halls, path, one_row_each=True)
    _match(gates, "target_level", levels.order, path)

    path = os.path.join(data_dir, "waivers.csv")
    waivers = _read(path, int_cols=("device_id",))
    _match(waivers, "level", levels.order, path)
    _check_ids(waivers, "device_id", devices, path)

    return Inputs(
        devices=devices, racks=racks, commissioning=commissioning, punch=punch,
        capacity=capacity, rack_load=rack_load, gates=gates, waivers=waivers,
    )
