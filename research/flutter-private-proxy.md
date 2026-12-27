# Two signed-in Flutter browser clients over loopback HTTPS

This is a disposable Linux rehearsal for [the fictional workshop](../examples/workshop_team/app.py).
It tests a shared SQLite file with two separately authorized members through a
reverse proxy. Both Chromium contexts run on one machine. It does not connect
phones, offer a LAN listener, install certificates or enable remote deployment.
The [Rust HTTP service deployment guide](../docs/proxy.md) covers a different server.

## Private app shortcut

For the signed-in Flutter application on a dedicated, trusted HTTPS origin,
open **/install/** at the root of that origin. Check the displayed address.
Use the browser's install or home screen menu if offered. To open the app,
paste the current full private HTTPS link for that same address, choose
**Continue to sign in**, then sign in as a member. A new launch requires both
steps. Reload after a stale link and obtain the current link from the operator.
Never paste a private link into an unfamiliar origin.

The ordinary local worker uses a temporary port. It does not advertise
installation or offer a link field over HTTP, even on loopback. The laboratory
uses a short-lived HTTPS origin only to rehearse these steps. A real shortcut
needs the same trusted origin for its lifetime. Retiring a service means
retiring the shortcut, too. This experiment grants no remote access.

The browser can retain the generic name, icon, origin and launch path.
The [manifest identity](https://developer.mozilla.org/en-US/docs/Web/Progressive_web_apps/Manifest/Reference/id),
scope and [start URL](https://developer.mozilla.org/en-US/docs/Web/Progressive_web_apps/Manifest/Reference/start_url)
all use `/install/`. The local icons are 192 and 512 pixels. The shortcut
never navigates to the pasted link. It checks the exact origin and format,
clears the field and hands the credential to the current Flutter client in
memory. Existing server checks and member authentication still apply.
Clipboard history, browser extensions and password managers are outside the
application's control.

Ordinary direct links remain available. The app clears the fragment before
booting Flutter, but a browser can retain the original URL internally. Chrome
retained a typed direct link in its navigation metadata during this test.
Use the shortcut entry for a launch without a credential in browser navigation.

This is an online shortcut. The client registers no service worker, queues no
writes and does not cache personal records for offline use. A disconnected cold
start fails. Reconnect before reopening. Installation support and menu wording
[vary by browser](https://developer.mozilla.org/en-US/docs/Web/Progressive_web_apps/Guides/Making_PWAs_installable).

## Reproduce

Use a checkout with Caddy 2, OpenSSL, Bubblewrap, Chrome and two disposable
Python virtual environments created with the system Python. Install Playwright
in the driver environment and matching hug and hug-flutter wheels in the app
environment. This Linux example assumes Caddy is on PATH and Chrome is under
`/opt/google/chrome`. Run from the repository root. Set `DRIVER` and `APP` to
the absolute paths of those two environments.

```bash
(
  set -eu
  : "${DRIVER:?Path to Playwright environment}" "${APP:?Path to installed app environment}"
  caddy="$(command -v caddy)"
  env -i HOME=/tmp LANG=C.UTF-8 PATH=/bin:/usr/bin \
    bwrap --unshare-all --die-with-parent --new-session \
    --ro-bind /usr /usr --symlink usr/bin /bin --symlink usr/lib /lib \
    --symlink usr/lib64 /lib64 --ro-bind /etc /etc \
    --ro-bind /opt/google/chrome /opt/google/chrome \
    --proc /proc --dev /dev --tmpfs /tmp --tmpfs /run \
    --ro-bind "$caddy" /run/bin/caddy --setenv PATH /run/bin:/usr/bin:/bin \
    --ro-bind "$PWD/tools" /work/tools --ro-bind "$PWD/flutter" /work/flutter \
    --ro-bind "$PWD/examples/workshop_team" /work/examples/workshop_team \
    --ro-bind "$DRIVER" /driver --ro-bind "$APP" /app --chdir /work \
    /driver/bin/python -IB tools/check_flutter_proxy.py \
    --venv /app --chromium /usr/bin/google-chrome
)
```

The driver checks that only loopback is present before launching the worker.
It supplies a fresh pair of synthetic member codes to the example and starts
`hug web --sign-in --no-open app.py`. Neither the worker link nor the codes
are printed. The temporary proxy receives its configuration over stdin with
logging, automatic HTTPS, persistence and the admin API disabled. Chromium
accepts the temporary TLS key by its public key fingerprint. The Playwright
driver also needs the temporary certificate to intercept a real acknowledgement
before discarding it.

The driver injects a temporary trial header for the two contexts. This lets
Caddy restrict even the static shell before sign-in. The worker launch secret
lives in the URL fragment and cannot gate an initial GET at the proxy.
Caddy accepts the exact loopback TLS authority and checks the POST Origin
before translating those values to the worker's loopback HTTP address. It
strips the trial header. The worker still checks its own Host, Origin and
session, then checks application identity separately. No client-supplied
forwarding headers confer authority.

## Evidence and limits

Installed Linux pair `fc9638e8`, Chrome 159, Playwright 1.66.1 and Caddy 2.11.9
passed the following checks in an isolated network namespace.

- Missing trial header, wrong authority, missing, null, duplicated or
  wrong-scheme Origin and incorrect launch secret were refused. A bad member
  code returned a denial. The static shell and session kept no-store and
  frame restrictions.
- Kim (390 CSS pixels) created a project. Jo (360 pixels) found it and started
  a session. Kim refreshed on return, filtered rows, corrected a missing note
  and saved revision two. Jo's concurrent correction was refused as stale.
- Jo reviewed the replacement draft. The driver dropped the acknowledgement
  after the worker accepted revision three. A second save made no request.
  Reconnect checked just the existing session. Explicit refresh and reopening
  showed revision three, with no replay.
- Revocation and sign-out removed private content. A simulated changed launch
  rejected the old session. The same workflow passed directly over HTTP.
  Initial HTTPS runs intermittently missed the interruption message using an
  unscoped text locator. Three consecutive runs passed with assertions scoped to
  Flutter semantics.

This leaves real device browsers, remote authentication, durable sharing and
a production Flutter server unverified. The trial header and pinned test key
belong to this isolated driver only.

## Shortcut rehearsal

With core `0090e687`, the installed `6c37d740` renderer and a second build
including the stale-link recovery message, `tools/check_flutter_proxy.py`
also ran [the private shell checks](../flutter/test_web_shell.py).

- Chrome reported no installability errors in a temporary, non-incognito
  profile inside the network namespace. Both icons decoded at the declared
  sizes. A cold offline reload failed with the disconnected network error.
- In a separate 320-pixel context, opening the shortcut made no session POST.
  A different origin, query parameter and truncated link failed locally.
  A stale credential reached only the open check and requested a fresh link.
  A current link still required member sign-in. Reload showed the empty
  entry screen again.
- The shortcut's navigation entries, including typed URLs, contained neither
  the private link nor the member code. The rehearsal checked cookies, web
  storage, IndexedDB, Cache Storage and service worker registrations. All
  remained empty. Observed responses used `no-store` and all requests stayed
  on the private origin. The separate direct-link test checked cleaned
  navigation URLs with the typed-link limitation explained above.

No installation was performed. Device launch behavior, home screen icons,
mobile browser credential managers and behavior after OS eviction remain
unverified.
