# Studio compatibility with experimental bounds

Existing shipping and source examples opened in both editors. Studio
`c04b15d5` cannot preview the bounded shipping form. Keep the bounds
and use the new core's form renderer for that example. From
`examples/invariants` in a trusted copy, run `hug ui --web quote_shipping`.
Opening a live app executes project code.

## Pair tested

This development check used a disposable Linux x86-64 environment with
CPython 3.12.16, PySide6 6.12.1 offscreen, protocol
`3.0.0-alpha.2+protocol.28` and handoff 1. These hashes identify the
intermediate test pair. Check the activation record for the deployed pair.

| Installed wheel | SHA-256 |
| --- | --- |
| Hug 3.0.0a2 with bounds | `c43a0d8f610fa646b6744544b7d3c9769b9b1d3c33c1815099ed564a8d13b347` |
| hug-studio 0.1.0a1 from `c04b15d5156fefac12e8dbae516bbcaf9aa4be37` | `436416973a8956f1dd02549a0936e4426fe4d90b6f694cb10bc3f4c255e4aaac` |

`pip check` and `tools/beta/smoke.py` passed. Shipping at weight 10
returned 12.5 and 45.0. All 58 selected installed Studio tests passed
using the Studio revision's fixtures and test scripts under `designer/tests` —
20 in `qt_examples.py`, one in `qt_example_repair.py`, 24 in
`test_examples_runtime.py` and 13 in `test_studio_session.py`.

## Additional preview checks

For each case, open a disposable copy with an import marker using
`hug design --web --no-open FUNCTION` and the installed native Studio
entry point. Inspect the loopback open response and the Qt window.
Compare files before and after closing the editor. No import marker
appeared, no file was added and source and fixture bytes stayed intact.

| Input | Observed in both previews |
| --- | --- |
| `examples/shipping` and `examples/quotes` with their interface fixtures | Decimal weight and International checkbox. Web HTML had a disabled action and no form. Qt controls were disabled. The web open response for quotes listed Domestic, International, Empty and Negative. |
| Plain string argument | Inert text input. |
| Integer argument with `@hug.require` | Inert numeric input. The preview did not evaluate or display the Python predicate. |
| `examples/invariants` with its `Nonnegative` alias, inline `Annotated[int, hug.Range(ge=1)]` and inline `Annotated[str, hug.Length(min=2)]` | The web open request failed with the diagnostic below. Qt stayed on its project chooser with the same status and no sample controls. |

> weight: control unresolved from source. Use a supported public annotation for preview.

Studio ships its own static reader. A compatible launch protocol alone
does not add support for a new annotation. This check covered preview
opening through the web API and offscreen Qt. It did not test editing
bounds, a physical display or other platforms.
