# Hand off a workshop session

Two people can work on one project without overwriting each other's notes.
Try this offline with **two separate browser profiles on the same computer**.
Use fictional data. Both members may see and change every row.
Anyone with file access can read the database directly.

To add members to an existing single-user notebook, follow
[Grow a notebook into a shared workshop](workshop-progression.md).

## Start in a fresh folder

In the Flutter beta shell, type `hug-try team` for a fresh copy. Review
`app.py`. When you trust it, run `hug-team` in a private terminal. Each
launch prints new codes for Kim and Jo and starts a loopback server.
Ctrl+C stops it. Run `hug-team` again in the same folder to keep the rows
and replace the codes. Terminal scrollback can retain previous codes.
Skip the shell block below if you used this shortcut.

Alternatively, start at the root of a matching hug
checkout and copy just the example. If you already have a disposable
copy of this version, start in its folder and skip the first three commands.
For an older integer-only database, see [Link an older workshop](#link-an-older-workshop).

```sh
trial="$(mktemp -d)"
cp examples/workshop_team/app.py "$trial/app.py"
cd "$trial"
hug check --strict app.py
hug inspect app.py --layout
```

Review `app.py` before launching. These commands inspect source. Running
the application imports Python and writes `workshop.sqlite3` in that folder.

Generate two temporary codes for this test. The following commands display
them in your private terminal. Use only a local shell you control.

```sh
export WORKSHOP_KIM="$(python -c 'import secrets; print(secrets.token_hex(32))')"
export WORKSHOP_JO="$(python -c 'import secrets; print(secrets.token_hex(32))')"
printf 'Kim %s\nJo  %s\n' "$WORKSHOP_KIM" "$WORKSHOP_JO"
hug web --no-open --sign-in app.py
```

Open the **original private URL printed by hug** in both profiles. Keep its
entire fragment. Reuse the original link if you need to reconnect.
Paste just Kim's code into **Authorization** in the first profile and Jo's
in the second. Choose **Sign in**. Missing or identical codes deny access.

See [reading related titles](related-records.md) for the scoped project lookup.

## Begin, finish and correct

1. As Kim, enter `Cabinet` under **Title** and choose **Create Project**.
2. As Jo, select **Choose Project**. Search for `bin` and select Cabinet
   by its ID. Choose **Cut**, leave the note blank and start a session.
   **Recent** gains one row. The server supplied the start time and Jo's
   identity. Search and row selection alone never save a session.
3. As Kim, choose **Refresh** in Recent. Select **Started by me** then
   **Apply filters** to see an empty table. Apply **Everyone** to return.
   Both members still have the same permissions.
4. Choose **Edit** on that row in both profiles **before either saves**.
   As Kim, select **Done** and save without a note. Add `Ready to sand`
   after the validation message, then save. Look for the original entry,
   a higher revision, the finish time, Jo as starter and Kim as editor.
5. As Jo, try saving another note against the original revision. Expect a
   conflict. Refresh and select the latest row again. Review any unsaved
   changes before choosing **Replace draft**. Keep **Done**, edit the note
   and save. The original finish time stays fixed. Changing a completed
   session back to **Running** fails even on a fresh revision.

Successful starts and corrections refresh the submitting client's table.
In the other profile, check **Watch for changes** under Recent. Leave
a note half typed. When the other member starts or corrects a session,
look for **New data available**. Choose **Refresh** to load the rows.
The draft and its original revision stay in place. Refresh never submits it.

Watching is optional. A signed-in view waits up to 20 seconds at a time
for a change, without reading rows or keeping the account signed in.
Changing which tables you watch can take one wait to take effect.
Access is rechecked before a notice is delivered. Watch stops if access
ends. After a lost connection, check for changes and turn Watch on again.
A sleeping phone may suspend the tab. There are no background alerts.
You can also choose **Check for changes**, return to the tab or refresh
manually. A new session starts with Watch off.

The page declares `notify_peers="workshop"` because each member may
know that any session changed, even when using the **Started by me**
filter. Omit it for a group where even the fact of a save is private.
Without it, members can opt into **Refresh on return** for a fresh read
when they switch back. Such reads count as activity.

## Recover from a brief interruption

If the browser reports **Connection interrupted**, keep the tab open.
You can keep editing text in that tab. Saves pause and nothing queues for
later. Once the local server is reachable, choose **Check connection**.
This checks the original session and member again without sending your draft,
extending the session, or retrying an action.

A lost reply can hide a successful save. Once connected, choose **Refresh**
and compare the revision and note before deciding whether to save again.
If access ended, reopen the current private link and sign in again.
Closing the tab, reloading, or losing access discards the draft. File choices
may need to be made again. There is no offline draft store.

To test revocation, create an empty file called `Kim.revoked` beside
`app.py`. Refresh as Kim. The next protected operation ends the session.
Jo still has access. This cannot erase data already seen by Kim.

## What the provider decides

The example passes `{"Kim": "WORKSHOP_KIM", "Jo": "WORKSHOP_JO"}` to
`request.member_from_env`. The values name environment variables. Keep
the actual tokens out of Python, URLs, screenshots and shared logs. Use
a different `secrets.token_hex(32)` for each person. Paste the token
alone. The helper checks every configured value on each request and
rejects the whole roster if any value is missing, repeated or malformed.
It accepts lowercase hexadecimal tokens of 16 to 64 bytes. It cannot
tell whether a token was randomly generated.

The provider still decides whether to honor a match. Here it checks a
local revocation file and both members have the same privileges.
Restart the process to change its environment. Use this with disposable
local examples. Anyone able to inspect the server's environment can
obtain its tokens. This helper does not manage invitations, password
resets, secure device enrollment or remote access.

## Leave a session cleanly

Use **Sign out** before leaving a shared computer. Switching tabs keeps a
draft. Navigating away or closing a tab asks the local server to sign out,
but a crashed browser may never deliver that request. Back and Reload can
require opening the original private link. Always sign in again after leaving.
A fresh sign-in does not restore unsaved changes.

The web server accepts eight active sessions. A member seeing a full-session
message can sign out in another tab or wait for a place. Sessions expire
after 30 minutes without activity or eight hours from sign-in, whichever
comes first. Reads, including automatic polling, count as activity. The
server checks again on the next operation. A page left open can still
display the last data it received. Stop the server to retire all sessions.

## Change one rule and reopen

Sign out as Jo and stop the server with Ctrl+C. In `app.py`, find `start` and
change `Literal["Cut", "Sand", "Paint"]` to
`Literal["Cut", "Sand", "Paint", "Polish"]`. Save the file and stay in
the same folder so the app reopens the original database.

- If you used `hug-team`, run `hug-team` again. Open the new private link
  and sign in with Jo's new code. The shortcut sets codes only for the
  server it starts. The old link and codes expire when it stops.
- If you exported both codes yourself, run `hug ui --sign-in app.py` in
  that same shell and sign in with Jo's code.

Check the original row before starting a new **Polish** session.
The stored task is already a string,
so this choice change needs no migration. For record changes, see
[adding a field](2.-message-board.md#add-a-field-to-an-existing-collection).

Stop the server with Ctrl+C or close the native app. If you exported
the codes yourself, run `unset WORKSHOP_KIM WORKSHOP_JO` in that shell.
This loopback trial has no phone pairing, cloud sync or background alarms.

## Export, add a field and rehearse recovery

Stay in the disposable copy with all app processes stopped. These commands
import your reviewed `app.py` as the local database operator. They bypass
sign-in. Keep the directory private, outside published assets.

Save a small report and a verified backup, then restore into a new folder
**before editing Python**. Use a local filesystem supporting hard links.
These steps assume you have saved at least one project and session. Keep
the matching code and the original database together. Use a fresh sibling
folder for the trial so discovery never finds two copies of the same app.

```sh
python -B - <<'PY'
from pathlib import Path
from shutil import copyfile
from hug import store
from app import db, projects, sessions

trial = Path("../workshop-upgrade")
trial.mkdir(mode=0o700)
copyfile("app.py", trial / "app.py")
tables = (projects, sessions)
archive = db.backup("verified.sqlite3", verify=tables)
store.sqlite(archive).backup(trial / "workshop.sqlite3", verify=tables)
print(db.verify(*tables))
print(sessions.export_json(
    "tasks.json",
    columns=["task", "started", "completed"],
    where={"started_by": "Jo"},
))
PY
```

Open `tasks.json`. Expect Jo's tasks oldest first, including the original
timestamps, without notes or member fields. The last number printed is
the exported row count. Recover from `verified.sqlite3`, which also holds
names, notes, IDs and revisions. The JSON report cannot restore them.

Stop if any step fails. Inspect the restored IDs, revisions and
timestamps privately.

```sh
cd ../workshop-upgrade && python -B - <<'PY'
from app import db, projects, sessions

print(db.verify(projects, sessions))
for item in sessions.snapshots(limit=5).items:
    print(item.id, item.revision, item.record.task, item.record.started)
PY
```

Compare both counts and the last correction with the original. Stay in
`workshop-upgrade`. In **that copy** of `app.py`, add this line at the end
of `class Session`.

```python
    finish: str | None = None
```

Inspect the plan. Expect just `finish` and the previous session count.

```sh
python -B -c 'from app import sessions; print(sessions.plan_migration())'
```

If the plan matches, apply it. This saves a complete pre-change backup
under a new name. Keep all SQLite files and sidecars in place.

```sh
python -B - <<'PY'
from app import db, projects, sessions

print(sessions.migrate(backup="before-finish.sqlite3"))
print(db.verify(projects, sessions))
print(sessions.count(where={"finish": None}))
PY
```

Expect the same counts, with `finish` unset on every existing session.
Showing or editing the new value is a separate decision. When adding
fields to both classes, plan both changes and migrate `projects` first
with its own backup. Migrating `sessions` rechecks its project links
against the new project declaration. Each migration commits separately.
If either fails, keep the original intact and rehearse on a fresh copy.

To try the restored app, use fresh temporary codes. Access keys and
revocation files live outside SQLite. Reapply access decisions separately
before allowing anyone in. Keep one writable history and discard clients'
old drafts before switching. A restored copy lacks later edits and cannot
detect every stale draft from a different history.

## Link an older workshop

Skip this section for a new workshop or one with no stored sessions yet.
Earlier copies declared `Session.project` as a plain `int`. The new version
uses the same `ProjectID` for the form and stored field. Keep the original
folder intact. Stop all clients and rehearse in a private disposable copy
with the new `app.py` and a SQLite backup of the original database. These
commands bypass sign-in. Run them only as the database operator after
reviewing the code.

Check that the IDs really refer to this workshop's projects. Matching
numbers alone cannot tell you what a historical ID meant. This example
allows **both** members to refer to each other's projects. For member-only
data, review the [owner fields](2.-message-board.md#keep-a-saved-choice-valid)
before proceeding.

```sh
python -c 'from app import sessions; print(sessions.plan_migration(link="project"))'
```

Expect only `project` and the existing session count. A missing project
or an owner mismatch raises `hug.store.Conflict`. No records are repaired
or dropped. Use the old code to investigate and correct the source data,
then make a new trial copy. Keep the same field name and nullability.
Apply unrelated schema changes separately.

After reviewing the plan, choose a new private backup path.

```sh
python - <<'PY'
from app import sessions

print(sessions.migrate(link="project", backup="before-link.sqlite3"))
print(sessions.count())
PY
```

The migration backs up the whole database and rechecks the links under
the writer lock. It changes only the collection definition. IDs, values,
revisions and operation keys stay intact. A failed transaction leaves
the previous definition in place. Keep any backup created during a failed
attempt. Reopen with the new code and confirm both members see the same
project titles before resuming work.

## Read the application in small steps

- Start with [one function and a practice journal](offline-trial.md).
  In the team example, `Project` and `Session` each have one collection.
  A session stores a project ID. `hug.Reference(projects, label="title")`
  gives the input a searchable title and rechecks the ID on submission.
  Reusing `ProjectID` in `Session` also checks it inside the transaction
  and prevents removing a project while a session refers to it.
- `identify` chooses the member. The page requests `_actor` from this
  provider. There is no editable member field. These two disposable
  codes are intended only for local testing.
- `hug.required_if` requires a handoff note when the status becomes Done. `check_time` checks
  the transition against the previous record inside the update. Supplying
  the observed revision to `sessions.update` prevents a lost change.
- `_row` selects four stored fields and asks for the observed ID and revision
  with `with_revision=True`. It supplies the project title, status and local
  times separately. See [displaying selected fields](related-records.md#display-selected-fields-from-a-snapshot).
  The table chooses the column order, maps editable fields and connects
  both successful actions to Recent. The app has 128 nonblank Python lines.

## Save a project and its first task together

The workshop normally lets someone choose an existing project. For a
different workflow, create both records at once. In the workshop module
the two collections already use the same database object, `db`.

```python
def start_project(title: str, *, _actor):
    with db.transaction():
        project = projects.add(Project(title, _actor))
        start(project, "Cut", "", _actor=_actor)
    return "Project and first session saved."
```

The first session sees the new project immediately. Other connections see
both changes after commit. Let an error leave the block to undo the entire
group. Catch a conflict **outside** the block if both changes must succeed.
Catching a failed operation inside lets earlier successful changes commit.
Wait for commit before showing generated IDs or performing external effects.

Keep the block synchronous and short. It takes a writer lock and can create
the SQLite file. Use one store instance, even when two handles would name
the same file. Run backups, migrations and exports separately. The store
cannot roll back external effects such as a message you sent. Calling
`start` directly runs ordinary Python. The collection still enforces its
own constraints and references.

## Retire a choice and keep its history

Give Project a field `archived: bool = False` and declare the policy on
the selectable ID. Use the same annotation on the stored session and form.

```python
ProjectID = Annotated[int, hug.Reference(projects, label="title", archived="archived")]
```

After checking permission, call `projects.update(entry, revision, archived=True)`.
Searches omit it. A stale submission or a new link fails even if someone
still has the old ID. Existing sessions can still be corrected without
changing the project. Read historical labels through an authorized
`projects.get(entry)`. A direct lookup bypasses picker policy. Restore
the choice by setting the flag to False with its current revision.
Deletion remains blocked while other records link to it.

For existing data, back up and migrate the boolean field first. Before
retiring any project, review `sessions.plan_migration(link="project")`
and migrate that link alone with a fresh backup as above. Every current
selection must still be active. This change cannot remove an owner check.
