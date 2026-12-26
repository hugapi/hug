# Two private issue lists

Run this disposable example on a trusted local machine. It uses plain HTTP
on loopback. Use fictional issues and fresh random tokens for this run.
All issues and revocations disappear when the worker reloads or stops.
A new worker will accept the configured tokens again. Rotate both tokens
before another trial.

For a separate SQLite variant with the same API, a private page and
durable revocations, follow the offline recovery exercise in
`research/issue-recovery.md` in the repository.
Its database survives restarts. The steps below still use the disposable app.

From the checkout root with Hug installed, use a Bash shell to start the
server in the background. Keep this shell open for the requests below.

```bash
export ISSUES_ADA_TOKEN="$(python -c 'import secrets; print(secrets.token_hex(32))')"
export ISSUES_LIN_TOKEN="$(python -c 'import secrets; print(secrets.token_hex(32))')"
hug dev examples/issues/issues.py &
server_pid=$!
```

Copy the local URL printed by Hug, including its trailing slash, into
`url`. The helper passes the authorization header to curl on standard input
to keep the token out of curl's command-line arguments.

```bash
read -r -p 'Local Hug URL: ' url
issues_as() {
    local token="$1"
    shift
    [[ "$1" =~ ^http://127\.0\.0\.1:[0-9]+/issues(/status|/revoke)?$ ]] || return 1
    printf 'Authorization: Bearer %s\n' "$token" | curl -q -sS --noproxy '*' -w '\nHTTP %{http_code}' --header @- "$@"
    printf '\n'
}

issues_as "$ISSUES_ADA_TOKEN" "${url}issues" --json '{"title":"Label the weight field"}'
issues_as "$ISSUES_ADA_TOKEN" "${url}issues"
issues_as "$ISSUES_LIN_TOKEN" "${url}issues"
```

Ada sees one open issue at revision 1. Lin sees an empty list.

## Recover from a stale edit

Copy Ada's `issue_id`. Try to close it as Lin and then as Ada.

```bash
read -r -p 'Issue ID: ' issue_id
change_status() {
    [[ "$issue_id" =~ ^[0-9a-f]{32}$ ]] || return 1
    issues_as "$1" "${url}issues/status" \
        --json "{\"issue_id\":\"$issue_id\",\"status\":\"$2\",\"revision\":$3}"
}

change_status "$ISSUES_LIN_TOKEN" closed 1
change_status "$ISSUES_ADA_TOKEN" closed 1
change_status "$ISSUES_ADA_TOKEN" open 1
```

Lin receives HTTP 403, just as for an unknown issue. Ada's first update
returns `applied: true` and the closed issue at revision 2. The next request
simulates a second tab that still has revision 1. It receives `applied: false`
with the current issue. Both owner responses use HTTP 200, so check
`applied` before telling the user the change succeeded.

Review the returned issue. If you still intend to reopen it, submit the
revision you just reviewed. Never retry a stale change automatically.

```bash
change_status "$ISSUES_ADA_TOKEN" open 2
issues_as "$ISSUES_ADA_TOKEN" "${url}issues"
```

Ada sees the open issue at revision 3. Each accepted edit consumes one
revision, even if the requested status already matches.

## Revoke your own token

```bash
issues_as "$ISSUES_ADA_TOKEN" "${url}issues/revoke" --json '{}'
issues_as "$ISSUES_ADA_TOKEN" "${url}issues"
issues_as "$ISSUES_LIN_TOKEN" "${url}issues"
kill -INT "$server_pid"
wait "$server_pid"
unset ISSUES_ADA_TOKEN ISSUES_LIN_TOKEN
```

The revocation returns `true`. Ada now gets HTTP 403. Lin can still
read Lin's list. A request cannot select another account to revoke.

The provider identifies the caller from the authorization header.
Under one lock, each operation checks revocation before accessing
that account's issues. A status change checks ownership before comparing
revisions. A write that already committed stands. A request still waiting
for account access when revocation commits is denied, even if its token
already matched. Earlier responses may still be in transit.

The empty `__all__` keeps automatic discovery disabled. Four explicit
HTTP operations expose the example. Run the installed worker checks
from the repository root to rehearse concurrent edits and revocation.

```bash
python -IB -m unittest discover -s tests -p test_issues.py
```

## Try the private inbox with a keyboard

From the directory containing `demo.py`, `tracker.py` and `issues.py`, run
one command on a trusted desktop with Hug, Playwright and Chromium installed.

```sh
python demo.py
```

You can copy just those three files into a fresh directory outside the
checkout. Use the Python environment where you installed the Hug wheel.
For first-time browser setup, run `python -m pip install playwright` and
`python -m playwright install chromium`. The demo downloads nothing.
Use `--browser firefox` or `--browser webkit` to select another installed
Playwright engine. Use `--check` for a headless smoke test.

In the first window, tab to **Title** and press Enter. Tab to the error
link, follow it and type a fictional title. Press Enter. Focus should
return to the empty title field and the new row should appear. In the
second window, activate **Refresh**. Its list should still be empty.
Close the second window to stop the trial.

The launcher starts a disposable `hug dev tracker.py` worker on loopback
and opens isolated browser sessions for Ada and Lin. Each gets a fresh
token. The launcher adds it only to requests for that server. A direct
browser visit without a bearer header gets HTTP 403. Use fictional data
and keep the sessions on the local example.

The browser page lets each user open issues and read their titles,
statuses and revisions, newest first. The worker has its own data.
The JSON routes, status changes and revocation endpoint remain in the
separate command-line exercise above.
