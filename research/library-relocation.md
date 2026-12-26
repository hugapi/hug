# Moving a generated library page into a clean environment

[HOPE 328](https://github.com/hugapi/HOPE/blob/aca0939db4749d6d6b4dcbba3293431a2f2a147f/all/HOPE-328--Using-Existing-Python-Libraries.md)
asks whether a page generated from a selected function can run without the
editor. The [relocation test](../tests/test_generated_library_relocation.py)
starts from a local package exporting `postage` as `estimate`. The Rust
[authoring fixture](../crates/hug-author/examples/author_fixture.rs)
proposes an application with this binding.

```python
import hug
from parcel_rates import estimate

quote = hug.library.bind(estimate, weight=int)
```

Only `app.py` moves. The original package directory is deleted before
the test creates a fresh virtual environment. The destination receives
the exact Hug wheel and local dependency wheels using pip's offline
installer. No editor, network package index or source path is required.
The runtime checks and actual loopback service use the destination CLI
and interpreter.

## Reproduce

Use a development checkout with a working Rust toolchain and a Python
interpreter with pip supporting `--python`. Set `HUG_TRIAL_WHEEL` to the
absolute path of one locally built, compatible Hug wheel.

```sh
cargo build --locked --offline -p hug-author --example author_fixture
export HUG_AUTHOR_FIXTURE="$PWD/target/debug/examples/author_fixture"
python -IB -m unittest discover -s tests -p test_generated_library_relocation.py -v
```

The generated-application job supplies both variables on Linux CPython
3.12. Without either variable the test skips. The wheel fixtures are
synthesized locally from the same reviewed source as the generator input.
Each change is followed by a fresh process, so no previous import can
satisfy the next check.

## Observations

Linux CPython 3.12.16, desktop100 wheel SHA-256
`f5b906741296ebf307a082e045431074310a7798347ec76cd871faf068ff9ab0`.
The test ran the same application through all six states in order.

| Installed parcel-rates | Runtime check | Launch and request evidence |
| --- | --- | --- |
| Absent | `HUG-IMPORT-001` | Exit 2 with dependency and interpreter guidance. No URL or traceback. |
| 1.0 with the reviewed source | Passed | Opening the page made zero calls. `/estimate` returned 404. Submitting 10 returned 1250 after the redirect and recorded exactly one call. |
| 2.0 renaming `weight` to `kilograms` | `HUG-LIBRARY-001` | Exit 2 before serving. No new call. |
| 2.1 adding an optional keyword-only `multiplier=2` | `HUG-LIBRARY-001` | Exit 2 before serving. No new control or call. |
| 3.0 raising an import error | `HUG-IMPORT-001` | Exit 2 before serving. The private exception message stayed out of diagnostics. |
| Restored 1.0 | Passed | The application bytes and single-call log were unchanged. |

Desktop97 also detected the missing dependency in `hug check app.py
--runtime --json`, but its web launch printed a traceback and exited 1.
Desktop98 passed the new refusal assertions.

## A new input needs an explicit decision

The optional-input regression failed on desktop98 (wheel SHA-256
`5604934b1e026b9598618ee7def2cc8a10559f8b13c647c773a83d89103e88bd`).
The dependency changed from `postage(weight)` to
`postage(weight, *, multiplier=2)`. The original binding still passed
the runtime check and the served HTML exposed an input named `multiplier`.
This could let a customer change a price without any application edit.

On desktop100, the [binding](../docs/library-api.md) requires a type for
every input. The unchanged page refused to start with version 2.1. In a
separate trial, explicitly adding `multiplier=int` to the binding let the
form start again. Submitting weight 10 and multiplier 3 returned 3750.
If customers should never change the multiplier, keep it inside a trusted
Python function and expose only the weight.

Pin and review the dependency version for deployment. Before upgrading,
compare the public parameters and behavior with the reviewed application,
including defaulted inputs. Re-run the runtime check and exercise the
form in the destination environment. A signature check cannot establish
whether the package's implementation or side effects have changed.
