# Installed wheel across three browser engines

Run the complete browser suite against **one installed wheel**. The
development server, worker and test driver should all use that installation.
The Rust examples generate the protected repeated tables and the edited
board. Leaving them out skips five checks. Axe checks require a local script and
are optional in the normal suite.

## Reproduce

Use a checkout matching the wheel, an activated virtual environment,
[Playwright 1.66.1 and all three engines](../browser_tests/README.md).
Install Jinja2, Pillow and packaging into that same environment for the
blog and PNG checks. Set `HUG_AXE_JS` to the absolute path of a trusted
local axe-core 4.10.3 `axe.min.js`. From the checkout root on Linux, run
the following after installing the wheel.

```sh
set -e
python -IB -c 'import hug, jinja2, PIL, packaging, playwright'
export HUG_PYTHON="$(python -IB -c 'import sys; print(sys.executable)')"
cargo build --locked -p hug-author --example repeated_tables --example options_fixture
export HUG_OPTIONS_FIXTURE="${CARGO_TARGET_DIR:-$PWD/target}/debug/examples/options_fixture"
test -x "$HUG_OPTIONS_FIXTURE"
export HUG_REPEATED_TABLES_FIXTURE="${CARGO_TARGET_DIR:-$PWD/target}/debug/examples/repeated_tables"
test -x "$HUG_REPEATED_TABLES_FIXTURE"
test -s "${HUG_AXE_JS:?Set HUG_AXE_JS to axe.min.js}"
for engine in chromium firefox webkit
do
    HUG_BROWSER="$engine" python -IB -m unittest discover -s browser_tests -v
done
```

## Local run

The Linux x86-64 run used CPython 3.12 and Hug 3.0.0a2. The wheel's SHA-256
was `9566f1afbee556f26239c29946dbfc54b3c75e19529fc098dc2b24d768da305a`.
Playwright 1.66.1 drove the following headless engines. The full run
discovered 48 tests per engine. The delayed denial check and two board
checks ran separately on each engine with the same wheel, bringing the
total to 51 tests per engine.

| Engine | Full run passed | Skipped | Expected failures | Additional checks passed |
| --- | ---: | ---: | ---: | ---: |
| Chromium 161.0.8219.4 | 47 | 1 | 0 | 3 |
| Firefox 162.0.1 | 47 | 1 | 0 | 3 |
| WebKit 27.2 | 47 | 0 | 1 | 3 |

The extra [tracker check](../browser_tests/test_tracker.py) holds a real
table request while the user returns to the title input, types a draft and
moves the caret into the middle. On releasing the request without credentials,
the page announces the unavailable table. Typing continues at the original
caret position. This distinguishes preserved editing from merely restoring
focus to the input.

The [generated board checks](../browser_tests/test_board_options.py) use
the saved Python returned by the Rust authoring fixture. With JavaScript
enabled and disabled, correcting the email preserved the draft. Each save
cleared both inputs and focused Email. At 320 CSS pixels, the first column
was Text, followed by Created. Tab reached Older after the second save.
Older and Newest switched between the two rows with one row per page.

The full run includes the [tracker and revocation checks](tracker-access.md),
generated repeated tables, offline documentation, inert previews, exact
PNG and CSV text, both board sessions, and recovery with scripts enabled
and disabled. The only skip on Chromium and Firefox was the WebKit probe.

The independent [WebKit fragment probe](webkit-fragments.md) submits no
request and uses no Hug markup. With scripts disabled, WebKit focuses
the input after following a native fragment but fails to insert typed
characters immediately. The probe only runs on WebKit. The application
tests separately check native correction by restoring the editing
selection, and enhanced correction by typing immediately after the link.
A separate run of the minimal HTML verified that all three engines
focused the input. After typing `12`, the field held `12` on Chromium and
Firefox and remained empty on WebKit. The native limitation is unresolved.

These headless checks cover the bundled browser builds. They don't
exercise desktop Safari, real mobile devices, screen-reader speech or
human task completion.
