# Local alpha candidate

Qualification targets Linux x86-64 with standard CPython 3.12. These instructions
assume a trusted, staged wheelhouse. No package index or public release is
assumed. Check the external qualification report before relying on a target.

| Status | Scope |
| --- | --- |
| Supported scope for qualification | Direct Python, CLI, static discovery and previews, local HTTP and OpenAPI, semantic HTML, single-user stdio MCP and interactive Linux TUI |
| Requires paired client qualification | Linux Flutter desktop and local Flutter web on the tested browser. Keep the renderer and core from the same manifest. |
| Experimental | Studio editing and recovery, tasks, GraphQL, bespoke surfaces, offline Android Python on x86-64, independent execution and sync |
| Deferred | Multi-user stdio authority and revocation, standalone recipient upgrade and rollback |
| Unverified here | Physical phones, ARM, iOS, Windows, macOS, other Python and browser versions, independent human comprehension and assistive technology |

## Review one change

Follow [installation](installation.md) in a new directory. Start with the
function in the site example. Save it as app.py.

```python
def shipping(weight: float):
    return weight * 1.25
```

Run `hug inspect app.py:shipping`, then `hug run app.py shipping 4`.
Expect 5.0. A proposed change adds $10 for express. Before accepting it,
check the default and the amount. Decline any request to buy postage.
A quote has no authority to place an order. Save the original outside the
project, then replace the function with the reviewed version.

```python
def shipping(weight: float, express: bool = False):
    return weight * 1.25 + (10 if express else 0)
```

```sh
python -c 'from app import shipping; assert (shipping(4), shipping(4, True)) == (5, 15)'
hug run app.py shipping 4
hug run app.py shipping 4 --express
```

Try `oops` in place of 4. Correct it and retry. Open one host at a time
with `hug tui app.py`, `hug serve app.py`, `hug web --html app.py`,
`hug ui app.py` or `hug web app.py`. Select Express to compare the two
prices. See [MCP setup](mcp.md) for the local client. Use the same file
with [offline Android](application-sharing.md#offline-android-app).
Restart hosts and rebuild the APK after changing the file. Restore the
original to undo the edit. Confirm 4 still costs $5 and the extra option
is gone. This example validates numeric conversion. It defines no minimum
weight, payment, shipping label or persistence.

## Moving from Hug 2

Keep your original environment. Start a separate project and copy a pure
function and its tests first. Check Python calls before adding adapters.
Review inferred names with inspection and previews before starting a host.
Register each interface explicitly to narrow that interface. A CLI registration
does not narrow HTTP or MCP. Check both allowed and refused names. Port
authentication, middleware, response formats and error contracts individually.
Retest failures and data exposure before retiring any older service.
