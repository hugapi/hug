# Two private issue lists

Run this disposable example on a trusted local machine. It uses plain HTTP
on loopback. Use fictional issues and fresh random tokens for this run.
All issues disappear when the worker reloads or stops.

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
    [[ "$1" =~ ^http://127\.0\.0\.1:[0-9]+/issues(/status)?$ ]] || return 1
    printf 'Authorization: Bearer %s\n' "$token" | curl -q -sS --noproxy '*' --header @- "$@"
    printf '\n'
}

issues_as "$ISSUES_ADA_TOKEN" "${url}issues" --json '{"title":"Label the weight field"}'
issues_as "$ISSUES_ADA_TOKEN" "${url}issues"
issues_as "$ISSUES_LIN_TOKEN" "${url}issues"
```

Ada sees one open issue. Lin sees an empty list. Copy Ada's `issue_id`
to close her issue. The same request with Lin's token returns HTTP 403.

```bash
read -r -p 'Issue ID: ' issue_id
issues_as "$ISSUES_ADA_TOKEN" "${url}issues/status" \
    --json "{\"issue_id\":\"$issue_id\",\"status\":\"closed\"}"
kill -INT "$server_pid"
wait "$server_pid"
unset ISSUES_ADA_TOKEN ISSUES_LIN_TOKEN
```

The provider reads the authorization header and supplies `_actor`.
Every operation selects that account's dictionary before reading or writing.
The empty `__all__` keeps automatic UI and API discovery disabled.
Only the three explicitly registered routes serve application data.
