# Give a printmaker’s portfolio a shared menu and theme

Nora Vale’s fictional portfolio lists workshops on two pages. Clients
also have a studio page to review proofs. Give the pages a shared
visual style and choose exactly which destinations to announce.

## Try the local example

Use the [paired installation](../tools/README.md). Run this in a POSIX
shell from the checkout root to copy the [portfolio](../tests/test_site_runtime.py)
and [test account provider](../tests/test_actor_runtime.py).

```sh
DEMO=$(mktemp -d)
python -IB - "$DEMO" <<'PY'
import sys
from pathlib import Path

sys.path.insert(0, str(Path("designer/tests").resolve()))
from test_site_runtime import APP, AUTH

(Path(sys.argv[1]) / "app.py").write_bytes(APP)
(Path(sys.argv[1]) / "auth.py").write_bytes(AUTH)
PY
cd "$DEMO"
hug design .
```

Keep this exercise local. The provider accepts fictional identities
in test headers and creates a marker on import. It cannot authenticate
real clients. The two readers also create markers when called. Check
that the directory contains just `app.py` and `auth.py` during editing.

## Choose the links

Open `home`, then **Manage page** → **Site appearance**. Choose
**Classic blue**. Under **Page to link**, choose each function in
order and press **Add link**. Replace the suggested label.

| Function and path | Label | What a visitor can expect |
| --- | --- | --- |
| `home` at `/` | Portfolio | An introduction and the next workshop |
| `calendar` at `/calendar` | Shows & classes | Workshop details and the same events reader |
| `studio` at `/studio` | Studio | Proofs scoped to the account supplied by `identify` |

**Every visitor can read all three labels and paths.** Including
`/studio` advertises that the studio exists. The destination still
enforces its own access check. Omit that link if you do not want to
advertise it. Keep the guard either way.

Use **Up** and **Down** to adjust the order. Try an accent of
`#ffffff`. The editor should require a darker color. Restore
**Classic blue** and check that the chosen links remain. The preview
shows the current page and its menu without fetching any rows. Links
are inactive until you run the application.

Choose **Review site changes**. Check the warning about `/studio`
and the single addition after the imports. For all three links the
declaration should look like this.

```python
hug.site(
    navigation=[
        ("Portfolio", "/"),
        ("Shows & classes", "/calendar"),
        ("Studio", "/studio"),
    ],
    accent="#245c90",
    font="serif-headings",
    spacing="comfortable",
)
```

Confirm the review and choose **Save page change**. Reopen `home`,
choose **Edit layout** and replace `Field prints` with
`Linocuts of the estuary`. Review and save the wording change. The
menu and theme should stay in place. The
[Hug site guide](../../docs/site-authoring.md) lists supported
typography, spacing and color choices.

## Follow the links and check access

Read the whole application before [running the trusted copy](run.md).
Use Tab and Enter to follow **Shows & classes**. Look for **Sketch the
estuary** on both public pages and check that the active link follows
the page. Choosing **Studio** without a test account should return HTTP
403 before reading any proofs. The automated exercise below also checks
an authorized request followed by account revocation.

Visit `/pier` and `/marsh` directly. Each print has its own title
and calls the same Python section.

```python
def colophon():
    return hug.column(
        hug.heading("At the press", level=2),
        hug.text("Hand printed on recycled cotton paper."),
    )
```

These pages are public even though neither appears in the menu.
They inherit the shared appearance at runtime. The editor keeps the
function call in Python and omits these pages from its link choices.
Change the colophon once in `app.py` to update both print pages.
The JSON endpoint at `/edition` receives no menu.

## Change a route or reset the site

Stop the app before changing its registration. Remove the calendar
link, save, then [move its route](manage.md#change-an-existing-page)
to `/shows`. Reopen the site settings and add the updated link. An
existing link blocks moving or removing its destination.

Remove every link to keep just the theme. **Default style** clears
the visual settings while retaining any remaining links. Clearing
both removes `hug.site(...)` after review. Use **Undo page change**
to restore the most recent saved change. Reopen the full module with
`hug design .` if a single-page launch cannot review the other links.
Keep computed settings and comments attached to the declaration in Python.

## Reproduce the checks

Set up the [two environments](runtime.md) and run the test module.

```sh
"$CHECK/both/bin/python" -IB "$ROOT/designer/tests/test_site_runtime.py" -v
```

On 25 December 2026 all seven tests passed on Linux x86-64 with
CPython 3.12.16. They checked the exact source and inert menu, a later
wording edit, route conflicts, shared content, account checks, undo
warnings about restored links and refusal after outside edits. The
ordinary text **Our website** also survived a route change in an app
without site settings. A separate Chromium keyboard rehearsal reached
the calendar with JavaScript disabled at 320 and 1280 pixels. Neither
the home page nor the calendar required horizontal page scrolling.

| Wheel | SHA-256 |
| --- | --- |
| Hug 3.0.0a2 at `e90cdcf6` | `865c50992d0fa888a24411e61306c0c3ec1902445d82d1d1ddfe2888a91b783f` |
| hug-designer 0.1.0a1 | `8bc83f2ad4854edc0eac41baf7b59b29c70556f10cbf7516d3942f1ddb150766` |
