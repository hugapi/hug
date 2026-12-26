# Try a registered app behind a local HTTPS proxy

This is an experimental single-worker deployment exercise on Unix.
Keep it on a test machine with fictional data. Run the proxy and the
application under the same dedicated account. A private application socket
does not authenticate visitors. Configure the proxy's access policy first.

## Run the isolated exercise

Use a Unix virtual environment containing the Hug 3 development wheel.
Install Caddy and OpenSSL separately. Run this from the repository root.

```sh
python -IB tools/check_proxy.py
```

The check starts Caddy on a temporary IPv4 loopback port. It checks the
adapted configuration before serving. Automatic HTTPS, the admin endpoint
and system trust installation are disabled. The client trusts a short-lived
localhost certificate only for this test. An ephemeral request header gates
the upstream and is stripped at the proxy. This is a test fixture. Choose
a real access policy before connecting visitors.

On Linux x86-64 with CPython 3.12 and Caddy 2.11.9, the timer returned
125 through JSON and a submitted form. The proxy rejected requests without
the trial credential. The board rejected a wrong origin and a bad form
token. An invalid email left storage untouched. A valid submission
redirected to the board and showed the escaped message to a second client
without the email.

## Recover the board

The exercise takes a SQLite backup while the worker is running, then
posts another message. A normal restart retained both messages and
rejected the old form. The check stops that worker and restores the
backup into a fresh private directory, leaving the newer database
untouched. Both copies passed SQLite's integrity check. Through the
same HTTPS address, a new worker served the first message, omitted
the later one and accepted a fresh post. The public table still
excluded the email.

The missing second message illustrates the recovery point. A snapshot
cannot recover later writes on its own. Protect backups like the database
because they include private fields. This exercise uses one machine
and temporary storage. It does not test host loss or off-site recovery.

## Plan for new visitors

The current worker holds at most 512 simultaneous form sessions per
route registration. A session expires 30 minutes after creation. Opening
another form on that route with the same valid cookie reuses the session.
At capacity, a new form visitor receives HTTP 503. Existing visitors can
continue with their current sessions. Use a dedicated read-only endpoint
for health probes. Repeatedly fetching a form without keeping cookies can
consume the entire allowance. Expiry prevents reuse. The worker reclaims
expired entries when opening forms on that route or when it shuts down.

Pages without forms need no new session. Display-only layouts also omit
the update script. A table still supports paging and refresh, and each
request runs the application's access checks. If a route switches from a
form to a read-only layout, opening that layout with the same cookie
retires the previous form. Reload before making a new change. If a write
was already in progress, check the result before submitting again.

## Revoke access during a session

The [themed site](site-authoring.md) trial shows Home and Archive to
everyone admitted by the proxy. **A menu link reveals its label and path.**
The app checks access separately. Both a direct request to `/archive`
and a request following the link returned 403 without a trial identity.
Only the authorized request read the fictional notebook. Reusing its
session cookie without that identity failed for both the page and a table
refresh. Importing the table reader from a sibling module left that
module's own `/rows` route unregistered (404).

The exercise then removes Ada's application grant, keeping the same
worker, identity, proxy credential, session cookie and form token.
The full page, table refresh and form submission all returned 403.
The reader log stayed unchanged and the writer never ran. Restoring
the grant allowed that same submission through once with a 303 redirect.
This tests application policy on subsequent requests. It does not log
the visitor out, cancel an in-flight operation or revoke a proxy credential.

All five workers exited cleanly on SIGTERM. Temporary files including
the key and database are removed when the check exits normally.

## How to connect a test worker

Review the registered routes, static files, storage and access rules in
the trusted app first. From the checkout in a private Unix environment,
run the timer with a fresh directory. Stop with Ctrl+C.

```sh
umask 077
run_dir=$(mktemp -d)
run_dir=$(cd "$run_dir" && pwd -P)
hug start examples/timer/timer.py --origin https://localhost:8443 --socket "$run_dir/app.sock"
```

The command starts the worker only. It reserves the socket path before
importing the app or entering [lifespans](lifespan.md). The socket refuses
connections until setup succeeds and the router is built. This prevents a
running proxy from queuing a write during startup. Wait for the ready
message before routing traffic. Always release resources in `finally`.

A SIGTERM during import or lifespan setup can interrupt startup before
the worker installs its graceful shutdown handlers. Treat this like a
crash. Cleanup may be incomplete and the reserved path may remain.

The worker serves every registered
web route and asset mount with reload disabled. Cover *all* paths with the proxy
access policy. A separate UI registration does not inherit a JSON route's
permissions. Review form defaults for sensitive values.

- Use a short absolute socket path in a real directory owned by the
  worker with mode 0700. Keep its ancestors and all processes sharing
  that account trusted. Never replace the path during startup or cleanup.
  Occupied names fail. After a crash, check for a running worker and
  use a fresh directory if unsure.
- Terminate TLS at the proxy. Configure a dedicated hostname, access rules,
  request size and time limits, and a private upstream. For Caddy see
  [Unix upstream addresses](https://caddyserver.com/docs/caddyfile/directives/reverse_proxy).
  The exercise uses HTTP/1.1 on both sides. Preserve the original Host
  and Origin. Hug checks Host and any supplied Origin against the configured
  HTTPS site. Forwarding headers cannot select a different site.
- Use a lowercase ASCII hostname and optional port, omitting 443. Exclude
  paths, credentials and trailing slashes. The form uses a
  [host-only cookie](https://developer.mozilla.org/en-US/docs/Web/HTTP/Reference/Headers/Set-Cookie)
  with Secure, HttpOnly, SameSite=Strict and Path=/. Avoid sharing a host
  across applications even on different ports. A session or a matching
  origin alone grants no application permissions.
- Use one worker. Sessions are held in memory. Reload a form after a
  restart. Persist important writes independently and verify them before
  retrying after a lost response. Restrict log access, including proxy
  logs and Python output. Set proxy timeouts in both directions. During
  [shutdown](drain.md), HTTP connections have one second to finish.
  Python cleanup can take longer. Wait for process exit before
  starting a replacement. Socket disappearance alone is insufficient.

This exercise has no provider account, public service or deployment timing.
Supervision, certificate rotation, off-site recovery, proxy credential
revocation, shutdown under load and independent review remain release work.
