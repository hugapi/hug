# Recover a private issue tracker

Use the [SQLite example](../examples/issues/persistent.py) to rehearse a
recovery on one trusted local machine. It keeps the disposable tracker's
two-account model. Each successful status change appends a revision in the
same transaction that checks the account, owner and last seen revision.
The issue title and owner stay fixed. Operators can review successful changes
in SQLite. The HTTP API exposes only the owner's current issues.

## Run the exercise

From a checkout with Hug installed, run this command for the automated
round trip. It uses fresh credentials, disposable directories and loopback
HTTP. It never opens a database in the checkout.

```bash
python -IB -m unittest discover -s tests -p test_issue_recovery.py -v
```

For a manual drill in Bash, keep the same shell and use fictional data.
The app opens an existing `issues.sqlite3` in the working directory.
The recovery tool needs a private local filesystem supporting hard links.

```bash
umask 077
work=$(mktemp -d)
mkdir "$work/live" "$work/recovered"
cp examples/issues/{issues,persistent}.py "$work/live/"
cp examples/issues/{issues,persistent}.py "$work/recovered/"
python research/issue-recovery.py init "$work/live/issues.sqlite3"
rotate_tokens() {
    export ISSUES_ADA_TOKEN="$(python -c 'import secrets; print(secrets.token_hex(32))')"
    export ISSUES_LIN_TOKEN="$(python -c 'import secrets; print(secrets.token_hex(32))')"
}
rotate_tokens
(cd "$work/live" && exec hug dev persistent.py) &
server_pid=$!
```

Use the [request helper and stale edit exercise](../examples/issues/README.md#recover-from-a-stale-edit)
from the two-list demo. Start at the `url` prompt above that section and use
the URL just printed. Skip that demo's server launch. Create an issue as Ada,
close it at revision 1, and try the stale edit. The issue should stay closed
at revision 2. Disable Lin, stop the worker and wait for it to exit.

```bash
issues_as "$ISSUES_LIN_TOKEN" "${url}issues/revoke" --json '{}'
kill "$server_pid"
wait "$server_pid"
python research/issue-recovery.py backup "$work/live/issues.sqlite3" "$work/snapshot.sqlite3"
python research/issue-recovery.py check "$work/snapshot.sqlite3"
```

Stop **all** users of the files first. A SQLite sidecar or lock can indicate
an unfinished transaction. If refused, preserve the whole directory and
investigate before trying again. Never delete a journal to force a copy.
The tool cannot detect an idle worker. Keep the original store and snapshot
untouched while checking the candidate.

Reconcile access against current account decisions, including revocations
after the backup. A snapshot alone cannot establish who still has access.
This drill assumes Ada is still authorized. Repeat `--allow` only for
independently confirmed accounts. Omission locks both accounts. A revocation
in the snapshot always wins, even over an explicit allow. Rotate both tokens
and close old clients before starting the recovered app.

```bash
python research/issue-recovery.py restore "$work/snapshot.sqlite3" "$work/recovered/issues.sqlite3" --allow ada
python research/issue-recovery.py check "$work/recovered/issues.sqlite3"
rotate_tokens
(cd "$work/recovered" && exec hug dev persistent.py) &
server_pid=$!
read -r -p 'Recovered Hug URL: ' url
issues_as "$ISSUES_ADA_TOKEN" "${url}issues"
issues_as "$ISSUES_LIN_TOKEN" "${url}issues"
kill "$server_pid"
wait "$server_pid"
unset ISSUES_ADA_TOKEN ISSUES_LIN_TOKEN
```

Expect Ada's closed revision 2 and HTTP 403 for Lin. If anything differs,
keep the candidate offline. Review the snapshot and account decisions
before retrying in another fresh directory. Reconcile any post-backup edits
separately. Restoring an older revision can reuse a revision number, so
discard stale drafts and reread current issues before editing.

## Evidence and limits

The [installed tests](../tests/test_issue_recovery.py) exercise the API and
page on Linux CPython 3.12. They check the original, snapshot and restored
histories, rejected stale and foreign updates, token rotation, page denial,
rollback on ignored audit inserts, and refusal to replace an existing file.
The [two-worker check](../tests/test_persistent_restart.py) sends two
updates for one revision and verifies exactly one applies. It checks
account separation again after restoring and restarting. Concurrent
client starts do not establish overlapping SQLite execution.
The [tool](issue-recovery.py) verifies SQLite integrity, exact schema,
foreign keys and contiguous revisions starting open before publishing a
candidate. It rejects unknown schema versions without migration.

These checks cannot authenticate a backup, detect a missing tail of valid
history, or recover lost edits. The database contains plaintext issue data.
Use trusted files only. This exercise covers offline logical recovery.
It does not test power loss, hostile file changes, storage encryption,
production authentication or off-machine backup retention.
