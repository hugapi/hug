# Refresh the list after editing Python

Open **Choose a function or page** in the top bar and choose **Refresh
list**. hug studio asks hug to read the source files again. Check the
counts, search by file or function, then choose what to open. Refresh
does not import your application, run a handler or write project files.

Try this with the [shipping example](../../examples/shipping/file.py).

1. Start `hug design --web .` in a disposable copy of the example directory.
   Open `calculate_shipping`.
2. In your Python editor, add a file named `packing.py`. Save this function.

   ```python
   def cartons(units: int, per_carton: int = 12):
       return (units + per_carton - 1) // per_carton
   ```

3. Refresh the list. Choose `cartons` in `packing.py`. Its inferred fields
   should be `units` and `per_carton`.
4. Rename the function to `cartons_needed` in Python and refresh again.
   The list shows one addition and one removal. Choose the new entry to
   inspect it. Check callers and any companion settings separately.

If you have a draft, refresh keeps it in the current tab. Review any
conflict before saving. A file or function rename leaves the original
selection unavailable. To continue with the same draft, restore the
original public function at its old path, refresh again and compare
with disk. If you want to open a different entry, keep a copy of any
work you need before discarding the draft. Other tabs may still show
their old lists. Refresh each one as needed.

## Refresh while building a new page

In a browser page draft, **Refresh list** updates Insert and Properties
without losing the selected form's caption or success settings. Check
the new public inputs before saving. If Python no longer supplies an input
or filter, its checked box stays visible with **unavailable** beside its
name. Uncheck it and choose its replacement. For missing focus targets,
choose a current field or **No target**.

A renamed function remains on the page under its old name. Restore it in
Python and refresh, or remove the layer and add the intended replacement.
Review connections and permissions before saving. A refresh never
redirects a submission to a different function.

## Which functions can appear?

| Launch | Refresh includes |
| --- | --- |
| `hug design --web .` | Public functions and pages in the chosen directory tree, using hug's discovery rules |
| `hug design --web file.py` | Public functions and pages in that file |
| `hug design --web file.py:calculate_shipping` | That public function in that file |

A function chosen by name also stays tied to its original file. In a
restricted launch, additional pages and functions you explicitly created
in the editor can return under their original names after a temporary disappearance.
Undoing their creation keeps those entries inactive. Other names added by hand
beside them stay outside that selection. Open the containing directory to
work with more files.

hug skips hidden entries, virtual environments, build outputs and links
during directory discovery. A change to a module's `__all__` can remove
a function from the list. If discovery fails, the previous list stays in
place. Check syntax, duplicate definitions, permissions and the original
project location. Fix the problem and retry. If a selected file becomes
a directory or link, restore the regular file or reopen the project.
A [pending interrupted save](transaction.md#if-a-save-stops-partway-through)
still needs review.

## List changes and source changes

The editor assigns a number to each file and public name for one session.
A new entry takes a new number even if its filename sorts first. Entries
that disappear become unavailable. A matching path and name returning
within the selection can reuse their previous number. Numbers have no
meaning across editor restarts.

The private `rescan` request takes no path. It returns the project list
with three arrays of indices. `added` includes returning entries,
`updated` records changes to line number, public field names or registered
surfaces, and `removed` identifies entries that became unavailable. A
slot retired by refresh keeps the previous name, relative path and line
for identification. It drops the field list and registered surfaces. Clients
skip entries marked `removed`. Opening or saving through one fails.

The list cannot tell you whether a draft still matches the files. A
changed default, calculation, route or caption may leave the counts at
zero. [Following changes on disk](watch.md) describes the selected
document's separate revision checks. Review and save still check current
bytes. Refresh preserves the earlier evidence for a [field name
repair](repair.md) on a continuously visible form. After removal and
rediscovery, the form needs a successful open to establish that evidence
again. Restoration of the original name cannot authorize undo on a
replacement file. [Reviewed transactions](transaction.md) also check
file identity.

A [local run](run.md) requires a current selection. If a refresh removes
that selection before launch, review it again after it returns. A worker
that is already running keeps its **Stop app** control. Stopping it is a
separate action.

## Verification

From the checkout root, use a [paired installation](runtime.md).

```sh
cargo test --locked --manifest-path designer/Cargo.toml editor::rescan
"$CHECK/both/bin/python" -IB designer/tests/test_rescan_runtime.py -v
```

The Rust checks include an editor-created function in a restricted
launch, removal and restoration, previous form settings, a busy editor
and a linked file on Unix. The loopback checks exercise the installed
launch modes, import and handler markers, stale saves, page registration
and a failed directory scan. One check starts and stops a trusted page
from the test fixture in a separate development worker. Setting `GUIBUILDER_BIN` to the absolute
path of a development binary exercises the service directly and skips
the launcher and the installed worker check.

Opening **New page**, **Insert component** or adding a page refreshes
the same scoped list before offering actions and providers. For example,
after adding an `express` input in Python, check that the form lists it
before choosing success behavior. The final review checks the source again.
If discovery fails, fix the reported issue before starting a new page.
