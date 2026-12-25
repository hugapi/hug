# Recover a board and a shipping page while hug dev watches

A [Linux rehearsal](test_interruption.py) interrupts a disposable editor
between the two files of a reviewed save. A separate `hug dev` process
watches a protected board in the same folder. Another worker later
watches the shipping page and its typed function during a simulated
single-file interruption.

For an actual interruption, **stop reload and other writers first**.
Follow the [manual recovery instructions](../../docs/transaction.md#if-a-save-stops-partway-through).
This test deliberately keeps a worker up to check what visitors can
observe. An unchanged worker can still answer requests and execute
actions. A pending file or folder does not take an application offline.

## What the test checks

1. Create a board from [functions and an account provider](../../tests/test_actor_runtime.py)
   through the installed editor API. Review undo, withdraw the moderator's
   access in Python, then try that approval. The editor returns 409 and
   preserves both files. A worker with hug alone denies anonymous and
   withdrawn accounts. The remaining writer can read only that account's
   sample.
2. With the board serving, use Chromium to choose **New function**, keep
   the typed shipping inputs and add a page at `/shipping`. Review the
   placeholder and the absence of an access provider. This page is
   deliberately public and served separately. Confirm the two files.
   The harness sends SIGKILL to its own editor child as soon as
   `actions.py` appears. It requires the first module to match exactly,
   `app.py` to be absent, and the staged page and both recorded hashes
   to match independently known bytes.
3. Reopen hug designer. Confirm that the recovery name appears and
   both an approved save and an approved launch fail with 409.
   The unchanged board still serves its initial generation. Make a private
   copy of the whole disposable folder. Change its watched board heading
   from A to B while the reader still says A. Check the service during
   this deliberately inconsistent edit, then finish changing the reader.
   Restore the missing shipping page from the trusted fixture, with an
   exclusive create. Check that the service remains unavailable until
   the reviewed recovery directory moves outside the project.
4. Finish the shipping calculation in Python. Repeat with a synthetic
   `.guibuilder-<32 hex digits>.tmp` containing private test data.
   Independently change the function input from International to
   Express, then change the heading. Check that the reopened editor
   shows only the name, blocks both actions and preserves the stage.
   After setting it aside, submit weight 10 with Express and expect
   45.0. Restart the board and check access and unchanged records.

The board's two watched edits in step 3 are deliberate external changes.
The interrupted creation itself writes two new shipping modules that
the board does not import. The second worker watches those modules
directly. Both checks use the same entry directory as their markers.
Nothing in a marker selects a recovery command, filename or source
to execute.

## Repeat in disposable environments

Prepare the [two installed environments](../../docs/runtime.md#verify-a-wheel-pair-offline)
from one matching pair. Make Playwright and its matching headless Chromium
available to the paired Python. Use a private local filesystem on Linux.
These commands start only loopback services. The script uses a fresh
temporary directory per invocation.

```sh
export GUIBUILDER_HUG_ONLY_PYTHON="$CHECK/only/bin/python"
unset GUIBUILDER_BIN GUIBUILDER_HISTORY_DIR HUG_DESIGNER_HISTORY_DIR
for trial in 1 2 3; do
    echo "Trial $trial"
    "$CHECK/both/bin/python" -IB \
        "$ROOT/designer/research/acceptance/test_interruption.py" -v || exit 1
done
```

The interval between installs depends on scheduling and storage.
If both files land before the signal, the test fails. Record the missed
boundary. See the [Rust interruption test](../../docs/transaction.md#rehearse-an-interrupted-pair)
for a deterministic check at the save boundary.

## Results

Fedora Linux 45 x86-64, CPython 3.12.16, Playwright 1.66.1 and headless
Chromium 161.0.8219.4. Both environments used hug protocol 16.

| Wheel | Source revision | SHA-256 |
| --- | --- | --- |
| hug 3.0.0a2 | `f5100fe6` | `d828daefcdd76eeecc449010d6df757f40aed70bb32a2ac319c9e0bfd5fddd24` |
| hug-designer 0.1.0a1 | `6121c27b` | `b668976b35246103a7b51dafd174bc7ef392d099d02f407690425ba3f7397f0e` |

Each row counts fresh GETs in order. The observer waits 20 ms after
each response and stops after confirming the new generation.

| Trial | Worker | Original 200 | Unavailable 503 | Updated 200 | Mixed |
| --- | --- | ---: | ---: | ---: | ---: |
| 1 | Board | 37 | 100 | 1 | 0 |
| 1 | Shipping | 9 | 100 | 1 | 0 |
| 2 | Board | 37 | 75 | 1 | 0 |
| 2 | Shipping | 9 | 99 | 1 | 0 |
| 3 | Board | 35 | 100 | 1 | 0 |
| 3 | Shipping | 11 | 99 | 1 | 0 |

All three runs reached the interruption boundary. No sampled response
combined old and new labels. Separate GET and POST probes during each
pause returned 503 both before and after completing the source changes.
Request sampling can miss brief windows. This exercise covers local
development reload, one real process interruption per run and a simulated
temporary file. Power loss, concurrent writers outside the editor,
markers in other directories, deployment servers, other platforms and
human recovery decisions remain untested here.

## Protocol 19 recovery guide rerun

On 25 December 2026 the disk-backed Linux project reached the grouped
interruption boundary again. A private development attempt on tmpfs
missed the window because both files had already landed. That attempt
does not count as an interrupted transaction.

| Worker | Original 200 | Unavailable 503 | Updated 200 | Mixed |
| --- | ---: | ---: | ---: | ---: |
| Board | 45 | 99 | 1 | 0 |
| Shipping | 14 | 98 | 1 | 0 |

The combined [recovery guide](../../docs/transaction.md) build passed
246 installed checks in the main Linux run. A separate installation
passed 142 checks plus 21 guide and picker browser runs across Chromium,
Firefox and WebKit. The [guide tests](../../tests/test_recovery_guide.py)
include arbitrary directory names, a draft after a blocked save, refresh
and retry, keyboard navigation and narrow layouts. Manual recovery still
requires a trusted comparison.

- hug wheel SHA-256 `ef14ea6f1b58ffbf4db4944a9ac1740be115bc41fa503e2454482e770c974b64`
- hug designer wheel SHA-256 `3f2161d2947c67fad1dc2a937e477bed15fe32c07aea1b4cc4d10bde8117441a`
