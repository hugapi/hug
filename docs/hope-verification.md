# Check Hug against its proposals

From the framework checkout, use Python 3.11 or newer. Reading the inventory,
hashing files and looking up named tests need no installed Hug, network, Git
process, package import or renderer. A proposal can be accepted while every
check is missing. An unmapped section has no implied coverage.

```sh
python tools/hope_status.py
python tools/hope_status.py --hope 328 --unverified
python tools/hope_status.py --json > before.json
python tools/hope_status.py --verify --suite checkout
python tools/hope_status.py --verify --suite rust
python tools/hope_status.py --verify --hope 317
python tools/hope_status.py --changed --baseline before.json
python tools/hope_status.py --baseline before.json --html
python -I -m unittest discover -s tests -p 'test_hope*.py'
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

Only pass `--verify` for a trusted checkout. The runner selects exact tests
from reviewed mappings and uses fixed command templates. It runs all mapped
suites unless narrowed with repeated `--suite` or `--hope`. Test code runs with
your normal permissions. Checkout checks use the standard library. Rust needs
Cargo with cached locked dependencies. Use a fresh environment with this
revision's installed wheel and CLI for installed tests. Browser checks also
need Playwright and Chromium. Flutter widget checks need the Flutter SDK and
prepared dependencies in flutter/. Widget tests, programmatic adapters,
pseudo-terminals and live browser checks answer different questions.

A report exits 1 for failed or inconsistent evidence, broken references or a
regression from a verified baseline. Verification also exits 1 for any selected
automated check that did not pass. Missing environments, ignored tests and
expected failures never earn credit. Read the state counts even on exit 0.
A report is not a release gate.

## Maintain the record

1. Review the canonical record and HOPE 0. Regenerate the inventory to a
   temporary file and inspect the diff before replacing the reviewed copy.
   The first revision supplies numbered decisions. Later revisions add drafts.
   The terminal revision directly descends from 5604e05. The independent
   execution draft lives on a separate line of development.
   `python tools/hope_index.py ../HOPE 3f176a0 3b10d5d d60f61b > proposed.json`
2. Add a stable ID in `tools/hope/requirements.json`.
   Use the proposal key and exact section heading, a narrow observable promise,
   category, area, relevant source files, suite, specific test IDs and remaining
   limitations. Keep the ID through revisions. Split independent promises.
   For a gap, supply an empty tests list and an explicit nonverified state.
3. Read each assertion. Review whether it would fail if the promise broke.
   List every required test and share a test across rows only where it checks
   each promise. Python uses file::Class.test_method, Rust uses a top-level
   integration test function and Flutter uses a literal widget test title.
4. Compare a proposed checkout with `--proposals PATH --hope 328`. Repinning a
   proposal, changing a mapping or changing a listed file invalidates the old
   evidence. Reverify, inspect failures and compare the new full report with
   the saved baseline. An unchanged unrelated file preserves earlier receipts.
   Update dependency lists as code moves. The tool cannot infer unlisted
   transitive dependencies or prove that a test assertion is relevant.

## Qualify a manual observation

Choose a row marked for manual verification. Print its current inputs with
`python tools/hope_status.py --manual-template 330-native > observation.json`.
Use a separate evidence folder per candidate. Perform the named interaction,
then enter the full implementation revision, ISO timestamp including timezone,
platform and exact artifact identities in the template. Fill out observer,
steps and actual result. Put a sanitized local transcript, recording or
screenshot beside the record. Enter its basename and SHA-256. Use a state of
`Verified`, `Failed` or `Skipped`. Retain the completed record as
`330-native.json` in the evidence directory. A verified observation applies
only to its recorded scope. Treat receipts as trusted review artifacts.
The runner checks completeness and attachment consistency. It cannot
authenticate the observer or judge what a screenshot proves.

## Read the inventory

The [decision notes](hope-reconciliation.md) explain why several draft
topics use existing decisions. The dashboard shows the selected checks and
each proposal's remaining unmapped sections. Section titles are reading
prompts. They can contain examples, rationale and multiple obligations.
An inventory entry with a single mapping is still partial coverage.
A removed requirement appears as a baseline regression, even after deletion
of its mapping. Review retirements before adopting a new full baseline.

## Check a candidate

Use the candidate environment's interpreter and a separate receipts directory.
Narrow the first run with `--requirement 304-quote`. Omit the selector for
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
fresh evidence. A passing draft check still leaves the design in Draft.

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
