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
hug design --web .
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
[hug site guide](../../docs/site-authoring.md) lists supported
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

Both pages are public even though neither appears in the initial menu.
They inherit the appearance and the same menu at runtime. The JSON
endpoint at `/edition` receives no menu. Stop the app before editing.

## Give all the prints one colophon

1. Open `marsh` and select `colophon`. Check **Definition** in the
   inspector. Under **Uses in this selection**, follow `pier` and
   confirm the same wording. Each placement calls the same function.
2. In **Manage page** → **Site appearance**, add `marsh` at `/marsh`
   with label **Marsh**, followed by `pier` at `/pier` with label
   **Pier**. Review the two new entries and save. No helper code
   belongs in this diff.
3. Open `studio`. Choose **Manage page** → **Insert component**.
   Set **Component** to **Shared section** and **Section function**
   to `colophon`. Select the outer column and place it after
   `proofs`. Choose **Review insertion**. Check the one new call
   `colophon()`, then save.
4. On `studio`, select `colophon` and choose **Edit shared text**.
   Under **Text to change**, choose the sentence about paper. Enter
   `Printed by hand on linen & cotton.` for **Shared text**.
5. Choose **Review shared change**. Expect one string literal to
   change in the helper. Check that the review lists `/marsh` and
   `/pier` as public, and `/studio` with the `identify` provider.
   Use **Preview affected page** to read each print page and the studio.
   Confirm only when all three audiences can see this wording.
   Try **Undo page change** and **Redo page change** and review the
   same uses each time.

Run the trusted copy again. The new wording should appear once on
each print page, with a literal ampersand. Access to `/studio` still
requires the provider. A section receives no account or form data.
Keep private proof details in the guarded reader.

The [section guide](../../docs/sections.md) explains which display
functions the editor recognizes. [Adding a call](../../docs/section-insertion.md)
and [editing shared wording](../../docs/section-text.md) have separate
reviews. Reopen the full file if you selected a single page. A new alias,
an unresolved call or a changed provider can require another review.
Keep conditional content and unsupported references in Python.

## Change a route or reset the site

Stop the app before changing its registration. Remove the calendar
link, save, then [move its route](manage.md#change-an-existing-page)
to `/shows`. Reopen the site settings and add the updated link. An
existing link blocks moving or removing its destination.

Remove every link to keep just the theme. **Default style** clears
the visual settings while retaining any remaining links. Clearing
both removes `hug.site(...)` after review. Use **Undo page change**
to restore the most recent saved change. Reopen the full module with
`hug design --web .` if a single-page launch cannot review the other links.
Keep computed settings and comments attached to the declaration in Python.

## Reproduce the checks

Set up the [two environments](runtime.md) and run the test module.

```sh
"$CHECK/both/bin/python" -IB "$ROOT/designer/tests/test_site_runtime.py" -v
```

On 25 December 2026 all ten tests passed on Linux x86-64 with
CPython 3.12.16. They covered saved menus, linked route changes,
provider and source conflicts, an outside alias, a newly added page,
restricted selection and undo. The hug-only worker served the updated
wording on both public print pages and inside the studio. Anonymous
access to the studio was refused before reading proofs.

A scripted Chromium keyboard rehearsal followed section references,
added the two links and the third call, previewed all affected pages
and confirmed exact source after undo and redo. With JavaScript
disabled, keyboard navigation reached the calendar and **Marsh** at
320 and 1280 pixels without horizontal page scrolling.

| Wheel | SHA-256 |
| --- | --- |
| hug 3.0.0a2 at `d01b0a80` | `f3c657628dc3b017903d16494614fe9654616f30af82b334c2996006b4a4fad6` |
| hug-studio 0.1.0a1, py3-none | `320bf79e2d0df9e167f5a3bd99811683f1b537c7d5168f8423e88fa388490943` |
