# Installed Flutter application and studio trial

26 December 2026, Linux x86-64, CPython 3.12.16. An isolated venv installed
only pip and these three wheels offline. `pip check` passed. PySide6 was
absent. The three protocol tags matched `3.0.0-alpha.2+protocol.28`.
Qt code still exists in the core source. This trial measured execution
without Qt in the venv. It changed no beta slots or personal projects.

| Wheel | Bytes | SHA-256 |
| --- | ---: | --- |
| hug 3.0.0a2 at cf183297 | 7,676,692 | `3429e9da8d814f34a1c39427b33fed1ff36cc814c48fff8743fa6ff7b6dfb7f3` |
| hug-flutter 0.1.0a1 | 18,140,028 | `ff693a505590c8b69b3da641ede10c5e65bb50931b05a53048834462471b0c81` |
| hug-studio 0.1.0a1 | 30,645,528 | `a2a446deaa8475d3851f6d5b627e86d2eebc29eb1f87bf44e72b727e424b2344` |

## Repeat the two-form round trip

Use a trusted copy of these three wheels in a fresh wheelhouse. From the
framework checkout with `trial` pointing to a new directory, run

```bash
python3.12 -m venv "$trial"
"$trial/bin/python" -I -m pip install --no-index --no-cache-dir wheelhouse/*.whl
"$trial/bin/python" -I -m pip check
export PATH="$trial/bin:/usr/bin:/bin"
export HUG_APP_RENDERER=flutter
mkdir "$trial/app"
cp examples/shipping/file.py "$trial/app/"
cd "$trial/app"
cat >> file.py <<'PY'


def sum(number1: int, number2: int) -> int:
    """Adds 2 numbers together"""
    return number1 + number2
PY
hug design --web --no-open calculate_shipping
```

Use a clean shell with no other activated venv or HUG_PYTHON override.
The environment variable selects Flutter in this particular build. The
studio wheel runs Flutter directly. No Flutter SDK or Dart was on the app
PATH. For these checks the network namespace had only loopback, and the
browser driver blocked requests outside each printed session origin.

1. Open the private URL. Change **Label for weight** to **Parcel weight**,
   review the diff, save and stop studio. The only change should be
   `[calculate_shipping.fields.weight]` and `label = "Parcel weight"` in
   `file.hug.toml`.
2. Run `hug web --no-open .`. Open the URL at 1280 pixels wide. Try
   invalid weight `x`, then 10. Expect 12.5. Narrow to 360 pixels and add
   12 and 8. Widen to 1280, check 12.5, then select International and
   submit again. Expect 45.0 with the sum still 20.
3. Stop the app and run `hug web --html --no-open calculate_shipping`.
   With JavaScript disabled, the same label must appear and 10 must
   submit through a real form and return 12.5.
4. In a fresh copy of the source repeat the edit in `hug design calculate_shipping`.
   Close studio. Run `hug ui .` and repeat the three successful calls.

Playwright 1.66.1 from a separate test environment passed steps 1–3 on
Chromium 161.0.8219.4, Firefox 162.0.1 and WebKit 27.2. Step 4 passed
twice via AT-SPI on a private KWin Wayland desktop with software rendering.
The test source also wrote a marker on import and one log line inside
each function. Studio left the import marker absent and the Python file
unchanged. Opening the app and submitting invalid weight produced zero
calls. The browser app wrote exactly three lines in order, and the
independent HTML app wrote one additional line. The native app wrote
exactly the same first three lines. A separate native `hug design .` run
also saved the label and reopened it successfully with `hug ui .`.
In Chromium, `hug design --web --no-open .` offered shipping and sum in
the function picker and showed a single disabled preview. Simultaneous
two-form presentation was verified in the app only.

## Observations

Five Chromium runs each used a fresh browser, context, app process and
source directory. Times start before spawning hug with the browser already
running. Field times include context creation, navigation and waiting
for the field in the browser accessibility tree. They do not measure
first paint, spoken output or human interaction time.

| Command | Median to URL | Median to accessible field |
| --- | ---: | ---: |
| Browser studio | 63.4 ms | 675.3 ms |
| Flutter browser app | 76.2 ms | 571.3 ms |
| HTML without JavaScript | 38.6 ms | 91.4 ms |

Median Chromium button dispatch to the first successful shipping result
in the accessibility tree was 88.8 ms. Native studio reached the editable
label in 1004 and 1161 ms. Native app reached Parcel weight in 257 ms
both times. The AT-SPI driver polled every 50 ms. All are local smoke
samples under concurrent development load.

A separate 200-function file opened a searchable sidebar. In Chromium,
typing 17 into the first tool, filtering by the last tool's docstring,
narrowing to 360 pixels and evaluating 199 + 8 returned 207. Searching
by function name returned to the first draft. Its displayed 17 submitted
unchanged with exactly two logged calls in total. The unfocused DOM input
reported an empty value until focused, when it reported 17. Verify with
screen readers before claiming accessible draft announcements. For Flutter
results the test waited for an accessible group name. One earlier plain
text lookup timed out despite 45.0 in that group.

This build refused automatic opening of a directory with two Python files,
a project with a pending studio save marker and a desktop launch without a
display before project import. It also refused a directory containing an
unrelated subdirectory during initial desktop test setup. A dedicated
project directory succeeded. The trial covered a single module.
Recursive discovery, native resizing, packaging on other hosts and
mobile need separate checks.
