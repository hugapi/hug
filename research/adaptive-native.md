# Native project browsing and independent tools

Four fresh 10,000-leaf projects passed the same installed `hug ui .`
exercise on `a6d4cb4c`. The application browser and two simultaneously
open modules ran in three distinct processes in each trial.

| Module | Input to `quote` | Result | Draft in `add.a` | Calls to `quote` / `add` |
| --- | ---: | ---: | ---: | ---: |
| `region.west.ops` | 10 | 20 | 123 | 1 / 0 |
| `region.east.ops` | 10 | 30 | 456 | 1 / 0 |

These values held in all four runs, including after revisiting the first
module and changing the window size. Earlier local build `desktop126`
also passed four smaller navigation trials with the same two tools, inputs,
results and drafts. Those trials used level-by-level browsing, ungrouped
sidebars and the arrow keys. They included a malformed sibling and an
unrelated module. They did not exercise project search or group headings.

## Repeat the large-project exercise

1. Use a fresh directory and environment. Install the frozen wheel and
   matching PySide6 Essentials and Shiboken wheels. Create packages
   `region`, `region.west` and `region.east` with initializers that touch
   distinct files on import. Put `ops.py` in each regional subpackage,
   with identical public names `quote(amount: int)` and `add(a: int, b: int)`.
   Multiply by two in the west and three in the east. Record each module
   import, each quote argument and any call to add in separate marker files.
2. Add 9,998 unrelated leaves under `warehouse/gNNN/mNN.py` using 100
   files per directory except the last. Give 9,997 of them a distinct
   `rate_N(weight: float)` function and an import marker. Leave the final
   file syntactically incomplete. The 10,000 count includes both operations
   modules and excludes package initializers.
3. Save these settings in the root `hug.layout.toml`.

   ```toml
   [project]
   layout = "sidebar"

   [modules."region/west/ops.py"]
   groups = { "region/west/ops.py:quote" = "Billing" }

   [modules."region/east/ops.py"]
   groups = { "region/east/ops.py:quote" = "Billing" }
   ```

4. Start `hug ui .`. Type `quote` and activate **Search project**. Expect
   two qualified hits in east, west order and one skipped source. Use End
   and Enter for west, then repeat with Home and Enter for east. Each hit
   should select the corresponding function in its module. Check the
   initializer list and the unchecked trust box before opening each module.
   Neither search nor inspection should import the selected code. Confirm
   trust and open each file separately, leaving the first window open.
5. In each tool window check the sidebar order **Billing**, **Quote**,
   **Other tools**, **Add**. Submit the quote from the table with Space.
   Use End, Tab and typing to leave the second form incomplete. Search
   for west again from the browser. Opening another instance should be
   unavailable. An attempt to close the browser while both tools are open
   should leave the session intact.
6. Resize each tool to 340 × 360, use Home to recheck the quote, then
   widen to 1050 × 720 and use End to revisit the draft. Filter by
   `billing`, Tab to the matching tool and Tab again to the amount field.
   Clear the filter. Page Down and Page Up should skip headings. Verify
   each draft and call log before closing both tools, then the browser.
   No unrelated import marker should exist.

## Evidence and limits

Linux x86-64, CPython 3.12.16, PySide6 Essentials 6.12.1, protocol 28.
The local driver used a test-only `sitecustomize` in the disposable
environment to schedule QtTest events on real offscreen windows. It
checked public controls, process identities, active modules and file
markers. It did not replace Hug's launcher or handlers. The four event
traces matched after removing process IDs. The driver targeted some
controls with programmatic focus. Physical keyboard traversal, screen
readers, window-manager activation, startup latency and user comprehension
remain unverified by this exercise.

The project (`7d29a570:tests/test_project_desktop.py`),
adaptive (`7d29a570:tests/test_adaptive_desktop.py`) and
example (`7d29a570:tests/test_desktop_examples.py`) suites passed 33 tests
on the same installed wheel with the driver inactive. They cover smaller
fixtures in CI. The large fixture, driver and traces are local evidence.
See [discovery measurements](../benchmarks/adaptive_discovery.md) for
separate command timings on earlier builds.

| Local artifact | SHA-256 |
| --- | --- |
| Frozen wheel | `253a24f5a5cd0a0ba1da69d2356d3f4747a7c786d6f73b099a37a680505d7cb5` |
| Installed CLI | `be8cee6dec2a8cc3ab7b9f73a5d1856391455f7a78747795800e30c3d07bc541` |
| Earlier desktop126 wheel | `6fe55d5023cd59a213f98be81af5982cc8ead067d584fc399f47dc121c009704` |
