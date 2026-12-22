# Changelog

All notable changes to this project are recorded here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and version numbers
follow [Semantic Versioning](https://semver.org/).

## [1.2.0] - 2026-12-23

A hall could show READY with a blocking punch item open. The sample verdicts, report and chart are
unchanged. Input files with values the tool doesn't know now stop the run, so some files that used to
load will need correcting.

### Fixed

- The rules compared text exactly and skipped any row that didn't match. An open category A punch item
  typed "Open", "a" or with a space after the hall name was ignored, and its hall stayed READY. Halls,
  levels, statuses and categories are now read without regard to case or outer spaces, in every file.
- A value the tool doesn't know stops the run with the file, line and value: a punch status such as "in
  progress", a category other than A, B or C, or a hall, level or ID that doesn't match.
- A device with no Location in NetBox dropped out of its hall, along with its commissioning records. A
  record or punch item now has to name a device that NetBox has in the same hall. Racks with a design
  load need a Location too.
- A rack with no design load counted as 0 kW, which could hide an overload. It now blocks from the
  energisation level on, as a hall with no recorded capacity already did. A load or capacity of "nan"
  stops the run.
- `allow_waivers: "false"`, in quotes, switched waivers on. The setting now has to be true or false.

### Changed

- `load_records` takes the levels as a fourth argument.
- A hall can have only one row in `hall_gates.csv` and `hall_capacity.csv`. Only the first was used.
- The README lists the accepted values.

## [1.1.4] - 2026-12-22

Documentation release: README only. No code or output changed.

### Changed

- The README lists this repo as the one data center practice model, since the second is now archived.

## [1.1.3] - 2026-12-22

Documentation release: README wording only. No code or output changed.

### Changed

- "Where this comes from" now describes the background as industrial automation systems.

## [1.1.2] - 2026-12-10

Documentation release: comments and docstrings only. The code's behaviour and every output are
unchanged.

### Changed

- `apply_chrome()`'s docstring no longer says it sets gridlines, and the `chart_style.py` header no
  longer gives an out-of-date repo count. The chart core test pins the new fingerprint.
- The benchmark's description no longer claims fixed random seeds; it uses no randomness.

## [1.1.1] - 2026-11-12

Maintenance release. The tool's output is unchanged.

### Changed

- `pytest>=9.0.3` in `requirements-dev.txt` (was `>=7.0`).
- CI runs the tests on Python 3.11, 3.12, 3.13 and 3.14 (was 3.11 and 3.12).
- CI actions are updated (checkout v7.0.1, setup-python v7.1.0, codecov-action v7.1.1) and pinned
  to commit SHAs, not tags.
- README: the list of related repos is the same in all eight repos now. It names the six toolkit
  tools, then the two data center practice models separately.
- `.gitignore` also covers `.env` files, ruff and coverage caches, build output and editor folders.

## [1.1.0] - 2026-09-28

Performance at larger sizes. Output is unchanged: the console report and report.md are byte-identical to the previous release on the sample data and on generated inputs, and every chart renders pixel-identical on the sample data, so no committed image changed. The only visible difference is on inputs larger than a chart's cap, where the chart now shows a subset and says so in its title.

### Added

- `benchmarks/size_test.py`, a hand-run size test: generates bigger inputs, runs the tool end to end
  and prints run time and peak memory. Not part of CI or the test suite.
- A Limitations section in the README, starting with the measured size-test numbers.
- Tests for the record index and the chart cap.

### Changed

- Commissioning record states are looked up from an index built once per hall instead of filtering
  the records for every device and level. Same states; a test checks every lookup against the direct
  filter.
- The readiness chart shows at most the 30 halls furthest from ready. 1,000 halls went from about 3
  minutes and 1.25 GB to about 20 seconds and 150 MB.

## [1.0.0] - 2026-09-28

First release. Gives each data hall a ready / conditional / not-ready verdict, with reasons, for starting its next commissioning level, from NetBox assets, commissioning records, a punch list and a capacity figure. All sample data is synthetic.

### Included

- Commissioning levels (default L1 to L5) in `config/levels.yaml`, with strict sequencing: no level counts as closed while an earlier one on the same device is open, and IST (L5) can't start until every device's L4 is closed and signed.
- Gate rules: SEQUENCE, PREREQ, WAIVED (waivers off by default, never better than conditional), PUNCH_A/B/C, and a design-load vs provisioned power and cooling CAPACITY check from energisation onward.
- NetBox table export (CSV) as the default asset input, and an optional read-only pynetbox adapter that returns the same schema, tested against NetBox-shaped API responses.
- `assets/report.md` and `assets/readiness_matrix.png` outputs.
- Tests for each rule, the loaders and adapter, and a check that the README's Result block and the committed report match the code. ruff linting, CI on Python 3.11 and 3.12, LF line endings via `.gitattributes`.

[1.1.3]: https://github.com/alexc-hue/commissioning-readiness-gate/compare/v1.1.2...v1.1.3
[1.1.2]: https://github.com/alexc-hue/commissioning-readiness-gate/compare/v1.1.1...v1.1.2
[1.1.1]: https://github.com/alexc-hue/commissioning-readiness-gate/compare/v1.1.0...v1.1.1
[1.1.0]: https://github.com/alexc-hue/commissioning-readiness-gate/compare/v1.0.0...v1.1.0
[1.0.0]: https://github.com/alexc-hue/commissioning-readiness-gate/releases/tag/v1.0.0
