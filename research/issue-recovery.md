# Recover a private issue tracker

Use the [SQLite example](../examples/issues/persistent.py) to rehearse a
recovery on one trusted local machine. It keeps the disposable tracker's
two-account model. Each successful status change appends a revision in the
same transaction that checks the account, owner and last seen revision.
The issue title and owner stay fixed. Operators can review successful changes
in SQLite. The HTTP API exposes only the owner's current issues.

## Run the exercise

From a checkout with Hug installed, run these commands for the automated
round trip. It uses fresh credentials, disposable directories and loopback
HTTP. It never opens a database in the checkout.

```bash
python -IB -m unittest discover -s tests -p test_issue_recovery.py -v
python -IB -m unittest discover -s tests -p test_persistent_restart.py -v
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

## Protocol 25 replay

Both commands passed on Linux x86-64 with CPython 3.12.16 and SQLite
3.54.1 under `taskset -c 0-3`. The [frozen development wheel](interruptions.md#protocol-25-replay)
and checkout came from `c36c5871c277cc9779b7add02d0cf4aa89a4ac04`.
The installed `hug-3.0.0a2-cp311-abi3-linux_x86_64.whl` had SHA-256
`04df2dd4abf6f52b911f4b22c7c1095388c0092145f3e4e4e122e03d069b1f33`.

The four [recovery tests](../tests/test_issue_recovery.py) included a
restore that explicitly allowed **both** accounts. Lin's revocation in
the snapshot still won. Both old tokens and Lin's replacement got HTTP
403 on the API and page. Ada's new token could read the closed issue
at revision 2. A stale change left it closed and a fresh change reopened
it at revision 3. The post-backup issue stayed in the original store.
The snapshot bytes were unchanged. Other cases checked denial by default,
rollback on ignored audit inserts and refusal to replace an existing file.

The separate [two-worker check](../tests/test_persistent_restart.py) kept
both owners active. Exactly one competing update to Ada's revision 1
applied. After restoring and rotating both tokens, each owner could
reopen their own issue. A final restart showed each owner only their own
revision 3. Concurrent client starts do not establish overlapping SQLite
execution.

## Limits

The issue tracker runs under `hug dev` on loopback HTTP. The
[proxy trial](interruptions.md#access-loss-restart-and-shutdown) checks
HTTPS access loss on a different page. This run did not exercise the
restored tracker behind that proxy.

The [tool](issue-recovery.py) verifies SQLite integrity, exact schema,
foreign keys and contiguous revisions starting open before publishing a
candidate. It rejects unknown schema versions without migration.

These checks cannot authenticate a backup, detect a missing tail of valid
history, or recover lost edits. The database contains plaintext issue data.
Use trusted files only. This exercise covers offline logical recovery.
It does not test power loss, hostile file changes, storage encryption,
production authentication or off-machine backup retention.
