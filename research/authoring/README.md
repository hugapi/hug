# Rehearse reversible layout changes

These fixtures exercise the hand-edited settings described in
[the presentation guide](../../docs/presentation.md). Use disposable
copies of the examples and keep the original sources unchanged.

| Copy the Python files from | Target | Copy the fixture beside the source as | Check |
| --- | --- | --- | --- |
| [Express shipping](../../examples/express) | `file.py:calculate_shipping` | [express.hug.toml](express.hug.toml) → `file.hug.toml` | Delivery speed moves above weight. The express choice remains available. |
| [Spreadsheet](../../examples/csv_tool) | `app.py:spreadsheet_to_csv` | [spreadsheet.hug.toml](spreadsheet.hug.toml) → `app.hug.toml` | Trim moves above the eight-row text area. Both controls get new labels. The two delimiter choices follow. |
| [Board](../../examples/board) | `board.py:create_post` | [composer.hug.toml](composer.hug.toml) → `board.hug.toml` | Message moves above contact email on the temporary form. The registered board keeps its own order and button. |

## Repeat with the installed CLI

From the checkout root, with Hug installed in the active environment, run

```sh
python -IB -m unittest discover -s tests -p test_design_roundtrip.py -v
python -IB -m unittest discover -s tests -p test_preview.py -v
python -IB -m unittest discover -s tests -p test_presentation.py -v
```

The [round-trip tests](../../tests/test_design_roundtrip.py) create temporary
directories. They open each synthetic preview with Python unavailable to
Hug, save the fixture, refresh, reopen the preview, and compare its layout
with the live temporary form. They remove the fixture and compare both
forms with the originals, excluding live CSRF tokens. Python signatures,
command help, OpenAPI schemas and source files must match before, during
and after. The live checks import trusted examples. They never submit the
board writer. No board database should appear.

Try the rename exercise on the express copy. Change `weight` to `mass` in
Python while the preview is open. Refresh, then fix both the field table
and the order list. The preview should recover at the same address.
An invalid edit must leave the files as saved, display neither the old
form nor rejected settings, and give a way back to the preview.

## What remains unmeasured

These are scripted changes. They provide no evidence about how often
developers encounter layout friction or whether an editor would help.
The [observer protocol](../usability/README.md#observer-only--repeated-layout-work-hope-313)
separates scripted repetition from extra corrections during board work.
Use that evidence before enabling each new editing capability. Review changes to
the way handlers, permissions and validation are authored separately.
A future writing tool would also need explicit save, undo and detection
of concurrent changes. The current preview never saves anything.
