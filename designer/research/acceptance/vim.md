# Move a Python definition and resolve a competing page edit

Can someone follow a page from hug studio into a text editor, save a
change there and keep working visually? The [installed browser check](test_vim.py)
uses the [source button](../../docs/jump.md) to start a local Vim process.
Vim records its own buffer path, cursor line and text before writing.
This distinguishes reaching the right definition from merely asking a
launcher to open it.

## Follow the board edit

1. Open a temporary copy of the [board](../../../examples/board/board.py).
   The test uses the name `district board.py`. Select `home`. Choose
   **View source details**. The location reads `district board.py:34`.
   Opening this dialog alone starts no editor.
2. Choose **Open in Vim**. Vim sees `def home():` on line 34. Its test
   script changes the heading from **Post board** to **Pine notices**,
   adds a comment at the top and saves. The unmodified visual draft
   [reloads from disk](../../docs/watch.md). A launch request with
   the old revision returns HTTP 409 and starts no process.
3. In Layers select the heading and choose **Edit layout**. Type
   **Morning deliveries** without saving. Open the source again. The
   location and Vim's own cursor now agree on line 35. This time Vim
   saves **Evening deliveries** in the same heading.
4. Wait for **Compare**. **Run locally** is disabled. Ctrl+S shows both
   headings and offers no save. Choose **Keep draft**. The inspector
   still shows **Morning deliveries** and the file still has **Evening
   deliveries**.
5. Choose **Compare**, then **Discard draft and reopen**. Edit the
   reloaded heading to **Morning and evening deliveries**. Review
   the Python diff before saving. The final file keeps the external
   comment, form, connections and table options byte for byte. Only
   the heading changes. The exercise creates no database or import
   marker.

When the same heading changes on disk, the page workflow requires a deliberate reopen. For unchanged layouts, see [reapplying captions](../../docs/watch.md#keep-a-caption-while-editing-python).
For a separate shipping form the presentation settings live in TOML.
The other cases distinguish those operations.

| Case | Observation |
| --- | --- |
| Clean form | Vim reaches `calculate_shipping` at line 4 and renames `weight` to `mass`. The canvas follows the change and the displayed definition moves to line 5. |
| Unrelated draft | **Reapply and review** preserves a pending **Get rates** button. No TOML is written until the operator saves. |
| Saved label | The old label requires an explicit mapping to `mass`. The original companion survives through review. |
| Launcher failure | The dialog reports that the program could not start and keeps the copyable location. |

## Repeat with a trusted Vim

Use [matching environments](../../docs/runtime.md) and [Playwright with
the three engines](../../benchmarks/browser.md). Run from the checkout
root in a POSIX shell. Set `GUIBUILDER_TEST_VIM` to an absolute path
you trust. An unset path or unsupported system skips the Vim tests.

```sh
set -eu
P="$CHECK/both/bin/python"
export GUIBUILDER_HUG_ONLY_PYTHON="$CHECK/only/bin/python"
export GUIBUILDER_TEST_VIM=/usr/bin/vim GUIBUILDER_TEST_VIM_KIND=vim
"$P" -IB designer/tests/test_jump_runtime.py -v
for browser in chromium firefox webkit; do
    GUIBUILDER_BROWSER=$browser "$P" -IB designer/research/acceptance/test_vim.py -v
done
```

The test points `HUG_DESIGNER_EDITOR` at its own launcher outside the
project. This launcher takes the exact line and absolute file arguments
from the installed bridge. It adds a fixed script and runs Vim in
restricted, silent Ex mode with no startup files, plugins, modelines,
swap, backups or history. The script uses normal-mode commands to
change quoted text in the board. A disposable home contains marker
files that would expose unexpected configuration loading. The test
checks that the launcher never receives an unrelated environment
value. Use only the supplied disposable fixtures.

## Evidence and limits

On 25 December 2026 all five cases passed separately in Chromium
161.0.8219.4, Firefox 162.0.1 and WebKit 27.2 with Vim 9.2 patches
1–1302, CPython 3.12.16 and Playwright 1.66.1 on Linux x86-64. Four
[adapter checks](../../tests/test_jump_runtime.py) also passed.
The six editor argument formats in those checks use a recorder.

| Installed wheel | SHA-256 |
| --- | --- |
| Hug 3.0.0a2 at `bbd1b247` | `210e8bd2a7ec18361684355107b94c2bfce95861486b9bfbae65021191bfc359` |
| hug-studio 0.1.0a1 at `5e3f4d62` | `56a9abe17895bea1d9dcc323d6a68eed1bbfc601f79cf2cb7ca48c5488c5c4d2` |

This run checks saved local Python changes and the selected page or
function definition. It leaves unsaved text editor buffers, remote
filesystems, graphical editor launches, desktop focus and unaided human
editing unverified. No Neovim or other editor application was launched
in this run. The [earlier Vim and Neovim checks](../../docs/jump.md#rehearse-a-round-trip-through-vim)
used a different build.
