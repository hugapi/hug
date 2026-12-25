# Time a fresh installation and first launch

Use a trusted [wheel pair](../tools/README.md) built from the same
source as this checkout. Keep exactly one wheel for each package in a
private directory. Use the build environment's Python, pip and packaging.
The [driver](install.py) verifies the wheel payloads before starting.
This includes RECORD, native architecture and checkout checks. Those
checks cannot authenticate a builder.

```sh
python -IB designer/benchmarks/install.py "$WHEELS" --samples 1 > smoke.json
python -IB designer/benchmarks/install.py "$WHEELS" --samples 100 > installs.json
```

Each round prepares two empty environments. It alternates which path
runs first, creates a new shipping project for each one and uses the
same interpreter for the driver and both environments.

- **Together** installs hug and hug designer with one pip invocation.
- **Separate** installs hug, verifies its dependencies and checks that
  the editor command is absent. A second invocation adds hug designer.

The driver measures creating the environment without pip separately.
It invokes the driver's pip with `--isolated`, `--no-cache-dir`,
`--python`, `--no-index`, local wheel paths and binary packages only.
The timings include each pip process. Wheel verification, generating
projects, dependency checks, counting files and cleanup are outside
these intervals. Building and downloading wheels, setting up Python,
creating accounts and deployment are outside the experiment.

Both paths start `hug design calculate_shipping --no-open` twice, in a
new process each time. Neither command has run in the fresh environment
before the first launch. Each [startup check](startup.md) fetches every
local asset, checks the shipping target and opens an inert form with
number and checkbox inputs. It requests an unsaved label change and
checks the new rendering. The project has a single 100-line module with
an import marker. A changed project or failed check stops the run.

Keep the JSON report with the wheel hashes and source revision. The
`first_open` and `repeat_open` numbers run from process start through
decoding the editable form. The separate preview requests, browser
startup, painting and shutdown are excluded from open. The report
includes raw nanoseconds, nearest-rank percentiles in milliseconds and
logical bytes. Below 100 samples per mode it reports medians only.
Installed size counts regular files in the environment excluding
symlinks. Subtracting the empty environment gives the package deltas.
These include pip metadata and bytecode and may vary with path length.
Compressed wheel size, unpacked archive size and installed size answer
different questions.

This measures first use after local installation on a running host. It
leaves the kernel cache intact. Python, pip, libraries and wheels can
already be resident. A cold disk, network install and first browser
session each require a different experiment.
