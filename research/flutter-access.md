# Flutter issue review under changing access

On 26 December 2026, a Linux trial used the installed `3e373a46` CLI
and Python adapter with the persistent [issue example](../examples/issues/).
Private KWin Wayland and Chromium 161.0.8219.4 ran with loopback only.
The desktop driver used AT-SPI. Playwright used Flutter's browser semantics
and password input. Both exercised the actual client, provider and SQLite
transactions. Only synthetic test data was used.

The original desktop client passed. In Chromium a rejected credential
left the focused Authorization input read-only even after clicking it.
A second attempt entered zero characters. [SignIn](../flutter/lib/sign_in.dart)
now clears the controller and removes the password field while the provider
is pending. On denial it creates a fresh, focused, masked editor.
Both [widget tests](../flutter/test/sign_in_test.dart) and Dart analysis
passed. The additional test holds authentication open through a frame,
checks that a second tap cannot submit and types into the restored field.

For the client retest the same installed CLI ran with freshly built web
and Linux release assets mounted read-only over its original assets in
separate namespaces. No installation was modified. Both clients passed
the following sequence twice, once for revocation on Save and once on
Refresh. A desktop test driver that switched private D-Bus sessions in one
process lost the second accessibility tree. Running a fresh AT-SPI process
per private compositor passed. Neither test measures spoken feedback.

## Reproduce in a disposable project

Use one fresh directory and process for each combination. In a private
shell with an installed Flutter-enabled hug on PATH, start at the checkout
root. Supply two distinct disposable 64-character lowercase hex strings
via the issue example's environment variables. Use fresh test values
and keep them out of history, logs and source files.

```bash
trial=$(mktemp -d)
cp examples/issues/{issues,persistent}.py "$trial/"
python3 -IB research/issue-recovery.py init "$trial/issues.sqlite3"
cd "$trial"
python3 -IB - <<'PY'
import sqlite3
with sqlite3.connect("issues.sqlite3") as db:
    db.execute("INSERT INTO issues VALUES ('i1','ada','Fictional birch'), ('i2','lin','Fictional maple')")
    db.execute("INSERT INTO history(issue_id, revision, status) VALUES ('i1',1,'open'), ('i2',1,'open')")
PY
```

Save the following as `review.py`. The probe logs only fictional writer
arguments. The provider, account checks, queries and conditional update
are the existing example's. Its transaction checks ownership and revision
even if the display has not refreshed.

```python
from pathlib import Path

import hug
from persistent import _page_actor, my_issues, update_issue


def revise(issue_id: str, revision: int, status: str, *, _actor: str):
    with Path("calls").open("a") as log:
        print(issue_id, revision, status, file=log)
    if status not in ("open", "closed"):
        raise hug.InputError("status", "Use open or closed.")
    result = update_issue(issue_id, status, revision, _actor=_actor)
    if not result.applied:
        raise hug.InputError("revision", "Refresh and review the newer issue.")
    return "Saved status."


@hug.page("/", provide={"_actor": _page_actor})
def review(*, _actor: str):
    editor = hug.form(revise, button="Save status")
    return hug.column(
        hug.heading("Review issues"),
        hug.table(
            my_issues,
            columns=["issue_id", "revision", "title", "status"],
            refresh_on=editor.success,
            edit=editor.from_row(
                identity="issue_id", revision="revision", fields={"status": "status"}
            ),
        ),
        editor,
    )
```

1. Launch `hug ui --sign-in review.py` or
   `hug web --no-open --sign-in review.py`. For the browser open the
   printed private URL locally. Submit Invalid. Expect a sign-in error,
   no issue rows and no calls file. Retry without reloading by entering
   Bearer, a space and the value of `ISSUES_ADA_TOKEN`. Expect Fictional
   birch only. Lin's Fictional maple must stay absent.
2. Select **Edit issue_id i1** and change Status to closed. In a second
   terminal in the same trial directory commit a competing update.

   ```sh
   python3 -IB - <<'PY'
   import sqlite3
   with sqlite3.connect("issues.sqlite3") as db:
       db.execute("INSERT INTO history(issue_id,revision,status) VALUES ('i1',2,'closed')")
   PY
   ```

3. Press **Refresh**, then **Save status**. Expect “Refresh and review the
   newer issue.” The editor must retain closed and the observed revision 1.
   The first call is `i1 1 closed`. Only the competing writer has committed.
4. Discard the draft and edit the row again. Check revision 2. Change
   Status to open, save and expect “Saved status.” The second call is
   `i1 2 open`. Reopen Edit and type PrivateDraft at revision 3.
5. In the second terminal revoke Ada. This changes the database without
   sending an event to the client.

   ```sh
   python3 -IB - <<'PY'
   import sqlite3
   with sqlite3.connect("issues.sqlite3") as db:
       db.execute("INSERT INTO revoked(owner) VALUES ('ada')")
   PY
   ```

6. Press **Save status** or, in the other trial, **Refresh**. Expect
   “Access ended.” The protected heading, row, editor and draft should
   disappear from the accessibility tree on this request. The check does
   not imply immediate revocation while idle or erasure from memory.
   The following checks must still pass.

   ```sh
   python3 -IB - <<'PY'
   import sqlite3
   from pathlib import Path
   assert Path("calls").read_text().splitlines() == ["i1 1 closed", "i1 2 open"]
   with sqlite3.connect("issues.sqlite3") as db:
       assert db.execute("SELECT issue_id,revision,status FROM history ORDER BY issue_id,revision").fetchall() == [
           ("i1", 1, "open"), ("i1", 2, "closed"), ("i1", 3, "open"), ("i2", 1, "open")
       ]
   PY
   ```
