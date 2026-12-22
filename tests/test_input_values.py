"""A row the rules don't recognise must never be skipped quietly.

Up to 1.1.4 the rules compared text exactly and ignored whatever didn't match,
so a blocking punch item with status "Open" left its hall READY. Every test
here runs gate.py on a copy of the sample data with one thing changed. A
different spelling has to give the same answer, and a value the tool doesn't
know has to stop the run and name the file.
"""

from __future__ import annotations

import shutil
from pathlib import Path

import pandas as pd
import pytest

import gate as tool

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def site(tmp_path, monkeypatch):
    """A copy of data/ and config/ that gate.py reads instead of the originals."""
    for name in ("data", "config"):
        shutil.copytree(ROOT / name, tmp_path / name)
    monkeypatch.setattr(tool, "DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setattr(tool, "CONFIG_DIR", str(tmp_path / "config"))
    monkeypatch.setattr(tool, "ASSETS_DIR", str(tmp_path / "assets"))
    return tmp_path


def _add(site, name: str, row: str) -> None:
    path = site / "data" / name
    path.write_text(path.read_text(encoding="utf-8").rstrip("\n") + "\n" + row + "\n", encoding="utf-8")


def _edit(site, name: str, change) -> None:
    path = site / "data" / name
    df = pd.read_csv(path, dtype=str, keep_default_na=False)
    change(df).to_csv(path, index=False)


def _run() -> dict:
    return {r.hall: r for r in tool.main([])}


def _reasons(result) -> list[tuple[str, str, str]]:
    return [(r.rule, r.effect, r.detail) for r in result.reasons]


# --- a different spelling is the same value ------------------------------------

@pytest.mark.parametrize("hall, category, status", [
    ("DH1", "A", "open"), ("DH1", "A", "Open"), ("DH1", "A", " OPEN "), ("DH1", "a", "open"),
    ("DH1", " A", "open"), ("DH1 ", "A", "open"), ("dh1", "A", "open"),
])
def test_a_blocking_punch_item_counts_however_it_is_typed(site, hall, category, status):
    _add(site, "punch_list.csv", f"P-103,{hall},101,{category},{status},Relay settings,2026-09-30,Contractor,")
    dh1 = _run()["DH1"]
    assert dh1.verdict == "not-ready"
    assert ("PUNCH_A", "blocks", "1 open category A punch item (P-103)") in _reasons(dh1)


def test_case_and_spaces_in_every_file_change_nothing(site):
    expected = _run()

    def messy(*columns):
        def change(df):
            for col in columns:
                df[col] = " " + df[col].str.swapcase() + " "
            return df
        return change

    _edit(site, "commissioning.csv", messy("hall", "level", "status"))
    _edit(site, "punch_list.csv", messy("hall", "category", "status"))
    _edit(site, "hall_gates.csv", messy("hall", "target_level"))
    _edit(site, "hall_capacity.csv", messy("hall"))
    for name in ("netbox/devices.csv", "netbox/racks.csv"):
        _edit(site, name, lambda df: df.assign(Location=df["Location"] + " "))

    results = _run()
    assert {h: (r.verdict, _reasons(r), r.progress) for h, r in results.items()} == {
        h: (r.verdict, _reasons(r), r.progress) for h, r in expected.items()}


def test_a_waiver_applies_however_its_level_is_typed(site):
    config = site / "config" / "gate.yaml"
    config.write_text(config.read_text(encoding="utf-8").replace("allow_waivers: false", "allow_waivers: true"),
                      encoding="utf-8")
    _add(site, "waivers.csv", "302, l2 ,Minor work,Owner")
    assert ("WAIVED", "conditional", "DH3-UPS-01: L2 open, covered by a waiver") in _reasons(_run()["DH3"])


def test_a_blank_commissioning_status_still_reads_as_open(site):
    _add(site, "commissioning.csv", "101,DH1,L4,,,,")
    dh1 = _run()["DH1"]
    assert ("PREREQ", "blocks", "DH1-SWB-01: L4 open, needed before L5") in _reasons(dh1)


# --- a value the tool doesn't know stops the run --------------------------------

@pytest.mark.parametrize("name, row, column", [
    ("punch_list.csv", "P-103,DH1,101,A,in progress,x,2026-09-30,Contractor,", "status"),
    ("punch_list.csv", "P-103,DH1,101,A,,x,2026-09-30,Contractor,", "status"),
    ("punch_list.csv", "P-103,DH1,101,A1,open,x,2026-09-30,Contractor,", "category"),
    ("punch_list.csv", "P-103,DH1,101,,open,x,2026-09-30,Contractor,", "category"),
    ("punch_list.csv", "P-103,DH-1,,A,open,x,2026-09-30,Contractor,", "hall"),
    ("punch_list.csv", "P-103,,101,A,open,x,2026-09-30,Contractor,", "hall"),
    ("punch_list.csv", "P-103,DH2,101,A,open,x,2026-09-30,Contractor,", "device_id"),  # 101 is in DH1
    ("commissioning.csv", "101,DH1,L4,reopened,,,", "status"),
    ("commissioning.csv", "101,DH1,L44,open,,,", "level"),
    ("commissioning.csv", "101,DH-1,L4,open,,,", "hall"),
    ("commissioning.csv", "101,DH2,L4,open,,,", "device_id"),
    ("commissioning.csv", "999,DH1,L4,open,,,", "device_id"),
    ("commissioning.csv", ",DH1,L4,open,,,", "device_id"),  # only the hall level has no device
    ("waivers.csv", "302,L22,Minor work,Owner", "level"),
    ("waivers.csv", "999,L2,Minor work,Owner", "device_id"),
    ("hall_gates.csv", "DH9,L3,2026-11-30", "hall"),
    ("hall_gates.csv", "dh1,L3,2026-11-30", "hall"),  # a second target for DH1
    ("hall_capacity.csv", "DH9,200,200", "hall"),
    ("hall_capacity.csv", "DH1,900,900", "hall"),
    ("rack_design_load.csv", "99,45", "rack_id"),
])
def test_an_unknown_value_stops_the_run_and_names_the_file(site, name, row, column):
    _add(site, name, row)
    with pytest.raises(ValueError, match=rf"{name}: .*\b{column}\b"):
        _run()


def test_the_error_names_the_value_and_the_line(site):
    _add(site, "punch_list.csv", "P-103,DH1,101,A,in progress,x,2026-09-30,Contractor,")
    with pytest.raises(ValueError, match="status 'in progress' on line 9. Expected one of 'open', 'closed'"):
        _run()


@pytest.mark.parametrize("name, column, value", [
    ("rack_design_load.csv", "design_it_kw", "nan"),
    ("rack_design_load.csv", "design_it_kw", ""),
    ("hall_capacity.csv", "provisioned_cooling_kw", "nan"),
    ("hall_capacity.csv", "provisioned_power_kw", "tbc"),
])
def test_a_load_or_capacity_that_is_not_a_number_stops_the_run(site, name, column, value):
    def change(df):
        df.loc[0, column] = value
        return df

    _edit(site, name, change)
    with pytest.raises(ValueError, match=rf"{name}: .*{column}"):
        _run()


def test_a_device_with_no_hall_in_netbox_does_not_drop_out(site):
    """With its Location blank, DH1's switchboard left the hall and took its
    reopened L4 test with it: DH1 stayed READY."""
    _add(site, "commissioning.csv", "101,DH1,L4,open,,,")
    _edit(site, "netbox/devices.csv", lambda df: df.assign(Location=df["Location"].where(df["ID"] != "101", "")))
    with pytest.raises(ValueError, match="commissioning.csv: .*device_id"):
        _run()


def test_a_rack_with_no_hall_in_netbox_does_not_drop_out(site):
    _edit(site, "netbox/racks.csv", lambda df: df.assign(Location=df["Location"].where(df["ID"] != "34", "")))
    with pytest.raises(ValueError, match="rack_design_load.csv: .*rack_id"):
        _run()


def test_halls_that_differ_only_in_case_are_an_error(site):
    _edit(site, "netbox/racks.csv", lambda df: df.assign(Location=df["Location"].where(df["ID"] != "34", "dh3")))
    with pytest.raises(ValueError, match="differ only in case"):
        _run()


def test_level_ids_that_differ_only_in_case_are_an_error(site):
    config = site / "config" / "levels.yaml"
    config.write_text(config.read_text(encoding="utf-8").replace("- id: L2", "- id: l1"), encoding="utf-8")
    with pytest.raises(ValueError, match="unique"):
        _run()


@pytest.mark.parametrize("value", ['"false"', '"no"', "0"])
def test_the_waiver_switch_has_to_be_true_or_false(site, value):
    """A quoted "false" is text, and any text switched waivers on."""
    config = site / "config" / "gate.yaml"
    config.write_text(config.read_text(encoding="utf-8").replace("allow_waivers: false", f"allow_waivers: {value}"),
                      encoding="utf-8")
    with pytest.raises(ValueError, match="allow_waivers"):
        _run()


# --- a rack with no design load --------------------------------------------------

def test_a_rack_with_no_design_load_blocks(site):
    """A missing rack counted as 0 kW: DH1 stayed READY on a partial total, and
    leaving out one of DH3's racks hid its cooling overload."""
    _edit(site, "rack_design_load.csv", lambda df: df[~df["rack_id"].isin(["13", "14", "34"])])
    results = _run()
    assert results["DH1"].verdict == "not-ready"
    assert [d for rule, _, d in _reasons(results["DH1"]) if rule == "CAPACITY"] == [
        "no design load recorded for 2 racks (DH1-R03, DH1-R04)"]
    assert ("CAPACITY", "blocks", "no design load recorded for 1 rack (DH3-R04)") in _reasons(results["DH3"])
    assert results["DH2"].verdict == "conditional"
