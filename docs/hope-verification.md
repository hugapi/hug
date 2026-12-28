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
the [candidate checks](../packaging/candidate.md). Rebuild after native changes.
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
   `python tools/hope_index.py ../HOPE 3f176a0 3b10d5d > proposed.json`
2. Add a stable ID in [requirements.json](../tools/hope/requirements.json).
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
