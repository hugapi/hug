# Optional Studio trial on Linux

For the current object workspace, follow the [paired Studio build](studio-compatibility.md)
to include the shared reader and adjacent stub corrections. The instructions
below reproduce the original standalone editor for comparison.

Keep Studio separate for this trial. Build the editor and its Flutter clients
from `653a1b156e4b0364bf9e88d1de3aa5e716be1179`. Install the resulting
wheel alongside the selected core and app renderer in a disposable CPython
3.12 environment. Leave existing beta installations and projects alone.

## Why the editor has a separate build

Replacing only `designer/` at core `d179108dacda95f07e3070e0b64e6e71b2407327`
with the pinned tree fails `cargo check --locked --manifest-path designer/Cargo.toml`.
Four call sites need three shared functions. The adaptive settings editor
uses `membership_without` and `plan_selection` from hug-source. Section
detachment uses hug-author's `review_section_media`. Port and test these
operations with the core maintainers before attempting a source integration.
Keep the media review in place. Skipping it would change what the author
can review before a save.

The separate editor embeds the pinned Rust readers. Matching package versions
and a successful launch cannot prove that both readers interpret every
project identically. Check saved settings with the installed core and exercise
the application after closing Studio.

## Reproduce the build

From a clean checkout of the Studio pin, use a Rust toolchain, the cached
Flutter SDK and the wheel build dependencies in the Studio contributor guide.
Set `trial` to an absolute scratch directory outside the checkout. Put only
the selected core and app renderer wheels in `core/` and `renderer/` there.
Use fresh output directories.

```sh
python3.12 -IB designer/flutter/build.py --controls flutter/lib/controls.dart --out "$trial/bundle"
python3.12 -B designer/tools/flutter_wheel.py HEAD "$trial/bundle" "$trial/studio"
python3.12 -m venv "$trial/pair"
"$trial/pair/bin/python" -m pip install --no-index "$trial/core/"*.whl "$trial/renderer/"*.whl "$trial/studio/"*.whl
"$trial/pair/bin/python" -m pip check
for test in designer/flutter/test_*.py
do
    "$trial/pair/bin/python" -IB "$test" || exit 1
done
```

Run the shipping regression (`designer/flutter/test_installed_run.py`)
from the core checkout with the same pair interpreter. The ordinary
`pip wheel ./designer` build uses a different launcher and lacks the
Flutter clients. Both variants use the same wheel filename.

## Automated evidence on 28 December 2026

The pinned Studio build passed Rust formatting, Clippy with warnings denied,
316 Rust tests, Flutter analysis and 473 Flutter tests. These local Linux
x86-64 wheels were used on CPython 3.12.16.

| Wheel or core revision | SHA-256 |
| --- | --- |
| Studio `653a1b15` | `00a4170040510fa1e86bda43b3d0fc9763e66da538ff2840022a6061021e92a0` |
| App renderer | `847db4f48d1c5e01ecb76e7dc7d379762d1dab080309652dc4d8d6f50d94af2a` |
| Core `2be22927682f9644db817c07724ff494030a94b8` | `e2f3c6d89ca42ec6198832944fff2c3d38bd6e10139f0416b475ddee55b1e8ff` |
| Core `d179108dacda95f07e3070e0b64e6e71b2407327` | `15947396e49ee3c348eb3136abfa0c9ff17883da72d4092a09e171665b536e95` |
| Core `2fa64931c9db8a5794a0e4ba4cbc1306dcef5e7a` | `d826806d18db3f3fae52f3bf838b1f6e5bd1fd700dae885cc4ab274b90861225` |

Each core passed the 22 installed Flutter host tests and the additional
shipping regression. A named form gained a caption, label, hint and field
order. A wrong review digest could not save. Project reopen and reset
preserved Python bytes and core inspection confirmed the button change
and its reversal. Under isolated Xvfb, `hug design calculate_shipping`
saved a label without importing the module. After Studio closed, the
native app returned 12.5 for weight 10 in one call.

The Household Clock terminal preview showed both 40 and 80 columns.
In a private Bubblewrap environment with Xvfb and Konsole, explicit trust
started the application on a PTY, imported it once and Stop closed the PTY
on all three builds. Initial Xvfb runs outside Bubblewrap timed out waiting
for import. Ordinary desktop startup timing remains unverified.

On `d179108d` and `2fa64931`, Chromium exercised `hug design --web .`,
reviewed stub creation, stale saves, raw text, cancellation, explicit Run
and an executable example. It previewed four Clock routes, reviewed and
reversed a terminal style, then refused a stale launch. On `2fa64931`
a separate app without Studio displayed the repaired result after a field
rename. Removing Studio also preserved the shipping source and the core's
ability to read the saved button.

## Limits

The non-Flutter build remains unsuitable for this pairing. Its pinned
installer rejected the changed core wheel contents. With the core's own
wheel checker, the legacy suite expected HTML from plain `hug web`.
Running the unmodified backend suites individually against `d179108d`
gave 254 passes, 18 failures, two errors and nine skips. Failures included
managed web runs, stale organization settings and authoring diagnostics.
Use the Flutter wheel for the tested workflows. Other platforms, human
accessibility review and parity for all static type readers remain open.
