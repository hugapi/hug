# Worker protocol 24 → 25 → 24

On 2026-12-25, the offline round trip passed on Linux x86-64 with
CPython 3.11.15, 3.12.16, 3.14.10 and 3.15.2. All three development wheels
install as `hug==3.0.0a2`. Keep them in separate directories and check
`hug --protocol` after replacing one. Use the digest to distinguish
the two builds of protocol 25.

| Wheel | SHA-256 |
| --- | --- |
| Protocol 24, built from the 06c5737c source distribution | `e5aca13c6183b07a215e8206907c794a4755448b5565300d4b5cb5048075257e` |
| Protocol 25, desktop21 local build | `1c29852b335a6a033dfead3110e5109c4682524b8b53103e6a91ab23e853e4a3` |
| Protocol 25, desktop22 with Studio preflight | `2020052087785082221cd7a5c7b78ca0b0ba2f798051b629ec60a4e5f93109ac` |

## Repeat the migration

From the checkout, use an interpreter with pip and packaging available.
The [upgrade check](../tools/check_upgrade.py) makes its own temporary
environment. Each wildcard must match exactly one local wheel.

```sh
python -IB tools/check_upgrade.py --protocol-upgrade \
    target/trial-06c5737c/dist/hug-*.whl target/desktop22-wheel/hug-*.whl
```

We repeated the trial with `desktop21-wheel` on the same four interpreters.
Each run used pip 26.1.2 with no index, dependencies or cache. It checked
the wheel records, installed protocol and package identities, and ran
`pip check`. The original application wrote a rate of 4.50 to SQLite.
A weight of 10 returned 45.0 before replacement, on 25 and after rollback.
Source inspection on 25 left the application's import marker absent.
The retained 24 CLI refused the 25 worker, and the retained 25 CLI
refused the restored 24 worker, both before project import. Uninstall
restored the environment's starting file inventory.

On each build, two disposable 3.12 installs simulated incomplete replacements.
For each, install 25 with `--no-compile`, then replace just one package file
with its 24 wheel member, either `hug/_worker.py` or `hug/_native.abi3.so`.
Run a function whose module creates an import marker. All four attempts
returned 1, correctly identified the mismatched component and left the
marker absent. Discard those environments after the test.

## What happens to an older Studio?

On CPython 3.12 with Qt Essentials and shiboken6 6.12.1, upgrading Hug
alone left protocol 24 Studio installed. The [owner kit](studio-pair.md)
Studio wheel passed `pip check` alongside 25. Both that wheel and a second
Studio 24 build behaved identically when opening a local `quote(weight: float)`
function with an import marker.

| Command | Initial desktop21 result with stale Studio |
| --- | --- |
| `hug design --web --no-open quote` | Exit 1. The message identified a protocol mismatch and advised reinstalling matching builds. |
| `hug design --native quote` | Empty window. The status bar reported “Lost contact with hug studio” and suggested reopening the project. Closing it returned 0. |

Neither launch imported the application or changed project files. The
offscreen Qt probe read the visible window title, controls and status bar.

**Fixed in desktop22.** Both Studio packages declare `PROTOCOL_HANDOFF`
but lack `PROTOCOL_TAG`. The updated launcher checked the tag before
starting either interface. All four combinations of those two Studio wheels
and the two commands above exited 2 with the same guidance, followed by
the selected interpreter path and a reminder to check `HUG_PYTHON`.

> Expected hug studio for 3.0.0-alpha.2+protocol.25. Reinstall matching hug and hug-studio wheels.

No window or launch URL appeared, and the project contained only its
original module. Restore a complete known pair and verify a usable preview
in both modes. An exit code alone missed the earlier failure.

The Studio wheels had SHA-256 digests
`fb39a49dedbb9ed1b3a1d26557f1e91635b7ccd030697943e5244075b04ba090`
and `21e44f1d43d99dd4692186fa1e5ffb721396dc6d3f13624026cd2d780d90772e`.
With core 24 restored, the second opened the quote controls. A fresh
[paired check](../tools/verify_pair.py) with that pair and the two local
Qt wheels also verified the inert web and native shipping previews.

This trial covers one host and a small application-owned SQLite database.
CPython 3.13, other platforms, live process handoff, application schema
migrations and a matched protocol 25 Studio build remain outside this trial.
