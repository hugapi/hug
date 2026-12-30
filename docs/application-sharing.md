# Give someone a shipping calculator

For offline use, send a [folder with Python included](#a-movable-folder-with-python-included)
or a [wheel archive](#offline-linux-recipient) for an existing Python installation.
For a smaller, editable source bundle, use a trusted Linux installation
of the same Hug development wheel on both
computers. This path was designed for a Python 3.12 virtual environment
with `python` and `hug` together in its bin directory. The recipient needs a
browser and that environment, even after the first launch. The bundle
contains source. It does not include Python, Hug, Flutter or installed packages.

## Offline Android app

Save a self-contained file as `app.py`.

```python
def shipping(weight: float):
    return weight * 1.25
```

After the one-time Android setup below, run this in the project.

```sh
hug build app.py --platform android
```

Install the printed `app-android/app.apk` on a disposable development
emulator matching your Python ABI. Open **App**, enter **10** in **Weight**
and press **Shipping**. Expect **12.5**. The number field accepts fractional
weights. The function supplies no range or step, so Hug does not invent a
slider or a second implementation of the calculation.

Use `hug build . --platform android` for a directory with one discovered
Python module. Name the file when there are several. A file with multiple
eligible tools gets multiple forms. Use `hug build app.py:shipping --platform
android --output trial` to expose just one. Choose a fresh output directory
on each build. Select a directory containing `surface.json` to keep the
[custom Flutter client](unique-apps.md) and its explicit grants.
Select the Python file directly to build its inferred forms instead.

### One-time setup on Linux

Use the unpacked source archive or a clean trusted checkout of the same revision as the core wheel. Set
`HUG_MOBILE_SDK` to its absolute path. The builder runs framework code from
this directory. Never set it to an untrusted app. You need Flutter, JDK 21,
the Android SDK with platform 36 and build-tools 36.0.0, NDK 28.2 and Rust.
The trial used Flutter 3.50.1, Dart 3.14 and Rust 1.100 with Roboto cached.
See `research/mobile-offline.md` in the checkout for emulator instructions.
Use a disposable Android user home for debug signing. Unpack the official
Android CPython 3.15 distribution for your ABI. With `ANDROID_HOME`, `JAVA_HOME`
and `prefix` set, run from the framework root in a fresh environment.

```sh
export HUG_MOBILE_SDK="$PWD"
export HUG_ANDROID_PYTHON="$prefix"
export PATH="$JAVA_HOME/bin:$ANDROID_HOME/ndk/28.2.13676358/toolchains/llvm/prebuilt/linux-x86_64/bin:$PATH"
rustup target add x86_64-linux-android
cargo fetch --locked
flutter precache --android
(cd flutter && flutter pub get --enforce-lockfile)
python -m pip install .
```

The builder reads the architecture from `lib/libpython3.15.so`. For an
experimental arm64 build, use an arm64 Python prefix and the
`aarch64-linux-android` Rust target. An explicit `--android-arch android-x64`
or `--android-arch android-arm64` must agree. Only x86-64 has device evidence.
Gradle may download dependencies on the build host. Running the APK needs
no network, desktop wheel, development server, ADB mapping or Dart edits.

### What ships and what runs

The builder inspects a snapshot with the installed UI reader. It never
imports the app. It packages **the entire file**, even when only one
function is selected. Review it for secrets, private data and import-time
effects. The APK imports it on launch inside embedded CPython. The runtime
rechecks the selected definitions against the original source and uses the
same binding, validation and result projection as the Flutter desktop app.
Selection grants no actor or permission. Never rely on hiding a field to
authorize a write. A failed handler is not replayed.

Start with ordinary typed functions, literal defaults and supported standard
library imports. Sibling imports, third-party packages, stubs, saved layouts,
pages and registered UI tools are outside this path. Host standard library
membership cannot guarantee Android availability. Dynamic imports, file
access and platform-specific operations can still fail at runtime. No host
virtual environment, companion file, site-packages or project directory is
copied. The APK contains readable source and uses a development signature.
Its application ID changes with the source or selected names. Rebuilding
changed code creates a separate app with separate data. Drafts and results
are session state. No automatic save, upgrade or store signing is implied.

For iOS, stage the same Python resource with `flutter/mobile/ios/stage.py`.
The embedded C bridge runs in a Linux test harness. Offline iOS packaging,
signing and device testing require additional Apple runner work on macOS.

## Pack the two-page app

From the shipping example (`examples/shipping/app.py`), run these commands
in the directory containing both Python files. Choose an unused output path.

```sh
hug build app.py --include file.py --include README.md \
  --capability 'Calculate sample prices locally and serve a loopback page' \
  --output shipping.hug
hug install shipping.hug --inspect
```

Read the files before sending just `shipping.hug`. A single function is even
smaller to package. Try `hug build calculate_shipping` in the same folder.
This includes the whole defining file and the matching executable examples.
To disambiguate functions, use `hug build file.py:calculate_shipping`.

## On the receiving computer

Use a fresh folder under your own account. Activate the trusted environment.
The first command below prints the complete JSON document, including source
and any dependency list. Open the bundle in a text editor if preferred.
Check who sent it through a trusted channel. Anyone can edit this document.
A capability description is a claim by the author. Hug cannot enforce it.

```sh
hug install shipping.hug --inspect
hug install shipping.hug --to Shipping
```

Inspection writes nothing. Installation unpacks files and generates a local
launcher. Neither imports the app, downloads dependencies or starts a server.
You can now read the individual files in Shipping. If the sender, source or
dependencies are unfamiliar, ask someone you trust to review them before
proceeding. Launching gives the Python program your normal account access.

When ready, run `./Shipping/launch`. A local page opens in your browser.
Use **Quote** and enter the total package weight in kilograms. Try letters
first, then correct the weight to 10. The domestic result is 12.5. Select
international delivery for 45. Use **Packing guide** to check how to weigh
the box. Prices are illustrative. Stop with Ctrl+C in the terminal. Run the
same launcher again tomorrow. It works from another directory too.

If a browser does not appear, stop the server and run
`./Shipping/launch web --no-open` to get the local address. Keep it private.
The launcher uses `hug web --html` from the installing environment. A function
bundle also supports `./calculate_shipping/launch run 10` after
`hug install calculate_shipping.hug`. Use `launch ui` with a matching
Flutter installation. If the environment moves, install into another new
directory. Existing files and directories are never replaced. Keep earlier
versions and any application data until you have reviewed an upgrade.

## What crosses the source bundle boundary

* The versioned JSON format `hug-source-1` holds the target, declared
  capabilities and a map of file names to text. It accepts at most 64 files
  and 2 MiB including JSON escaping. Use UTF-8 and simple ASCII Python names.
* A bare name searches top-level functions in regular Python files in the
  working directory. A file target picks the file directly. An adjacent
  `file.hug.toml` travels with `file.py`. Selecting a function also picks up
  `file.function.hug.json` and `file.function.examples.json` when present.
  This includes [public examples saved from the terminal](save-example.md).
  Check the bundle for private data before sharing.
* For the entry file and each included Python module, Hug also includes
  its adjacent stub (for example, `ship.pyi` beside `ship.py`). These files
  can constrain inputs. If `HUG_STUB_PATH` or a separate stub package
  selects a different file, the build stops. Review the selected declarations
  and their redistribution terms. Place the approved stub beside the module
  and rebuild in an environment without that override or stub package.
  Use a clean receiving environment too, since its overrides take precedence.
* Repeat `--include` for sibling modules, Hug settings or examples,
  `README.md` and `requirements.txt`. Keep dependencies explicit and review
  them separately. Hug does not infer imports, resolve versions or install
  packages. Never include private package URLs or credentials.
* The format has no directories, native binaries, database files, links,
  installation hooks or sender-defined launcher. Use standard Python
  packaging for larger projects. A changed bundle needs a fresh review.

## A movable folder with Python included

Use this Linux x86-64 option when the recipient has no Python installation.
The sender needs an installed Hug, a trusted relocatable CPython tree
with bundled pip and no added packages, and local wheels for **that tree**.
A virtual environment can depend on its original interpreter. Use a clean
standalone Python distribution instead.

During assembly Hug starts the copied interpreter in isolation before
installing any wheels. It checks the interpreter location, Python search
paths and mapped shared Python libraries against the copied tree. This
requires Linux access to `/proc/self/maps`. If a shared Python library
that was present during assembly goes missing, `launch` asks the recipient
to restore the complete folder. Test the moved copy on the destination
system too. The checks do not establish that the host supplies compatible
system libraries or detect every damaged file.

From the Hug checkout, set `RUNTIME` to that tree and `WHEELS` to a folder
with one matching wheel for each project below. This example uses CPython
3.14 and Pillow 13. The workshop creates its sunset in memory. The market
needs a separate CSV file.

```sh
hug build examples/image_workshop/workshop.py:compare --standalone \
  --runtime "$RUNTIME" --wheel "$WHEELS"/hug-*.whl \
  --wheel "$WHEELS"/hug_flutter-*.whl --wheel "$WHEELS"/pillow-13.*-cp314-*.whl \
  --capability 'Create landscape.png on request' --output Workshop
hug build examples/data_explorer/explorer.py:report --standalone \
  --runtime "$RUNTIME" --wheel "$WHEELS"/hug-*.whl \
  --wheel "$WHEELS"/hug_flutter-*.whl --include sales.csv \
  --capability 'Create selection.csv on request' --output Market
```

Run the checks on disposable copies. pip checks the wheel requirements.
It cannot see every application import. For example, omitting Pillow here
still builds a folder, but running the workshop fails with `HUG-IMPORT-001`.
Rebuild with the matching Pillow wheel. A CPython 3.12 Pillow wheel failed
during the 3.14 build and the incomplete output was removed.

Review the entire folder, including the launcher and runtime. `source.hug`
records the original application and `wheels.json` identifies the input
wheels. Neither authenticates the delivered files. Keep the Python, pip,
Hug, renderer, font, Pillow and third-party notices. Check redistribution
terms for every bundled library. Transfer the **whole fresh folder** with
permissions and symbolic links intact, for example in a tar archive.
Verify the archive against a trusted digest before unpacking. Never launch
an untrusted copy.

From the parent directory, the recipient can now run these commands.

```sh
./Workshop/launch ui
./Market/launch ui
```

Choose **Compare versions** to see both images. In Market use **Load
example → Market**, then **Build report** for three rows and $388. Save
only when ready. Both apps create their exports in `app/` and refuse to
overwrite them. Close the app before moving its folder, then use the same
launcher in the new location. Edit the Python in `app/` to change a copy.
The original `source.hug` stays unchanged.

The offline rehearsal used Fedora 45 x86-64, glibc 2.44, GTK 3, a private
Wayland display, system libraries, fonts, a shell and `dirname`. Use a
writable directory that allows execution. The recipient had no host Python
executable, Flutter SDK, checkout or external network. This verifies one
system configuration. Other wheels can depend on additional system libraries
or fixed paths. The [wheel archive](#offline-linux-recipient) below is a
different option for recipients with an installed Python.
If a transfer stops, follow the [recovery steps](#recover-after-an-interruption).

### Send a function saved from an object session

A [saved function](objects.md#turn-several-calls-into-a-function) is ordinary
Python. Start a new Python process and call it before you pack it. Check
the recorded imports and inputs for private data and any effects that a
second call would repeat. Include the libraries used by the function, even
when no wheel declares them as requirements.

For example, a shop formats a price with Babel and replaces the nonbreaking
space for printing. Its owner saved those two calls as `shop.py:price_tag`,
then added optional shelf labels from `labels.csv`. The amount type lives
in `shop.pyi`. The title and button live in `shop.hug.toml`. Selecting the
function includes both files and its matching examples automatically.
Add `--include labels.csv` to the [movable folder build](#a-movable-folder-with-python-included).

On a trusted copy, `./launch run --amount 42 --locale en_US --labelled`
prints `Price €42.00`. Use `./launch test --example shelf` to check that
result beside the delivered CSV. Changing `Price` to `Sale` in
`app/labels.csv` changes the output and fails that assertion. Restore the
file to check the original again. Keep your edits when replacing a folder.

For [interface checks](#review-and-replay-structured-examples), use the
plain price. Those checks run in disposable directories without the CSV.
With the MCP wheel missing, ordinary formatting still works. The suite
reports `missing_dependency` for MCP and leaves six other checks unexecuted.
Rebuild from a complete set of wheels matching the bundled Python.

To repeat this acceptance test from the Hug checkout on Fedora x86-64,
install Hug and Babel in the sender environment and have Bubblewrap
available. Use a dedicated directory of trusted wheels for Hug, Hug Flutter,
Babel, MCP and their dependencies. The rehearsal used Python 3.12,
Babel 2.19.0 and MCP 1.30.0. It creates the session and both deliveries
in temporary storage, moves the app twice and deletes the copies on exit.

```sh
python -IB tools/check_portable_function.py "$RUNTIME" "$WHEELS"/*.whl
```

## Offline Linux recipient

This option carries Hug and the wheels you choose. The receiving computer
needs a compatible Linux system, a trusted CPython 3.11+ available as
`python3` with `venv` and `ensurepip`, GNU `/usr/bin/env -S`, a POSIX shell,
`dirname` and a writable directory where programs can run. Keep that Python
installation and the installed folder in place. Use a browser for the default
HTML view. No existing Hug, separate pip installation, compiler, Flutter
client, activation step or network connection is needed for this example.
The application itself can have additional system or network requirements.

### Prepare the transfer

Start in the shipping example directory with one trusted, compatible Hug
development wheel in the directory named by `WHEELS`. Check its provenance
and redistribution terms first.

```sh
hug build calculate_shipping --standalone --wheel "$WHEELS"/hug-*.whl
hug install calculate_shipping.hug --inspect
sha256sum calculate_shipping.hug calculate_shipping.hug-installer
```

Send the two files and communicate their expected hashes through a trusted
independent channel. Preserve the executable permission on the installer.
The small installer is a separate Python zipapp containing only Hug's
installer modules and entry point. It can be verified and reused across
applications built with the same code. **Running an unknown installer even
with `--inspect` gives it your account access.** Use an independently trusted
copy or an existing trusted Hug with this feature. Never execute the
`.hug` archive itself.

### Receive and run

Check both hashes before using the installer. Stop if either differs.
Inspect the source, target, claimed capabilities, settings, examples, stubs
and wheel names and hashes. Compare the wheels with trusted copies or ask
a trusted reviewer. A digest identifies bytes and cannot establish authorship.

```sh
sha256sum calculate_shipping.hug calculate_shipping.hug-installer
./calculate_shipping.hug-installer install calculate_shipping.hug --inspect
```

Only after accepting the complete wheel set, install into a new folder.
Launching is a separate decision.

```sh
./calculate_shipping.hug-installer install calculate_shipping.hug --accept-wheels --to Shipping
./Shipping/launch run 10
./Shipping/launch
```

Expect `12.5` from the first launch. Stop the browser server with Ctrl+C.
If you already have trusted Hug, replace `./calculate_shipping.hug-installer`
with `hug` in both install commands. Without `--accept-wheels`, installation
stops before creating the directory. Request a source bundle if you want
to manage the environment yourself.

### Recover after an interruption

1. Leave the incomplete folder alone. Keep the working version in place
   and close the app. Back up your edits, exports and any separate app data
   before trying the new version.
2. Choose an unused name beside the working folder. For a **folder with
   Python included**, unpack the whole verified delivery again under that
   name, preserving permissions and links. For an **offline wheel archive**,
   repeat the checks above and give the installer a fresh destination.
   For example, with `Shipping` still working, run these commands one at a
   time, stopping on any error.

   ```sh
   ./calculate_shipping.hug-installer install calculate_shipping.hug --accept-wheels --to Shipping-next
   ./Shipping-next/launch run 10
   ```

3. Check a known result with the new launcher (`12.5` here). For an app
   with records, test with a disposable copy first. Confirm data compatibility
   before using either version with your records.
4. Only after those checks pass, start using the new launcher
   (`./Shipping-next/launch`). To go back, close the new app and run the
   old launcher (`./Shipping/launch`). Recovery is manual. Hug provides no
   automatic rollback, and switching launchers cannot undo data changes.

### Decide which dependencies to carry

Repeat `--wheel PATH` for each additional dependency, including transitive
dependencies and approved external stub wheels. For example, an app that
imports `idna` can add `--wheel "$WHEELS"/idna-3.22-py3-none-any.whl`.
Use `--include requirements.txt` to carry a human-readable declaration.
Hug never passes those instructions to pip. Adjacent stubs and the override
checks described above still apply. A stub wheel can change validation.
Test the exact combination on a clean recipient before sharing.

### Replay a named example on the recipient

For example, suppose `parcel.py` defines `encode(label)` and calls
`idna.encode(label).decode()`. Carry this adjacent `parcel.pyi` with it.

```python
from typing import Literal

def encode(label: Literal["café", "example"]) -> str: ...
```

Save the independent expectation in `parcel.encode.examples.json` before
building the function bundle.

```json
{"version":1,"cases":[{"id":"Cafe","name":"Cafe","inputs":{"label":"café"},"expectation":{"kind":"returns","value":"xn--caf-dma"}}]}
```

After review and installation, run `./encode/launch test --example Cafe`.
Expect `PASS`. This runs trusted code. The launcher uses its installed
environment and the bundled function. An input-only example cannot pass.
A label outside the declared choices stops replay before application import.
If a higher-priority stub changes the choices, the worker refuses the call
after import.

Named replay can fill bare required inputs on a plain public function from
one matching adjacent UTF-8 stub up to 64 KiB. Use string `Literal` choices
for each bare input and explicit scalar annotations for other parameters.
For overloads or more complex types, expose a small typed function instead.
This applies to companion replay only. Source-only inspection and example
editing still use the Python declarations.

### Review and replay structured examples

A saved function such as `app.py:resize_sample` can carry structured
expectations in `app.resize_sample.hug.json`. Build the named function
to include its matching file. With a newly generated launcher, first
review the plan for the selected target. Planning reads source and
declarations without importing the application.

```sh
./launch test --interfaces --plan
```

After trusting the code and reviewing its effects, use a disposable copy
and run `./launch test --interfaces`. This can call the function several
times. Each requested adapter needs its dependencies. For example, a
Pillow function can work in the desktop app while a requested MCP check
stops the suite because the MCP dependencies are missing. Session checks
do not prove a window rendered. Keep using `--example NAME` for named
expectations in `.examples.json`.

### Offline archive limits

The standalone file is a stored ZIP up to 128 MiB containing the ordinary
`hug-source-1.json` document and up to 64 wheels, one per project.
Inspection reads the document and hashes the wheel bytes without importing
or installing them. Accepting wheels creates a private `.runtime` and uses
pip with `--no-index --no-deps` on just those local files. Trust wheels as
executable software. There is no sandbox, dependency resolution or guarantee
that every import will work. Incompatible wheels can fail at install time
and missing dependencies can fail at launch. Check the recipient's Python,
CPU, system libraries and wheel tags. The Linux rehearsal used x86-64
CPython 3.12 and 3.15 on the same host. Other platforms remain unverified.

## Choose a recipient interface

With a new launcher, `./launch` opens the HTML app. Use `./launch tui`
for the terminal, `./launch ui` for native Flutter or `./launch flutter-web`
for Flutter in a browser. Both web modes accept `--no-open`. The selected
application must support the interface. Terminal mode requires Python
curses and an interactive terminal. Both Flutter modes require the matching
renderer wheel in the recipient environment. To carry that wheel offline,
add `--wheel "$WHEELS"/hug_flutter-*.whl` when building the standalone
archive. Review its provenance and system requirements too. Existing
installed launchers stay unchanged.
