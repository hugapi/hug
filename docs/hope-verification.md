# Check Hug against its proposals

From the framework checkout, use Python 3.11 or newer. Reading the inventory,
hashing files and looking up named tests need no installed Hug, network, Git
process, package import or renderer. A proposal can be accepted while every
check is missing. An unmapped section has no implied coverage.

```sh
python tools/hope_status.py
python tools/hope_status.py --hope 328 --unverified
python tools/hope_status.py --json > before.json
python tools/hope_status.py --changed --baseline before.json
python tools/hope_status.py --baseline before.json --html
```

Run tests only in a trusted checkout. Choose a command after preparing
its environment. The last example spans several suites.

```sh
python -I -m unittest discover -s tests -p 'test_hope*.py'
python tools/hope_status.py --verify --suite checkout
python tools/hope_status.py --verify --suite rust
python tools/hope_status.py --verify --hope 317
```

Open `target/hope/index.html`. Keep a full JSON report outside the receipts
directory before changing the implementation. Store separate runs for each
platform or candidate using `--evidence DIR` on both verification and reporting.
Receipts default to `target/hope/receipts`. They identify the checkout revision,
actual file hashes, selected tests, interpreter, platform and observation time.
An installed check also records digests of the installed code and CLI. A digest
identifies the artifact exercised. Establish build provenance separately with
the candidate checks in `packaging/candidate.md`. Rebuild after native changes.
Keep receipts local because commands can include absolute paths.

Studio compatibility tests also record the installed editor executable.
Use `--studio-launcher PATH` to compare that file when selecting a pair.
The same core wheel can open a form with one editor and reject it with
another. The executable digest does not identify every Studio resource.

Only pass `--verify` for a trusted checkout. The runner selects exact tests
from reviewed mappings and uses fixed command templates. It runs all mapped
suites unless narrowed with `--suite`, `--hope` or `--requirement`. Repeat one
option to include several values. Different options must all match the
same row. Verification rejects a list of requirement IDs that has no match
in the selected proposals and suites. A successful `--changed` run can still
select zero checks when the inputs match the baseline. Test code runs with
your normal permissions. Use a clean environment with Git and Pillow for the
checkout suite. Without Pillow the blank-frame check skips and verification
exits 1. The unittest discovery command also picks up installed Hug tests.
These skip without Hug and can fail against an unrelated installation.

Rust needs Cargo with cached locked dependencies. Use a fresh environment
with this revision's installed wheel and CLI for installed tests. Browser checks also
need Playwright and Chromium. Flutter widget checks need the Flutter SDK and
prepared dependencies in flutter/. Widget tests, programmatic adapters,
pseudo-terminals and live browser checks answer different questions.

A report exits 1 for failed or inconsistent evidence, broken references or a
regression from a verified baseline. Verification also exits 1 for any selected
automated check that did not pass. Missing environments, ignored tests and
expected failures never earn credit. Read the state counts even on exit 0.
A report is not a release gate.

## Maintain the record

1. Review the canonical record, HOPE 0 and the submission rules in HOPE 1.
   Regenerate the inventory from committed files and inspect the diff before
   replacing `tools/hope/inventory.json`. The first revision supplies numbered
   decisions and drafts. Later revisions add drafts from other branches.
   To reproduce the current pins, run
   `python tools/hope_index.py ../HOPE 0e62d12 3b10d5d > proposed.json`.
   A checkout of the default branch alone may lack these decisions.
2. Add a stable ID in `tools/hope/requirements.json`.
   Use the proposal key and exact section heading, a narrow observable promise,
   category, area, relevant source files, suite, specific test IDs and remaining
   limitations. Keep the ID through revisions. Split independent promises.
   For a gap, use `"suite": "review"`, an empty tests list and an explicit
   state such as `"Missing implementation"`.
3. Read each assertion. Review whether it would fail if the promise broke.
   List every required test and share a test across rows only where it checks
   each promise. Python uses file::Class.test_method, Rust uses a top-level
   integration test function and Flutter uses an exact widget test title.
   For one interpolated variable, set `flutter_template` to the declared
   title, for example `Show $kind result`, and list each expanded name as
   a separate test on the same requirement. Offline checks find the title
   and literal values. Only actual matching test events establish a pass.
4. Compare a proposed checkout with `--proposals PATH --hope 328`. Changing
   proposal bytes, a mapping or a listed file invalidates the old
   evidence. Reverify, inspect failures and compare the new full report with
   the saved baseline. An unchanged unrelated file preserves earlier receipts.
   Update dependency lists as code moves. The tool cannot infer unlisted
   transitive dependencies or prove that a test assertion is relevant.

### Add a working draft

Use disposable sibling Hug and HOPE checkouts for this example. Start
HOPE at `0e62d12` and follow the header table in
`all/HOPE-9999--Executable-HOPE-Verification.md`.
Create `all/HOPE-9999--Reading-Labels.md` with number `9999`, title
`Reading Labels`, status `Draft`, type `Standards Track` and a
`## Normalize a label` heading. Specify that outer spaces are trimmed and
interior spaces preserved. Keep unnumbered drafts out of HOPE 0.
Commit the draft locally. From Hug, save a full baseline and regenerate
with the new primary commit **in place of** the old one.

```sh
python tools/hope_status.py --json > before.json
python tools/hope_index.py ../HOPE HEAD 3b10d5d > proposed.json
diff -u tools/hope/inventory.json proposed.json
```

Expect the primary revision to change across many entries. Check the paths,
headings and hashes before copying `proposed.json` over
`tools/hope/inventory.json`. If the draft changes later, replace its pin
again. Supplying both versions as separate sources can produce a
competing versions error.

Use the generated key `reading-labels` for `--hope` and the mapping.
Search the dashboard for `9999` to see all drafts. In Hug, add
`def normalize(label): return label.strip()` to `tools/reading_label.py`.
Create `tests/test_reading_label.py` with this test. The checkout runner
uses isolated Python, so load the reviewed source by path.

```python
import runpy
import unittest
from pathlib import Path


class ReadingLabel(unittest.TestCase):
    def test_spaces(self):
        source = Path(__file__).resolve().parents[1] / "tools/reading_label.py"
        normalize = runpy.run_path(str(source))["normalize"]
        self.assertEqual(normalize("  north  gate "), "north  gate")
```

Append this object to the `tools/hope/requirements.json` array.

```json
{
  "id": "label-whitespace",
  "hope": "reading-labels",
  "section": "Normalize a label",
  "area": "Labels",
  "category": "normative",
  "description": "Trim outer spaces and preserve interior spaces.",
  "source": ["tools/reading_label.py"],
  "suite": "checkout",
  "tests": ["tests/test_reading_label.py::ReadingLabel.test_spaces"],
  "gap": "Empty labels remain undecided."
}
```

With those files in place, expect one new check. Verify it and save a new
full report before editing the draft. Keep the first receipt separately
because verification replaces it.

```sh
python tools/hope_status.py --changed --baseline before.json
python tools/hope_status.py --hope reading-labels --proposals ../HOPE --verify
python tools/hope_status.py --json > passed.json
cp target/hope/receipts/label-whitespace.json first-pass.json
```

Change “outer spaces” to “outer whitespace” in the draft and run
`python tools/hope_status.py --hope reading-labels --proposals ../HOPE --baseline passed.json`.
The old pass becomes stale and the comparison exits 1. Without
`--proposals`, the checker sees only the pinned inventory. Review the new
promise, commit and repin it, then update the mapping and assertions under
the same ID. Try a leading tab in the test with `strip(" ")` in the
implementation. Run both commands below to see the failure. Restore
`strip()` and repeat them. A new pass clears the regression while the
input change stays visible.

```sh
python tools/hope_status.py --verify --changed --baseline passed.json
python tools/hope_status.py --regressions --baseline passed.json
```

For a full `--proposals` comparison the independent execution draft also
needs to be present. Assemble both pins in a temporary directory. Substitute
your reviewed primary commit for `0e62d12` after repinning.

```sh
corpus=$(mktemp -d)
git -C ../HOPE archive 0e62d12 all drafts | tar -x -C "$corpus"
git -C ../HOPE archive 3b10d5d all/HOPE-9999--Independent-Execution-and-Interaction.md | tar -x -C "$corpus"
python tools/hope_status.py --proposals "$corpus" --changed
```

## Qualify a manual observation

Use a separate evidence directory per candidate. For a rendered interaction,
start with a template from the exact source under test. Keep the draft file
outside the receipts directory until it is complete.

```sh
python tools/hope_status.py --suite manual
python tools/hope_status.py --manual-template 330-native > observation.json
sha256sum "$WHEEL" "$RENDERER" session.log native.png web.png
```

Record the full implementation revision, ISO timestamp with timezone and
platform. The artifact object maps identifiers to lowercase SHA-256 digests.
Graphical observations require both `wheel_sha256` and `renderer_sha256`.
For a source-only review replace the default key with a specific identifier
such as `source_archive_sha256`. Do not attach unrelated wheel identities.

1. Describe the scope and steps in `manual.steps`, then the actual result in
   `manual.actual`. Fill `file` and `sha256` for a retained, sanitized session
   transcript or other evidence. Use a basename beside the receipt.
2. For each requested host in `manual.renders`, supply the interaction,
   actual result, state and a distinct attachment. Record `Verified`,
   `Failed` or `Skipped` for that host. A widget test or adapter response
   cannot stand in for a desktop or web session. Retain terminal input
   and output for a keyboard journey.
3. Keep the overall state `Manual verification required` when collecting
   external results without a reviewer. The tool checks attachment bytes
   and identifies nonpassing runs. It cannot judge a screenshot, verify
   authorship or establish which build made a capture.
4. A reviewer who examined the evidence can add `manual.observer` and set
   the overall state. A pass requires every named host to pass. A failure
   takes precedence over a skip. An observer may reject a clipped or
   misleading result even when every driver found the expected text.
   Record that reason in `manual.actual`. Keep the earlier capture.

Copy the evidence and completed record into the candidate directory, then
compare the artifact identities in a non-executing report.

```sh
mkdir -p "$DIR"
cp session.log native.png web.png "$DIR/"
cp observation.json "$DIR/330-native.json"
python tools/hope_status.py --evidence "$DIR" --requirement 330-native \
  --wheel "$WHEEL" --renderer-wheel "$RENDERER" --check-renders --json
```

With Pillow installed, `--check-renders` requires receipts for the selected
graphical checks and decodes retained PNGs for successful desktop and
web interactions. A missing receipt fails this explicit check. Ordinary
reports still show outstanding manual work. The check rejects unreadable files,
single-color frames and captures over 32 megapixels. Keep the rejected
capture and repeat the interaction in a new directory. A browser can
expose a correct accessibility tree before painting a single visible pixel.
A nonblank frame still needs visual inspection. With `--html`, open
**Evidence and references** for links to checked PNG files. Keep the
local captures alongside their receipts. Without this option the
offline report only checks the declared files and hashes.

To exercise two concrete rows, use `flutter/check_postcards.py` with the
installed Hug executable and a fresh output directory. The default checks
the three-swatch proof for 326-proof. Add `--quote` for 330-native. Run each
once with `--native` on Linux and once in Chromium. The desktop driver needs
the system AT-SPI bindings and a private Wayland session. The web driver
needs Playwright and Chromium. Keep the driver logs and both images.

The renderer option compares the declared digest on graphical observations.
It does not install, launch or qualify Flutter. The core wheel option also
checks installed and browser receipts. Use separate runs for source reviews
that have no wheel. Old manual records without hashes or required host
captures need a new observation.

## Read the inventory

The [decision notes](hope-reconciliation.md) explain why several draft
topics use existing decisions. The dashboard shows the selected checks and
each proposal's remaining unmapped sections. Section titles are reading
prompts. They can contain examples, rationale and multiple obligations.
Every mapped proposal remains partial, including a proposal whose mapped
tests all pass. JSON `coverage` separates all mappings from selected states
and reports `verified_by_suite`, including manual passes separately. The
current `inputs` identify scope even before a first run. A changed promise
therefore appears in baseline comparisons without needing a receipt.
A removed requirement appears as a baseline regression, even after deletion
of its mapping. Use `--baseline before.json --regressions --requirement ID`
to inspect a retired ID. Verification requires a current mapping.
Review retirements before adopting a new full baseline.

### Inspect a report offline

Search for `328` or `HOPE 328` to restrict results to that proposal. Use
`9999` for all working drafts. You can also search by title, requirement
ID, source path or test name. The counts above the filters describe the
generated report. The live count beside **Clear** follows your search.

* Choose **Unmapped headings** to read the sections that still need
  review. State and area apply to mapped checks only. **Design conflicts**
  shows checks for proposals with outstanding decision notes.
* With a baseline, choose **Changed checks** or **Regressions**. Look
  above the filters for removed IDs. To see a complete comparison,
  generate the HTML without narrowing the command to a subset of checks.
* Use **State** to isolate stale or missing evidence. A stale row names
  changed inputs. A recorded test pass applies to the earlier inputs.
  Open **Evidence and references** for per-test results, the receipt and
  local source files. Pass `--proposals PATH` to link matching pinned
  proposal files. Copy the requirement ID link to revisit that check.
* Focus **Inspection command** and select all to copy it. This reads
  the same local paths again without running the tests. It can give a
  different result after edits or replacement of a receipt. Keep the
  original JSON and receipts for comparison. Keep the HTML local too,
  since it includes machine paths.

## Check a candidate

Use the candidate environment's interpreter and a separate receipts directory.
Installed and browser checks put the selected interpreter directory first
on the child PATH so helpers resolve the CLI that was checked. For tests
depending on the shared Flutter bridge, the installed core copy is
`hug/_app_session.py`. Check the separate renderer package in its build
workflow. Narrow the first run with `--requirement 304-quote`. Omit the selector for
the complete pass. Supply the same wheel when reading back a qualified run.
The wheel check compares package code, extension and CLI bytes against the
installation and records the wheel SHA-256. A different installed dependency
or native build can still change behavior. Record build provenance separately.

```sh
python tools/hope_status.py --verify --suite installed --wheel "$WHEEL" --evidence "$DIR"
python tools/hope_status.py --verify --suite browser --wheel "$WHEEL" --evidence "$DIR"
python tools/hope_status.py --wheel "$WHEEL" --evidence "$DIR" --html --json > candidate.json
```

For mappings under development, `--checkout PATH` reads source and tests from
an explicit Hug checkout while retaining the verifier's local inventory and
mappings. Trust both checkouts before executing. Record the verifier revision
alongside the run. For final qualification run from the integrated checkout
with its own mappings. A source mismatch is an unavailable environment and
requires a matching installation. A changed test or implementation requires
fresh evidence. Automated receipts also record the exact verifier in use
when the command started. Editing `tools/hope_status.py` marks them stale.
Use `--changed --verify` in the corresponding trusted test environments to
refresh them. A passing draft check still leaves the design in Draft.

## Compare with yesterday

Generate a full baseline before editing and keep its receipts.

```sh
python tools/hope_status.py --json > before.json
python tools/hope_status.py --changed --baseline before.json
python tools/hope_status.py --verify --changed --baseline before.json
python tools/hope_status.py --regressions --baseline before.json
```

Without a baseline, `--changed` selects stale inputs and invalid references.
With a baseline it also selects new checks, changed observations and artifact
changes. Selection happens before test execution. A corpus-only revision
change retains a receipt if the canonical proposal bytes are identical.
The original revision remains visible on the receipt. `--regressions`
requires a baseline and reports lost verification or removed mappings.
When the same named test has both passing and failing receipts on identical
mapped inputs, revision, artifacts, interpreter and platform, both rows
report contradictory evidence. A narrow selection still looks at the
other receipt. Recheck both and investigate inconsistent outcomes.
A historical failure can remain red in the full report while the regression
gate passes. Use the full verification command for release qualification.

Run `tools/build_flutter.sh prepare` with the cached SDK and packages before
widget checks. For independent reviews keep the generated HTML and JSON
together with their receipts. The HTML includes embedded styles and search,
with links back to the local checkout. The JSON retains all per-test outcomes.

For a moving integration branch, retain an unpacked source archive matching
the exact wheel's build revision. Run the matching installed interpreter with
`--checkout "$ARCHIVE" --verify --source-commit "$FULL_SHA" --wheel "$WHEEL"`.
The verifier reads the local Git object database next to its own mappings
and compares each mapped file and test to the selected commit before
running it. It reports missing tests when a newer mapping targets a test
that did not exist in the archived source. For later offline reporting,
keep `--checkout`, `--evidence` and `--wheel` and omit the two execution flags.
This check establishes the identity of mapped files. Keep the build receipt
that connects the archived source to the wheel.
