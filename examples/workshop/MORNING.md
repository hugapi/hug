# A workshop in five minutes

Open a fresh terminal and run `~/Projects/hug-beta/start`. Type `hug-morning`
to repeat this guide. Only run trusted code. Use fictional data.

One function now leads to a journal you can correct across restarts.
A dataclass describes the row. SQLite supplies identity and revisions.
One line links the table to both successful actions. The Python still
says which fields can change and who can act.

## Five things to try

Start here in the beta shell. Run each experiment separately. Close
the window or press Ctrl+C before continuing. Parentheses keep you here.

    cd "$HUG_BETA_HOME/projects/workshop"

1. Try 007 in the two-line ticket. Compare it with a typed form.

       (cd label && hug ui ticket)
       diff -u label/file.py typed/file.py

2. Save Sand with quantity 2 and note Birch. Select Edit on the row,
   change quantity to 4 and submit. The row keeps its number. Earlier
   copies need the entry and revision typed into the correction form.

       (cd journal && hug ui --flutter file.py)

3. Reopen that database in a browser or native Flutter. Read today's
   totals. The report uses local occurrence day, even for late entries.

       (cd journal && hug web file.py)
       (cd journal && hug ui --flutter file.py)
       (cd journal && hug web --flutter file.py)
       (cd journal && hug run review "$(date +%F)")

4. Inspect a rule and its examples without importing code. Then run
   the cases. Zero works. Negative weight fails before the function runs.
   In the browser, try Examples → International to prefill a new tab.

       (cd invariants && hug inspect quote_shipping --examples)
       (cd invariants && hug test quote_shipping --interfaces)
       (cd invariants && hug run quote_shipping -1)
       (cd invariants && hug web quote_shipping)

5. Watch two fictional members share one temporary log, resolve a
   conflict, restart and lose access. This starts its own local server.

       (cd shared && python -I trial.py)

## Start your own

    cd "$HUG_BETA_HOME/projects/workshop/blank"
    hug docs --manual

Save this as file.py in the empty folder with your usual editor.

    def ticket(task):
        return f"Workshop · {task}"

Try `hug ui ticket`, `hug web ticket`, `hug design ticket` and
`hug design --web ticket` one at a time. Use `hug inspect file.py --layout`
to see why automatic layout skips this untyped input. Change it to
`task: str` to join the automatic layout and enable `hug run ticket 007`.
Use `hug-guide` for the shipping commands.

Add one capability at a time. Read `../README.md` for the measured changes,
a one-button alternative, a new category and backup instructions.

1. typed adds choices and a quantity default.
2. bounded adds a positive quantity rule and an example.
3. remember adds a note, two UTC times and local SQLite storage.
4. history adds a recent table that refreshes after saving.
5. journal adds revision-checked edits. Read file.py for the whole page.

## Limits

The desktop journal writes locally. Browser apps use a loopback server
on this computer. The journal has no login. Keep databases and backups
private. After a lost response, refresh and check before submitting again.
Repeated adds can duplicate rows. Edits require the visible revision.
For experimental Range and Length annotations, edit Python directly.
This Studio cannot preview those forms.

The native Android development APK worked in an emulator through a tunnel
to a trusted computer. On-device Python ran separately. The APK still
needs its host. An iOS project is ready for Mac testing. No iPhone or
simulator run yet. There is no remote sign-in or offline synchronization.

## Installed versions and recovery

Hug 3.0.0a2 82936ec905f0b330097d6b54dcc67f00bd040887
Studio 0.1.0a1 c04b15d5156fefac12e8dbae516bbcaf9aa4be37
Protocol 3.0.0-alpha.2+protocol.28, Python 3.12.16, PySide6 6.12.1
Flutter 3.50.1 / Dart 3.14.0, bundle flutter-9968c57e0db4113b
Renderer source 32981305045eda1ad8b6b69e535d521324dc26af

Exit the beta shell. Run `~/Projects/hug-beta/start status`.
Use `~/Projects/hug-beta/start rollback` for core
9ab7782c33ce4a1fd1b782e497e61e2e2575714b with the same Studio and
flutter-351a5bc98dc4d7b6. Use `~/Projects/hug-beta/start update` to
return to the staged version. Reopen start after either change. Open
terminals keep their versions. Neither command restores files or data.
New workshop features need the new version.
