# Following changes on disk

With `hug design --web`, hug studio watches the selected file and its
presentation companion while the tab is visible. For a composed page
it also checks the direct sibling modules used for projection. It never
imports an application to check whether it changed. To find new,
renamed or removed functions, use
[Refresh list](rescan.md) in the project picker.

* Switch back to the editor after saving Python. Returning to the tab
  requests a check immediately. Closing a dialog also requests a check.
* A clean design updates automatically. Check the field list and Python
  defaults in Properties. The preview uses synthetic examples.
* An unsaved draft stays in place. Choose **Compare** to inspect the
  conflicting files before deciding what to keep.
* If the file no longer parses, the last preview is stale and **Run
  locally** is unavailable. Fix Python in your text editor. Watching
  continues and the next valid version can replace the stale preview.

A running application is a separate process. Follow [Run locally](run.md)
for the distinction between a desktop app, a web app and a development
server with automatic reload.
The editor never retries an application action or submission.

## Keep a caption while editing Python

In the [board](layout.md), change **Post board** to **Dispatches** in
the inspector. While the draft is open, add a comment at the top of
the module in your Python editor and save there. Choose **Compare**,
then **Reapply and review**. Inspect the new Python diff. Save retains
the comment. Escape keeps the draft and lets you undo the reapplied
changes together.

This option covers wording, submit captions and heading levels on
editable, unguarded layouts of rows, columns, headings, text, forms and
tables. The route, layer structure, properties, fields, filter choices
and rendered preview must still match. Byte positions can move.
The editor checks the newer revision again before applying the draft.
A second external edit during comparison requires another comparison.

If a heading changed in both places, a refresh interval changed, or
the draft moves a layer, keep the draft for reference or discard it
and reopen. Guarded and shared layouts still require that choice.
A matching preview cannot establish what the Python code will do.
Review handler and permission changes separately before running it.

## Scheduling and correctness

The first scheduled check is 150 ms after setup. A successful external
refresh or newly observed failure restarts the short delay. While files
remain unchanged the delay doubles up to 1.6 seconds. A change after a
long quiet period can still wait for that interval. Request and rendering
time add to these delays. Browser throttling can add more.

Each tab permits one status and refresh sequence at a time. Focus events
while a check is in progress request one follow-up. A hidden tab stops
scheduling. A dialog, a new unsaved page, an active save or a pending layout
operation prevents automatic replacement. Both replies check the current
model and selected target. A draft started during a reload wins. After
a failed reload, the editor waits at least one idle interval before
reopening the same invalid revision. A different revision can be tried
on the next check.

The backend reads a fresh snapshot even if file timestamps and sizes
match. For page status it remembers the last module revision and the
bounded set of import candidates computed by hug. A change of file or
revision replaces that entry. No sibling bytes, rendered controls,
permissions or save decisions are cached there. Missing sibling modules
remain candidates. A new directory shadowing a candidate also invalidates
the view. Review and save still check the exact inputs independently.

## Verify

Run the [installed browser environment](runtime.md#check-the-editor-in-a-browser)
and the native tests from the checkout root.

```sh
python -IB designer/tests/test_watch.py -v
cargo test --locked --manifest-path designer/Cargo.toml pages::watch
```

The browser checks observe scheduled delays without timing assertions.
One test holds a real request until a newer draft exists. Another checks
that simultaneous focus events cannot start overlapping polls. Native
checks compare cached and uncached page revisions across sibling creation,
editing, removal, a new conflicting directory and a changed import list.
See [session measurements](../benchmarks/session.md) for the before and
after workload and its limits.
