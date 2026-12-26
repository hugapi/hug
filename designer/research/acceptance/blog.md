# A journal from the orchard

**Night shift** starts with one December story and an About page.
Add a November archive, give three pages a menu and theme, then come
back to correct one story and credit the editor everywhere.

The [starting application](blog/app.py) is a fictional journal in one
Python file. Its `entry` function defines the layout of each post. The
headline, date and story belong to each call. The byline belongs to
the function. All three pages will be public to anyone who can reach
the running application. Use a disposable copy on loopback.

## Add the archive

With the [matching installation](../../tools/README.md), run the
following in a POSIX shell from the checkout root.

```sh
DEMO=$(mktemp -d)
cp designer/research/acceptance/blog/app.py "$DEMO/"
cd "$DEMO"
hug design --web app.py
```

1. Open **about**. Choose **Manage page** → **Add page to this file**.
   Use **November notebook** as the heading. Keep the function
   `archive` and route `/archive`. Choose **Create draft**.
2. Review the Python with Ctrl+S. Check the access notice. The diff
   adds a page with a heading in a column. Confirm and choose **Save
   changes**. The declaration of `journal` should still specify its
   own browser title.
3. In **Search components**, type `story`. Choose **Add section ·
   entry** with Enter. Choose the position after the heading. Fill
   in the first row below, then **Review insertion**. Check the single
   new call, acknowledge the review and choose **Save page change**.
4. Add another `entry` after the first one. Use the second row.
   Keep the angle brackets in the headline. The preview should show
   them literally.

| headline | dateline | story |
| --- | --- | --- |
| A shelf of stars | 24 November | Rows of dew caught the beam of my lamp. |
| `Moths & <moonlight>` | 9 November | Three winter moths rested on the shed door. |

A call looks like this, wrapped here for reading.

```python
entry(
    headline="Moths & <moonlight>",
    dateline="9 November",
    story="Three winter moths rested on the shed door.",
)
```

## Give the pages a menu

Choose **Manage page** → **Site appearance**. Try `#eeeeee` as the
accent. Review should be unavailable until you choose a darker color.
Select **Classic blue** and set **Spacing** to **Spacious**.
Under **Page to link**, select each route in order, press **Add link**
and set its label. Check the proposed declaration before saving.

```python
hug.site(
    navigation=[
        ("Journal", "/"),
        ("November", "/archive"),
        ("About", "/about"),
    ],
    accent="#245c90",
    font="serif-headings",
    spacing="spacious",
)
```

The preview shows inactive menu labels. Stop hug studio and read
the entire saved file. In the same directory use `hug dev app.py`
with [Hug alone](../../docs/runtime.md). Follow **November**, then
**About** by keyboard. Look for a single active menu item and a
different title on each page. Disable JavaScript and narrow the
window. All three pages should remain readable. Stop the worker.

## Correct one story and redesign the journal

Reopen `hug design --web app.py`. Choose **archive**.

1. Select `Moths & <moonlight>`. Choose **Edit this use** and pick
   `story`. Enter **Four winter moths rested on the shed door.**
   **Review this use** should change only that call. Save it.
2. Select the same entry and choose **Edit shared text**. Replace
   the credit with **Field notes by Kit Lark. Edited by Inez Vale.**
   Choose **Review shared change**. Under **Preview affected page**,
   check `journal` for one credit and `archive` for two. The About
   page has no entries. Confirm that only the byline in `entry`
   changes. Save, then review and confirm **Undo page change** and
   **Redo page change**. The four moths should survive both.
3. In **Site appearance**, change **November** to **Earlier notes**.
   Keep `/archive`. Choose a `#175348` accent, **Serif** typography
   and **Compact** spacing. Save and check the three routes again
   in the trusted worker.

## Where the limits are

This journal has a short, hand-curated list of public entries.
[Named section inputs](../../docs/components.md) accept literal
strings. Author the function, editorial rules and any dynamic
collection in Python. For template-driven publishing, see the
[separate Jinja study](sites.md#low-tide-journal). A hidden menu
destination does not protect a draft. Keep private material out of
public content and inspect the full diff, including context lines.

If another writer saves while you review, reopen the updated file
and check the new content and affected pages before trying again.
A shared change cannot replace a per-use headline. Use **Edit this
use** for that correction.

## Installed checks

The [three checks](test_blog.py) use disposable copies, the
[paired environments and Playwright](../../docs/runtime.md), and a
trusted local copy of axe-core when `HUG_AXE_JS` is set. Run the following
from the checkout root with all three Playwright browsers installed.

```sh
export GUIBUILDER_HUG_ONLY_PYTHON="$CHECK/only/bin/python"
for engine in chromium firefox webkit
do
    GUIBUILDER_BROWSER="$engine" "$CHECK/both/bin/python" -IB \
        designer/research/acceptance/test_blog.py -v || break
done
```

- The browser exercise independently replays each visible Python
  diff and compares it with the expected file before saving. It
  checks the bytes after save, including undo and redo. Both designs
  run on Hug alone at 320 and 1280 pixels. The exercise checks titles,
  keyboard navigation, the current route, heading order, credits,
  escaped text, spacing and color with JavaScript disabled. A separate
  script-enabled tab runs the automated accessibility scan.
- A test-only copy contains an import marker and an unreferenced
  draft. Opening it and reviewing shared text creates no marker.
  Neither response contains the draft. An invalid destination, a
  shared edit directed at a parameter and a stale save all return
  HTTP 409. The other writer's correction remains on disk.
- A trusted copy containing only the extra synthetic draft serves
  none of that text on the three pages. Requests for `/draft` and
  `/app.py` return 404. These checks cover this fixture only.

All three checks passed in Chromium 161.0.8219.4, Firefox 162.0.1 and
WebKit 27.2 on Linux x86-64 with CPython 3.12.16 and Playwright 1.66.1
on 25 December 2026. Axe-core 4.10.3 reported no violations for the
tested pages. Human accessibility and usability results remain separate.

| Wheel | SHA-256 |
| --- | --- |
| Hug 3.0.0a2 at `fbf18fb8` | `6fe06a48b042f36b79c3a204a20395ca1359636a08c9ca96a44a38d6b26f692d` |
| hug-studio 0.1.0a1 | `d095dfb1aa80de3eb532b34f4685d034ee3fd016ec4917620381c71e2b0761c9` |
