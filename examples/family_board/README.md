# Around the house

Make a checklist for a shared computer in one Python file. Try it with
fictional chores first. Anyone at the computer can read and change them.

## Get a working board

Use the matching Linux core and Flutter wheels from this revision. The
author and recipient need no Flutter SDK. Start with an empty writable
folder and copy [app.py](app.py) into it. From that folder, with a fresh
Python 3.12 virtual environment active, run the following. Set WHEELS to
the directory containing both wheels.

```sh
python -m pip install --no-index --find-links="$WHEELS" 'hug[ui]'
hug ui app.py --page /
```

Add **Feed cat**. Check it off. Uncheck it to correct a mistake. Enter
only spaces and check that the field stays editable. Close and reopen.
The list lives in chores.sqlite3 beside the script. A draft stays in the
window only. Sessions expire after an hour without a request. Typing
does not extend that time. If a submission is rejected after expiry,
copy the draft before reopening. No chore was added by the rejected
request. Copying the script alone gives another household a blank
board. The board shows the 50 newest tasks, including completed ones.
Older records stay in the database.

For Flutter in a browser on this computer, run `hug web app.py --page /`.
Keep the launch link private. To reopen the board, use the original link
printed in the terminal. A browser reload loses the launch secret. Try two windows. Check the same chore in
both. The second edit should show a conflict and the current list. Use
Refresh to pick up other edits when you have no change to submit.

## Back up and restore

After the first save, stop the app. From the folder with app.py, run

```sh
python -c 'from app import db, chores; db.backup("kitchen-copy.sqlite3", verify=[chores])'
```

Choose a new backup filename each time. Keep backups private. To check
a restore, copy app.py into another empty folder, copy the backup there
as chores.sqlite3 and run the copy. Check the tasks before relying on it.
Keep the original folder intact.

## Make it yours in an afternoon

1. Replace the heading and change the two background colors in item().
2. Replace the word "chore" with "errand". Keep the collection name
   unchanged so existing entries remain available.
3. In a **fresh** copy of the script, add `owner: str = ""` to Chore and
   add `owner: str = ""` after task in add_chore. Store it with
   `Chore(task, owner=owner.strip())`. Use
   `f"{row.record.task} · {row.record.owner or 'Anyone'}"` as the
   checkbox label. The form gets the new input from the function.
   Only use names you intend everyone at the computer to see.
4. Test an invalid draft, a stale change and a restart. To change an
   existing database, first review [storage](../../python/hug/store.py)
   and rehearse the schema change on a verified copy.

The next tests are a grocery list with quantities and a timer with named
activities. A private phone version needs authenticated access and a
device trial. No data is shared across computers by this example.
