# Catch a changed shipping rate

An international parcel weighing 10 should cost 45. Change the rate from
4.50 to 5.00 in a disposable copy and the price becomes 50. Restore the
rate and check for 45 again. The domestic price should stay at 12.50.

## Start with the named examples

From the repository root, with the development wheel installed, copy only
the trusted quotes example (`examples/quotes/file.py`) and its fixture.

```sh
trial=$(mktemp -d)
cp examples/quotes/file.py examples/quotes/file.quote_shipping.hug.json "$trial/"
cd "$trial"
hug inspect quote_shipping --examples
hug test quote_shipping
hug test quote_shipping --interfaces
```

Inspection lists the expectations without importing the file. The second
command runs four examples, including the expected `ValueError`. The last
runs ten checks from the fixture (`examples/quotes/file.quote_shipping.hug.json`).
Three prices each go through Python, CLI and HTTP. One malformed weight goes
through HTTP. The skipped browser and native rows provide no rendering evidence.

Try `hug ui quote_shipping` or `hug web quote_shipping`. Choose **Load example**
and **International**, review the inputs, then press **Quote Shipping**.
Loading only fills the form. To compare a trusted result without disclosing
it, run `hug test quote_shipping --example International --json`. Add
`--show-result` only for values safe to print. Both commands execute the case.

Change only the rate in the copied Python file. Repeat both test commands.
International fails and case 2 fails on all three adapters. The other seven
adapter checks still pass. Restore 4.50 and rerun.

## Save a reviewed case

For a standalone scalar function, [save a case interactively](save-example.md).
The following example shows the equivalent manual edit.

Suppose the agreed rate is 4.50 and a second parcel weighs 2. Approve 9
independently of the displayed result. Save these public values in
`file.quote_shipping.examples.json` beside the copied function.

```json
{
  "version": 1,
  "cases": [
    {
      "id": "parcel",
      "name": "Small parcel",
      "inputs": {"weight": 2, "international": true},
      "expectation": {"kind": "returns", "value": 9}
    }
  ]
}
```

Append this object to the `cases` array in `file.quote_shipping.hug.json`.

```json
{"example": "Small parcel", "adapters": ["python", "cli", "http"]}
```

Run `hug test quote_shipping --example parcel` and
`hug test quote_shipping --interfaces`. Check for three passes on case 5.
This is a manual [companion file](fixtures.md) workflow. The test runner
never records a draft or converts an observation into an expectation.

## Replay all seven interfaces

The opt-in suite (`tests/shipping_journey/journey.py`) checks the
original scalar example contract separately from the seven-interface run.
The latter uses one structured quote (`tests/shipping_journey/shipping.py`)
throughout. Named return expectations are scalar, so the suite checks the
structured values directly. The synthetic weight 99 simulates an unexpected
courier failure. Use only fictional inputs.

On Linux, set `CORE` and `RENDERER` to absolute paths to the paired local
wheels. From the checkout root, run the following in a disposable shell.
The native driver requires the private desktop setup (`flutter/native_smoke.py`),
including KWin Wayland with virtual output, D-Bus, AT-SPI and system Python
with GI. The installed app runs in the virtual environment.

```sh
repo=$PWD
work=$(mktemp -d)
python3.12 -m venv "$work/env"
. "$work/env/bin/activate"
cd "$work"
python -m pip install "${CORE}[mcp-sdk]" "$RENDERER" pexpect playwright
python -m playwright install chromium
python -I "$repo/tests/shipping_journey/journey.py"
```

For an installed Chrome executable, export `CHROME` with its absolute path
and omit the browser installation. To repeat just the omitted-note check,
append `Shipping.test_tui_omitted` to the last command. Each test gets a
temporary project. The suite rewrites only its copies, restarts clients
between phases and checks 45, 50 and 45 in order.

| Interface | Evidence and differences |
| --- | --- |
| Direct Python | Ordinary calls return dictionaries. Text weight raises `TypeError`. Python accepts an undeclared service because `Literal` alone does no runtime checking. |
| CLI | Installed `hug run` returns JSON. Bad weight and unknown service exit 2. Both handler exceptions exit 1 with local tracebacks. |
| HTTP | A real loopback `hug serve` accepts JSON POSTs. Invalid fields return 400 with field codes. Both exceptions return empty 500 responses. |
| MCP | The Python SDK initializes `hug mcp` over stdio, checks the only advertised tool and calls it. Results appear under `structuredContent.result`. Invalid fields and handler failures are tool errors. |
| Terminal | A 100 × 30 pseudo-terminal drives Tab, Enter, the service menu and the null control. A separate check leaves the note untouched. No graphical display is passed to the child. |
| Native Flutter | A private KWin session drives `hug ui` through AT-SPI controls and reads the rendered result panel. |
| Flutter web | Playwright drives `hug web` in Chromium through the accessibility tree and keyboard. It checks for zero submissions on prefill and six explicit submissions. |

Each interface checks the domestic default, international switch, Express
with note `Box` for 17.50, malformed weight, negative weight and unexpected
failure. The forms offer only declared choices. All three show a generic
outcome warning for both handler exceptions. Native and web load **Negative**
before submitting and recover in the same form. The PTY uses a fresh process
for each case. These checks exercise controls and accessible output. They
do not measure pixel layout, screen-reader speech or physical hardware.

## Installed evidence · 28 December 2026

All nine checks passed in 33.477 seconds on Linux with CPython 3.12.16,
MCP SDK 1.30.0, virtual KWin and headless Chrome 159. The fresh installation
used core revision `31eda18d5850f21e3f93a46cf05b9a0d5b25168b` and wheel
SHA-256 prefixes `e670f1c0188d` (core) and `239cc705c3ce` (Flutter).
Each interface exposed the international price change and restoration.
The independent companion case above passed on Python, CLI and HTTP.

Earlier core revisions `d179108d` and `2fa64931` each passed eight checks.
Leaving the optional terminal note untouched incorrectly required text.
Explicit **Set null** worked. The new wheel includes the terminal fix
`6acedc46` and passed both paths without an overlay.
