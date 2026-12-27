# Grow a notebook into a shared workshop

Start at the root of a matching checkout with the Flutter installation active.
Use fictional data in a new directory. This exercise uses two browser profiles
on one computer. Anyone with file access can read the database.

## Save one task

```sh
trial="$(mktemp -d)"
cp examples/workshop_records/file.py "$trial/"
cd "$trial"
cp file.py before.txt
hug check --strict file.py
hug inspect file.py --data
```

Review the source. These first commands leave the database absent. Now allow
the code to run.

```sh
hug run record --task.title Probe --task.station Lathe --task.remind
hug run record --task.title Hinge --task.station Bench
hug run recent
```

The first call should fail at `task.remind` with “Choose a duration first.”
The second saves Hinge. A bare save returns `null` in this example. Verify one entry and its generated timestamp with
`recent`. Try `hug ui .` to see the automatic form and results. Close it
before editing and leave the database in place.

## Add a station and an author

In `file.py`, replace the opening docstring with
`"""Both members may see every task."""` and add `from members import identify`
after `import hug`. Replace the decorated Task class with this version.
Only Saw requires notes. Earlier rows have no known author.

```python
@hug.requires_positive("minutes", field="remind", message="Choose a duration first.")
@hug.required_if("station", equals="Saw", field="notes", message="Name the cut.")
@dataclass
class Task:
    title: Annotated[str, hug.NonEmpty()]
    station: Literal["Bench", "Lathe", "Saw"]
    minutes: Minutes = 0
    remind: bool = False
    notes: Annotated[str, hug.TextArea(rows=3)] = ""
    author: str = field(init=False, default="Earlier")
    created: datetime = field(init=False, default_factory=lambda: datetime.now(UTC))
```

Keep the existing `_tasks` declaration. Replace everything from `def record`
to the end of the file, including the old refresh declaration.
The filtered page already contains the records needed for the table.
Selecting Mine narrows the view. Both members still have access to Everyone.

```python
def record(task: Task, *, _actor):
    task.author = _actor
    return f"Saved task {_tasks.add(task)}."


def recent(
    cursor=None, limit=5, *, show: Literal["Everyone", "Mine"] = "Everyone", _actor
) -> hug.Page[Task]:
    where = {"author": _actor} if show == "Mine" else {}
    return _tasks.recent(cursor, limit, where=where)


@hug.page("/", provide={"_actor": identify})
def workshop(*, _actor):
    entry = hug.form(record, clear_on_success=["task.title", "task.notes"])
    return hug.column(
        hug.heading("Shared workshop"),
        entry,
        hug.table(
            recent,
            columns=["title", "station", "minutes", "notes", "author"],
            filters=["show"],
            refresh_on=entry.success,
        ),
    )
```

Create `members.py` with the identity check from the
[team workshop](workshop-team.md). The server chooses the author on each
save. A member cannot submit someone else's name through the form.

```python
import os
import secrets
from pathlib import Path


def identify(request) -> str:
    keys = {
        name: os.environ.get(f"WORKSHOP_{name.upper()}", "") for name in ("Kim", "Jo")
    }
    supplied = request.authorization or ""
    if not supplied.isascii() or keys["Kim"] == keys["Jo"]:
        raise PermissionError
    if all(key and key.isascii() for key in keys.values()):
        for member, key in keys.items():
            if secrets.compare_digest(supplied, key):
                if Path(f"{member}.revoked").exists():
                    raise PermissionError
                return member
    raise PermissionError
```

## Review and migrate the one saved task

```sh
hug check --strict file.py
hug inspect file.py --data
python -B -c 'import file; print(file._tasks.plan_migration())'
```

In the report, look for `Required when task.station equals "Saw"`.
The private input comes from the page. The table supplies the pagination
cursor even if source inspection reports its standalone control as unresolved.
Reading the old rows directly at this point would raise “Collection schema
changed.” Use the migration plan before launching the shared app.

Expect `Migration(fields=('station', 'author'), records=1)`. Stop if the
plan differs. The next command creates a separate backup and checks the
new rules against existing tasks before changing the collection.

```sh
python -B -c 'import file; file._tasks.migrate(backup="before.db", check_requirements=True)'
```

To rehearse recovery, copy `before.txt` as `file.py` and `before.db` as
`workshop.sqlite3` into another empty directory and run `hug run recent`
there. Keep the migrated project intact.

## Try both members

In the migrated directory, generate two disposable codes. These print in
your private terminal. Keep the codes and the full launch URL private.

```sh
export WORKSHOP_KIM="$(python -c 'import secrets; print(secrets.token_hex(32))')"
export WORKSHOP_JO="$(python -c 'import secrets; print(secrets.token_hex(32))')"
printf 'Kim %s\nJo  %s\n' "$WORKSHOP_KIM" "$WORKSHOP_JO"
hug web --no-open --sign-in file.py
```

1. Open the original URL in both profiles and sign in once as each member.
   Hinge should show Earlier. Neither Mine view includes it.
2. As Jo, try Panel on Saw with empty notes. Expect “Name the cut.”
   Enter Rip face and save. Recent should refresh with Panel exactly once.
3. As Kim, refresh Everyone. Confirm Panel belongs to Jo. Mine stays empty.
4. Stop with Ctrl+C. Rerun just the last command and sign in at the new URL.
   Both rows should remain. Create an empty `Jo.revoked` file in the project
   and refresh as Jo to check that the next read is denied.
5. Stop the server and run `unset WORKSHOP_KIM WORKSHOP_JO`.

## What changed

The solo example owns 23 nonblank Python lines, counting imports and
docstrings. The shared version owns 40 in `file.py` and 17 in `members.py`.
Of the 34 additional lines, half express the membership policy. The
dataclass still defines form inputs, storage and rows. The page adds
column choices, a filter and refresh behavior. For linked projects,
corrections and concurrent edits, continue with the [team workshop](workshop-team.md).
