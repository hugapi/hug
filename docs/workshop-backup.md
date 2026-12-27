# Verify a backup and move to a fresh folder

Keep the original app, its data and the code that can read the backup.
For a move, close every writer first. A running app can keep saving into
the old database after the copy finishes. Use a private directory on a
local filesystem that supports hard links. A full backup includes private
fields, deleted ID reservations, submission receipts and any other SQLite
tables in that file.

## Rehearse with a fictional task

In an installed shell, start from a matching checkout. These commands
create an isolated project. Review the copied Python before running it.

```sh
trial="$(mktemp -d)"
mkdir "$trial/original"
cp examples/workshop_records/file.py "$trial/original/"
cd "$trial/original"
hug run record --task.title Hinge --task.station Bench
```

Make a backup, check the copy against the original Task declaration and
print counts without displaying the rows.

```sh
python -B - <<'PY'
from hug import store
from file import _tasks

db = store.sqlite("workshop.sqlite3")
path = db.backup("before.sqlite3", verify=(_tasks,))
print(store.sqlite(path).verify(_tasks))
PY
```

Expect `{'tasks': 1}`. A later change to the original won't reach the backup.
To see that, add a second task in the original. Restore the first snapshot
into an empty directory with the same code.

```sh
hug run record --task.title Handle --task.station Lathe
mkdir ../recovered
cp file.py ../recovered/
python -B - <<'PY'
from hug import store
from file import _tasks

archive = store.sqlite("before.sqlite3")
path = archive.backup("../recovered/workshop.sqlite3", verify=(_tasks,))
print(store.sqlite(path).verify(_tasks))
PY
hug run recent
(cd ../recovered && hug run recent)
```

The original has two tasks. The restored copy has just Hinge. Running
`hug ui .` inside `recovered` now uses the restored data. For another
location, choose an unused path there and copy the matching app code and
settings separately. To switch, close old sessions and start afresh in
the chosen directory. Discard outstanding drafts. IDs and revisions are
preserved, so the usual stale-edit check still rejects older revisions
within one history. It cannot distinguish two branches that happen to
reuse the same ID and revision. Never replay an outstanding write onto
a restored database.

## Verify a previous version

Use the declarations from the matching version of your app. Importing
that Python runs module initialization, so review it first. The verifier
uses the declarations without reading from their original database.
For the [team workshop](workshop-team.md) with both collections saved,
the check is `archive.verify(projects, sessions)`. Supply each stored
collection exactly once, including ones emptied by deletion. Omit
collections that have never been saved. If a collection is missing
unexpectedly, stop and check that you selected the right file.

- `verify` reads one snapshot. It checks SQLite integrity, stored schema,
  field decoding, IDs, revisions, receipts and links, including owner
  matches. Historical references to retired choices are allowed. It
  returns live counts per collection.
- `backup(..., verify=(_tasks,))` repeats these checks on the private staged
  copy before publishing it. A failed check leaves the destination absent.
  Existing destinations or SQLite sidecar names are refused. Choose a
  fresh name after any interruption. Plain `backup(path)` still performs
  a SQLite quick check without requiring the old declarations.
- Constructors, predicates and edit callbacks do not run during these
  checks. A structurally valid database may still be the wrong snapshot,
  contain inaccurate values or violate new business rules. Reconcile
  expected counts and recent entries privately before switching. Try
  [schema changes](workshop-progression.md) on a separate copy.
- SQLite reads committed data through its backup API, including committed
  changes in the write-ahead log. SQLite may create coordination files
  even for a read-only connection. Leave the original and its `-wal`,
  `-shm` and `-journal` files together. The new copy starts in DELETE
  rollback journal mode. Do not move a live database by copying its main
  file alone.

For a limited report, use `_tasks.export_json("titles.json", columns=["title"])`
in the original project after importing `_tasks`. Review the actual values
before sharing a report. It omits history and cannot restore the database.
