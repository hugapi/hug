# Offline equipment inspections from an empty folder

Linux, Python 3.12, protocol 28. The installed hug 3.0.0a2 and hug studio
0.1.0a1 wheels had SHA-256 prefixes `cad80a26815d` and `34632aa76df9`.
Tests used fictional records, temporary folders and loopback servers.
Anyone reaching this unguarded page could read and change all records.

## Shortest tested desktop path

1. Run `hug design` in an empty folder. Use **New function** to define
   `record_check` in `actions.py`. Require equipment and an event from
   public string choices. Give notes, observation time and correction ID
   empty string defaults. Review and save the function alone.
2. In Python, implement the placeholder and add `recent() -> list[Inspection]`.
   The writer used `sqlite3` at
   `Path(__file__).resolve().with_name("inspections.sqlite3")`. New records
   defaulted to current UTC. Explicit times required an offset. An existing
   positive ID replaced a row in place, retaining its time if omitted.
3. Back in the same window, press **Ctrl+N** for **New page**. Select the
   writer and reader. Choose `id, observed_utc, equipment, event, notes`
   as public columns. Enable **Refresh table after success**, clear the three
   optional fields and focus equipment. Review access and save `app.py`.

The offscreen Qt dialogs created only Python files. With studio absent,
`hug web --no-open app.py` saved twelve inspections, corrected the twelfth
and reopened IDs 12 through 3 in descending order.

## Round trip

A second project used studio's installed API to create a paired stub and
page. After linking the table and approving Run, save updated it without
reloading. Adding `Calibrated` to the Python `Literal` preserved database
bytes. Launching from another directory opened the same database.
An offscreen `hug ui --native` copy with a temporary Qt test observer
saved and corrected entries. Web, Qt and SQLite agreed on all seven rows.

The separate Flutter web preview ran both unchanged projects in Chromium
at 390 × 844 using `python -IB "$HUG_SOURCE/flutter/runtime.py" --web --no-open app.py`.
Invalid time and unknown ID preserved notes and changed no rows. Save,
refresh, clear, focus, correction and another save succeeded. After
restart, Flutter and plain hug web matched SQLite cell for cell on two
and nine rows respectively. The repeat used host and built `main.dart.js`
SHA-256 prefixes `d1ca1d23df3b` and `9605b318471b`. A separate pointer and
keyboard pass on that web build selected `Calibrated` with the arrow keys,
saved with Enter and corrected an invalid ID without losing the draft.

**Limit.** In regular hug web, clearing an integer correction ID left an
invalid blank on the next submission, even with default zero. A blank
string with explicit positive-ID validation in Python worked. This local
exercise used in-place correction without an audit trail.
