# hug 3 private beta 1

The 28 December local promotion uses core 42ee34ba and Flutter Studio
653a1b15. Open a fresh beta terminal and try `hug ui stdlib` or
`hug tui stdlib`. The [MCP SDK](docs/mcp.md) is installed alongside
the pinned AWS SDK. Rollback restores eee5a44b and 84c2656f without MCP.

The [Flutter-first checkpoint](FLUTTER_FIRST.md) uses core be2eac09 and
studio 81f678de. New beta terminals use Flutter for apps and studio.
The installed environment is Qt-free. Source retirement remains open.

For [independent execution](MORNING.md), open a fresh beta terminal and
type `hug-execution`. The separate worker and Lambda ZIP builder work
offline. See [private deployment](DEPLOYMENT.md) before using AWS.
For the original [foundation](FOUNDATION.md) exercises try
`cd "$HUG_BETA_HOME/projects/foundation/practice"` and `hug ui .`.
See the [offline lessons](docs/offline-trial.md).

For the [overnight workshop](examples/workshop/MORNING.md), type `hug-morning` in a fresh
shell. The [examples](examples/workshop/README.md) include a blank folder.
The workshop uses experimental core features. Qt and web studio preview literal Range
and Length fields. Edit the rules in Python.

The [Flutter preview](#flutter-preview) is an optional part of the private launcher.
The Linux owner preview opens in your own copy of shipping. Run
`~/Projects/hug-beta/start` in a terminal, read file.py, then try each command separately.

```bash
hug run calculate_shipping 10
hug ui calculate_shipping
hug web calculate_shipping
hug design calculate_shipping
hug design --web calculate_shipping
```

Try 10 with International off and on for 12.5 and 45. Close each window
or press Ctrl+C to stop a server. In either editor review the diff before
saving. Opening source uses VS Code if available and no override is configured.

Use Tab to complete `hug run calc`. Type `hug-guide` to repeat the guide.
Your files live in `~/Projects/hug-beta/projects`. Try `cd ../blank` then
`hug design .` to start fresh. Siblings include express, board, library
and quotes. In quotes try `hug test quote_shipping --example International`.
Only execute trusted projects. Use fictional data.

## Try a function without annotations

In a fresh beta terminal, use an empty folder and save this as `file.py`.

```python
def greeting(name):
    return f"Hello {name}"
```

Try `hug ui greeting` or `hug web greeting`. Enter `007` and expect
`Hello 007`. Open `hug design greeting` or `hug design --web greeting`
to change the label without touching Python. The paired Flutter preview
also accepts `hug ui --flutter greeting`, `hug web --flutter greeting`,
`hug design --flutter greeting` and `hug design --web --flutter greeting`.

Selecting this function by name passes literal text, including spaces
and an empty string. The Python type stays unknown. Use `name: str`
to include the form in automatic directory layout. This shortcut applies
to simple public inputs without a default in ordinary local functions.
It leaves registered interfaces, CLI invocation and library inference alone.
Flutter still requires a plain local module, visible controls and supported
literal defaults. A label change cannot grant access.

## Check or change versions

Run `~/Projects/hug-beta/start status`. **Active** is the pair a new
terminal will use. **Available** appears when a different pair is staged
locally. **Previous** appears when rollback is possible. Check the short
commit IDs because different builds can share a version and protocol.
Inside an existing beta terminal, run `echo "$HUG_BETA_VERSION"` to see
which pair that session uses.

The artwork update pairs **hug 9ab7782c + studio c04b15d5**.
The untyped greeting update pairs hug de808743 + studio 41bf69fa.
The [earlier grouped build](research/beta-adaptive.md) paired hug 2ee3b782
with studio ec223895. Check the IDs before updating.
`~/Projects/hug-beta/start update` installs whatever is currently staged,
offline. To restore the previous pair, run
`~/Projects/hug-beta/start rollback`. After either change, type `exit`
in your beta terminal and run `~/Projects/hug-beta/start` again.
Existing terminals keep their packages.
The updater checks every staged wheel hash, installs into a separate directory,
verifies dependencies and protocol, runs both quotes and checks both editor
previews before switching. Projects stay separate. Deleted samples stay deleted.
Older environments remain on disk for open sessions.

## Try two tools in one window

With the grouped project update active, start in the beta terminal.
Create a temporary project so the exercise leaves your own files alone.

```bash
demo=$(mktemp -d) && cd "$demo"
```

Save this as `file.py` in that empty directory.

```python
def calculate_shipping(weight: float, international: bool = False):
    """Calculate the cost of shipping a package."""
    return weight * (4.50 if international else 1.25)


def sum(number1: int, number2: int) -> int:
    """Adds 2 numbers together"""
    return number1 + number2
```

Run `hug ui .` for a desktop window or `hug web .` for a browser.
Enter 10 for shipping, then add 12 and 8. Look for 12.5 and 20.
Turn on International and submit shipping again. Check that the price
is 45 and the sum is still 20. Resize the window with a draft in progress.

Close the app and try `hug design .` or `hug design --web .` from the
same directory. Put Sum first, review the `hug.layout.toml` diff, save
and reopen the app. Check that `file.py` stayed unchanged. Try undo
and reset before adding another function.

In a larger project, try **Search project** in the app browser to find
functions by name, path, signature or the first line of documentation.
Review a module before trusting its imports. In either studio host, try
grouping the tools in a module, hiding Sum and restoring it. Hiding
changes the generated layout only. It grants or revokes no access.
Use `hug docs --manual` for instructions shipped with your active build.
For projects with more than 256 Python files, studio starts with a
read-only tree. Search for a function, check the module path, then choose
to edit it. The full scan starts at that point.

Return to your own shipping project with `cd "$HUG_BETA_HOME/projects/shipping"`.

## Shared acceptance checklist

The [original checklist](research/release-evidence.md) used core 1b32536c
and studio 3622566d, protocol 28. Individual trials below identify earlier
preview builds where applicable. Automated checks are separate from Timothy's trial.

- [x] Fresh install, interactive completion, editable samples and blank project.
- [x] Update from studio 10f314f9, rollback and switch forward. Preserve edits
  and a running process during a failed update in a disposable copy.
- [x] Launch both app surfaces from both studio hosts. Verify shipping prices.
- [x] Verify [board edits and validation](research/beta-apps.md), including
  persistence, focus and pagination. The guarded library exercise separately
  verified denial and session expiry.
- [x] Exercise [four standard library calls](research/beta-libraries.md), static
  browsing, explicit trust and generated application reuse. Numeric sequences
  still need an adapter. Both pickers now explain scalar inputs.
- [x] Start blank, create typed functions and pages, review both files and
  reopen. Implement a placeholder and verify the new 20.5 quote.
- [x] Drag components, jump to source with Vim, see changes, wire a form to a table and change site styling.
  Review Python, save, reopen and verify exact undo and conflict recovery.
  Studio 3622566d fixed the narrow-window first-save Run failure.
- [x] Check [named quotes](research/beta-quotes.md) against a deliberate mismatch,
  including stale review refusal, explicit disclosure and recovery.
- [x] Confirm inert example loads and reviewed regression capture in both editors.
- [x] Verify two simultaneous forms, scoped layout changes, grouping and
  independent module launches on the [grouped pair](research/beta-adaptive.md).
- [x] In a disposable project, verify the same Flutter forms on Linux and
  web, then review a studio edit and reopen the source in Flutter and HTML.
- [x] Save a timestamped fictional entry, correct it, reopen, and add a
  choice. Verify draft preservation, linked refresh and denied input.
- [ ] Record the owner's follow-up after the initial two-function trial.
  No external recruitment.

See the [studio acceptance notes](https://github.com/hugapi/hug/blob/7ff84c12/designer/research/acceptance/private-beta.md).
On studio 3622566d, use the native editor if your choices include both
empty text and the literal string `(empty text)`. The browser editor in
7ff84c12 [distinguishes these choices](https://github.com/hugapi/hug/blob/7ff84c12/designer/tests/test_editor.py#L1061-L1084)
as `""` and `"(empty text)"`. The [production gates](ROADMAP.md) remain open.

## Maintainer handoff

Use trusted local receipts. A hash alone cannot authenticate the report.
For the [candidate check](packaging/candidate.md) supply both
`--core-commit` and `--studio-commit`. Use an older protocol of the same
release for `--previous`. Put each verified pair in its own wheelhouse
because builds may have identical filenames.
For a new directory only, pass --init once. For a packaged Flutter pair,
use the verified three-wheel directory and both optional SDK wheelhouses.
The launcher must support the selected pins before staging.

```bash
python3.12 -IB tools/beta/stage.py --aws-sdk AWS_WHEELS --mcp-sdk MCP_WHEELS --sample-archive SOURCE_ARCHIVE ~/Projects/hug-beta REPORT WHEELHOUSE
~/Projects/hug-beta/start update
~/Projects/hug-beta/start status
```

The older Qt pair with a separate Flutter preview uses

```bash
python3.12 -IB tools/beta/stage.py --aws-sdk SDK_WHEELS ~/Projects/hug-beta REPORT WHEELHOUSE QT_WHEELS
python3.12 -IB tools/beta/install_preview.py ~/Projects/hug-beta STUDIO_BUNDLE --next-sha256 PENDING_SHA --verified-sha256 TESTED_MANIFEST_SHA
~/Projects/hug-beta/start update
~/Projects/hug-beta/start status
```

Launcher and smoke scripts are installed once. Version pin or launcher changes
need a separate migration. See tools/beta/rehearse.py for disposable tests.
Use `~/Projects/hug-beta/start hug ...` or `~/Projects/hug-beta/start python ...`
from scratch directories for automation. Never test against owner edits.

For [HOPE 329](research/beta-adaptive.md), repeat the two-tool exercise
in both hosts. Verify conflict handling, nested search and switching with
colliding names, an import sentinel and a protected page before sign-off.

## Flutter preview

The artwork update uses `flutter-351a5bc98dc4d7b6`. Rolling back to
the greeting update restores `flutter-9496e208db188509`. The [original
preview](research/flutter-preview.md) remains paired with its own build.
No install command or SDK is required to try it.

In a **new** terminal run `~/Projects/hug-beta/start`. Check for the
Flutter preview in the welcome text. The private launcher enables these
commands for the paired Linux installation. Try them one at a time.

```bash
hug ui --flutter calculate_shipping
hug web --flutter calculate_shipping
hug design --flutter calculate_shipping
hug design --web --flutter calculate_shipping
```

Try `hug ui --flutter .` in a flat project with a single Python file.
For a public root page, pass the filename. Use `hug web --flutter --no-open file.py`
to print a private session URL. Treat the URL as a credential. Stop the
server with Ctrl+C. A desktop application uses a private child process
and needs no browser. A browser application still needs the local Python
process. Neither mode requires a cloud service.

Type `hug-offline` for the [blank project exercise](docs/offline-trial.md).
In a fresh folder try `hug design --flutter .` and **New function**.
Review and save the proposed Python. Implement its body in your editor
and refresh studio. For page composition after writing actions and a
reader, use `hug design .` and Ctrl+N in the established desktop editor.
Keep using the commands without `--flutter` for the full editor and
unsupported apps. Flutter supports simple scalar, choice and date/time
controls, public forms, Newest and Older paging and linked refresh.
Sign-in and file input remain unsupported. The separate Android emulator
build needs a trusted local host. See [build notes](flutter/BUILD.md). The existing HTML website
and offline manual stay available. Current terminals retain their pair.
