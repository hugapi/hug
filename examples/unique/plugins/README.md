# Install a journal stamp

Build this directory with `python -m build --wheel -o WHEELS`. Install the
result alongside the matching Hug wheel. From a fresh copy of the parent
examples directory run `python "$ROOT/browser_tests/unique_plugin.py"`.
The check renders the CLI fallback and authorized badge, builds a browser
custom element through Python and the installed command, then exercises
an independent HTML client against the same validation route.

Declare an Extension with a unique name, targets, scalar schema, fallback,
application trust and version 1. Use exact str, int, float or bool types.
Call widget with public props to describe a custom element. Use a hyphenated
tag. The document cannot select a module by path or grant access.

- Web modules register the tag with customElements.define. The host assigns
  a cloned props object before attachment. Use DOM text and scoped CSS.
  Bind reviewed bytes via web.build with trusted_modules, or pass
  `--trusted-widget ledger-stamp=stamp.js` to a web build whose document
  declares the tag. Missing code displays fallback text.
- Flutter takes a standalone Dart source exporting
  `Widget render(Map<String, dynamic> props)`. Bind trusted_widgets to
  distribution.build or use the same flag with a Dart file. From a fresh
  empty directory run `python -I /path/to/plugins/native_trial.py` on Linux.
  The runner selects flutter or a specific native target. Additional SDK
  dependencies and desktop platform channels require host integration.
- CLI and TUI hosts call render with target, public props, a bindings map
  keyed by (name, target) and an explicit allowed set. See Orbit for a
  curses widget. The renderer returns a value to the host.
- ASGI and MCP hosts register their own route or tool. After authentication
  and application authorization, call render with the corresponding target
  and explicitly granted binding. A missing grant raises PermissionError.
  Use the ordinary Hug response or tool contract for the result. No
  automatic registration, user authorization or managed effect is implied.

Scripts and compiled native extensions have the application's privileges.
Review the actual package and its dependencies before granting either.
These are local examples with synthetic data.

### Installed host trials

Build the wheel before these checks. The optional capability example in
Ledger registers a read-only currency badge. With httpx, Starlette and
hug[mcp-sdk] installed, run `python -I "$ROOT/browser_tests/unique_capabilities.py"`
from the copied Ledger directory. It invokes the installed command, checks
the ASGI lifespan and tests the actual MCP stdio tools list and argument
handling. Only journal_badge is exported. No ledger records are exposed.

For an Android emulator use a fresh separate directory and a disposable
Android home. Run `python -I /path/to/plugins/native_trial.py --android-x64`.
The Android widget uses a trusted Kotlin source file. Declare both flutter
and android targets, bind Dart bytes in trusted_widgets and pass Kotlin
bytes under the same tag in trusted_android. Start the Kotlin source with
`package PLUGIN_PACKAGE` and define `fun register(engine: FlutterEngine,
channel: String)`. The runner sets the package and passes the channel
`hug.surface/TAG`. The journal plugin uses platform currency names and
falls back to the code. This runs with full host privileges. The build
does not install Gradle dependencies or request device permissions.

### Mobile method channels

Version 1.1.0 includes the Swift currency handler. For the iOS trial on an
Xcode host, install this wheel with Hug and run
`python -I /path/to/plugins/native_trial.py --ios` from an empty directory.
The build uses Flutter's unsigned iOS application target. The generated
AppDelegate registers the handler on the implicit engine's messenger.
The Swift file contains the body of a method handler. It receives
`call: FlutterMethodCall` and `result: FlutterResult` and must reply once.
Return FlutterMethodNotImplemented for unrecognized methods. Do not put
imports or top-level declarations in the handler body.

The Python build API takes `trusted_ios={stamp.name: ios_binding()}`.
The document must declare ios and the same tag must have an explicit Dart
widget binding. The same two grants are required for android. A fallback
works without the channel. Never use the client to authorize a transaction.

For CLI builds, use a copy of the generated surface.json in a fresh
directory. Copy the reviewed stamp.dart, stamp.kt and stamp.swift from
this package alongside it. Choose the command for the current host.

```sh
hug build . --platform ios --output apple --trusted-widget ledger-stamp=stamp.dart --trusted-channel ledger-stamp=stamp.swift
hug build . --platform android --android-arch android-x64 --unsigned --output android --trusted-widget ledger-stamp=stamp.dart --trusted-channel ledger-stamp=stamp.kt
```

Inspect the build.json widgets and platform binding lists. An unsigned
application still needs the platform signing and provisioning process.
