# Workshop journal

Track visits by person and activity. In a fresh directory with a copy
of file.py, run `hug web file.py`. The local SQLite file stays in that
directory. Anyone with access to it can read or change the records.
Use fictional names. No accounts, sync or cloud setup are needed.

1. Create Glazing and Ari once. In Record, choose both and save a visit
   without a note. The timestamp displays in your local time.
2. Filter Visit history by **No note** and apply. Edit the row, type
   **Cooled** and save. Return to **All** to see the completed visit.
3. For a shared name change, copy Activity ID into Entry and Revision
   into Revision. Rename Glazing to Blue glaze. Every visit linked to
   that activity now shows the new title. Note Revision belongs only
   to the visit. If another window saved first, refresh and compare
   the current row before reapplying your change.
4. Close the server and open `hug ui file.py` in the same folder.
   Look for Ari, Blue glaze and Cooled together.

## Repeat with commands

Start with another fresh copy of file.py. The shell captures generated
IDs because different collections can share a sequence.

```sh
activity=$(hug run create_activity Glazing)
person=$(hug run create_person Ari)
visit=$(hug run record "$activity" "$person")
hug run correct_note "$visit" 1 --note Cooled
hug run rename "$activity" 1 'Blue glaze'
python -B -c 'import file; row, = file.recent().items; assert (row["person"], row["activity"], row["note"]) == ("Ari", "Blue glaze", "Cooled")'
```

Repeat the correction with revision 1. Expect a refresh message.
Use the latest Note Revision when you intentionally replace the note.
See the repository’s `docs/real-applications.md` for the location
migration. The separate rehearse.py example uses disposable replicas.
