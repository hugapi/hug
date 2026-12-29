# Eight working directories

Copy each directory before experimenting. Use the development wheel.
For a graphical example, run `python design.py` to regenerate the public
document if needed. This is an explicit trusted authoring step. Run
`hug build . --platform web --output site`. Use a new directory each time.
Serve static apps on separate loopback origins with
`python -m http.server 8730 --bind 127.0.0.1 --directory site`. Avoid
sharing a service worker origin across applications. Ledger and Pulse
instead use `python app.py` with starlette and uvicorn installed.
Dispatch and Orbit have their own terminal instructions. Use synthetic data.

## Deliver Dispatch and Orbit on Linux

Both applications use their existing `app.py`. The Linux x86-64 builder
copies a trusted clean Python runtime with pip, installs only the wheels
you supply and creates a versioned installer. Review the interpreter,
licenses, wheels and initial data before sharing. This ships readable
source and seed files. Installing wheels uses the selected interpreter
and can run trusted wheel code. The builder never calls the application.

For a trial, use the installed Hug wheel as WHEEL and a clean
python-build-standalone install directory as RUNTIME. Both paths must be
absolute. Start in a fresh copy of this directory with OUT pointing to a
new private directory outside the interpreter. The optional preparation
helper in the repository accepts a fresh uv-managed 3.11 tree with pip.
It removes setuptools from the copy and rebinds generated sysconfig
prefixes to the relocated interpreter. It never changes the original.

```sh
mkdir -p "$OUT"
python -I "$ROOT/tools/prepare_terminal_runtime.py" "$UV_PYTHON_ROOT" "$OUT/runtime"
RUNTIME="$OUT/runtime"
for n in 1 2; do
  (cd dispatch && hug build . --platform linux --terminal org.hugtrial.dispatch \
    --runtime "$RUNTIME" --wheel "$WHEEL" --build-number "$n" \
    --include dispatch.toml --include orders.json --output "$OUT/dispatch-$n")
  (cd orbit && hug build . --platform linux --terminal org.hugtrial.orbit \
    --runtime "$RUNTIME" --wheel "$WHEEL" --build-number "$n" \
    --include missions.json --output "$OUT/orbit-$n")
done
```

The executable name is the last part of the application ID. For a local
trial of your own reviewed output, use `"$OUT/dispatch-1/install.sh" "$OUT/Dispatch"`
then run `"$OUT/Dispatch/current/dispatch" queue list`. For Orbit, use
`"$OUT/orbit-1/install.sh" "$OUT/Orbit"` and `"$OUT/Orbit/current/orbit"`.
For third-party delivery use the separate trusted updater and detached
signatures as described in the repository's Linux release guide.

Run one writer at a time. The launcher's working directory is
`$XDG_DATA_HOME/hug/terminal/APP_ID/1`, defaulting to
`~/.local/share/hug/terminal/APP_ID/1`. Edit the installed Dispatch
configuration there. A fresh data directory gets the explicitly included
JSON and TOML files together. A launch never merges a new snapshot into
an existing data directory. Back up this directory before changing versions.
The updater switches code, leaving these files in place. The examples
assume compatible data formats and do not migrate schemas.

Use the installed-wheel rehearsal on a merged-usr Fedora host with
Bubblewrap, OpenSSL and pexpect. The tool creates a disposable test
identity, checks the signed packages, hides host Python, starts a new
user profile and captures the CLI and PTY results. It does not touch
a real terminal workspace or register a desktop application.

```sh
for name in dispatch orbit; do
  python -I "$ROOT/tools/check_terminal_linux.py" "$name" \
    "$OUT/$name-1" "$OUT/$name-2" "$OUT/$name-proof"
done
```

## Bundle Ledger and Pulse with local Python on Linux

Use fresh copies of the examples, the same WHEEL, ROOT, RUNTIME and OUT
as above, and a cached Flutter Linux toolchain. The selected module must
be self-contained apart from its installed dependencies. Include any
additional trusted wheels with repeated `--wheel` flags. The loopback
servers in these examples run only when launched as scripts.

```sh
for n in 1 2; do
  (cd ledger && hug build . --platform linux --service app.py:routes \
    --trusted-action /api/record --runtime "$RUNTIME" --wheel "$WHEEL" \
    --build-number "$n" --output "$OUT/ledger-$n")
  (cd pulse && hug build . --platform linux --service app.py:routes \
    --trusted-feed /api/sample --runtime "$RUNTIME" --wheel "$WHEEL" \
    --build-number "$n" --output "$OUT/pulse-$n")
done
```

Check the service group, GET and POST lists, wheel digests and artifact
in build.json. For a trusted local install, run
`"$OUT/ledger-1/install.sh" "$OUT/Ledger"` and launch
`"$OUT/Ledger/current/ledger"`. Pulse follows the same pattern. Neither
requires a separate server. Use the signed updater for distribution.

A feed grant allows the app to invoke the selected GET automatically.
A form grant allows a user submission to invoke the selected POST.
Both run trusted Python as the current user. Review module startup,
lifespan hooks and their dependencies. The pipe limits what the generated
client can request. The service code itself can read files and use the
network. It receives no user credentials from the form. Keep authorization
and effects in Python. Never place secrets in the package.

The Flutter client uses one request at a time. Retry a busy entry manually.
For an unknown outcome, check durable records before deciding whether to
submit again. A failed module initialization requires an application
restart. The service runs in `$XDG_DATA_HOME/hug/services/APP_ID/1` or
`~/.local/share/hug/services/APP_ID/1`. Ledger keeps its journal separately
in client storage. Pulse keeps its sample window in memory.

The native rehearsal needs the Fedora setup above plus virtual KWin,
AT-SPI, Spectacle and the system Python bindings used by native_smoke.
Run with a private home-backed TMPDIR. The tool uses a disposable signing
key, interrupts only its own installed copies and captures the results.

```sh
for name in ledger pulse; do
  /usr/bin/python3 -I "$ROOT/tools/check_service_linux.py" "$name" \
    "$OUT/$name-1" "$OUT/$name-2" "$OUT/$name-proof"
done
```
