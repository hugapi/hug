# Hand off a workshop session

Two people can work on one project without overwriting each other's notes.
Try this offline with **two separate browser profiles on the same computer**.
Use fictional data. Both members may see and change every row.
Anyone with file access can read the database directly.

## Start in a fresh folder

In the Flutter beta shell, start at the root of a matching hug checkout.
Copy just the example into a new folder. If you already have a disposable
copy, start in its folder and skip the first three commands.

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
The other person explicitly refreshes. If a save is interrupted, use
**Refresh** or reopen the original private URL and sign in again. Verify
the revision and note before deciding whether another write is needed.
Reopening loses unsaved drafts.

To test revocation, create an empty file called `Kim.revoked` beside
`app.py`. Refresh as Kim. The next protected operation ends the session.
Jo still has access. This cannot erase data already seen by Kim.

## Change one rule and reopen

Sign out as Jo and stop the server with Ctrl+C. In `start`,
change `Literal["Cut", "Sand", "Paint"]` to
`Literal["Cut", "Sand", "Paint", "Polish"]`. In the same shell run
`hug ui --sign-in app.py`. Sign in as Jo and check the original row before
starting a new **Polish** session. The stored task is already a string,
so this choice change needs no migration. For record changes, see
[adding a field](2.-message-board.md#add-a-field-to-an-existing-collection).

Close the app. Run `unset WORKSHOP_KIM WORKSHOP_JO` in the shell.
This loopback trial has no phone pairing, cloud sync or background alarms.

## Read the application in small steps

- Start with [one function and a practice journal](offline-trial.md).
  In the team example, `Project` and `Session` each have one collection.
  A session stores a project ID. `hug.Reference(projects, label="title")`
  gives the input a searchable title and rechecks the ID on submission.
- `identify` chooses the member. The page requests `_actor` from this
  provider. There is no editable member field. These two disposable
  codes are intended only for local testing.
- `hug.require` checks the submitted status and note. `check_time` checks
  the transition against the previous record inside the update. Supplying
  the observed revision to `sessions.update` prevents a lost change.
- `_row` picks display values. The table lists the public columns, maps
  editable fields and connects the two successful actions to Recent.
  The Python file has 136 nonblank lines. Explicit time formatting, project
  title lookup and repeated column names account for much of the display code.
