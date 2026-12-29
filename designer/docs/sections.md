# Change a notice on two pages

A print studio displays its hours on the home page and on the class
listing. Keep that information in one ordinary Python function.

Save this example as `file.py` in a disposable folder and run
`hug design --web file.py` with the [matching installation](../tools/README.md).

```python
import hug

hug.site(accent="#245c90", font="serif-headings")


def visiting_hours():
    return hug.column(
        hug.heading("Visit the studio", level=2),
        hug.text("Saturday, 10 am to 4 pm"),
    )


@hug.page("/")
def home():
    return hug.column(
        hug.heading("Coastal print studio"),
        hug.text("Small editions printed by hand on the Oregon coast."),
        visiting_hours(),
    )


@hug.page("/classes")
def classes():
    return hug.column(
        hug.heading("Field sketching"),
        hug.text("Bring a sketchbook. Ink and paper are provided."),
    )
```

## Place the notice

Open **classes** and choose **Insert component**. Set **Component** to
**Shared section**, choose **visiting_hours** and pick the position after
the class description. **Review insertion** should add a single call to
`visiting_hours()` in the column. Check the position and who can see
the content. The app will call the helper when it builds the page.
hug studio reads its literal layout without running it.

Acknowledge the change, then choose **Save page change**. Select
**Visit the studio** on the canvas. The heading and hours share one
layer, with the definition's filename and line in Properties. Follow the
**home** use to select the same section on the other page.

## Change both pages

1. Choose **Edit shared text**. Select the second item in **Text to
   change** and replace the hours with **Sunday, noon to 5 pm**.
2. Choose **Review shared change**. Check that the diff changes only
   the text in `visiting_hours`. Use **Preview affected page** to switch
   between `home` and `classes`. Check each audience, especially if one
   of the pages requires an account.
3. **Back to shared text** keeps your edits. Once you are satisfied,
   review and acknowledge the change, then save it. **Undo page change**
   offers a reviewed inverse of the latest saved operation in this session.
4. In a trusted copy, run `hug web --no-open file.py` with hug alone.
   At the printed address check both `/` and `/classes`. Each starts
   with its own title. To offer a menu,
   [choose links explicitly](site.md).

## Change just the home page

Select **Coastal print studio**, choose **Edit display text** and enter
**Oregon coast print studio**. Check that the hours still appear below
the local heading. Use **Review changes** and confirm the only changed
line belongs to `home`. Saving leaves the helper and the class page alone.

On pages with shared sections, this local mode edits headings, levels,
text and button captions. Save or undo your draft before changing a
shared definition. The editor checks the helper calls again after every
change, including when the bytes before a call shift. On guarded pages
it checks the identity provider and controls again before saving. If a
provider changes on disk, reopen the page and review access again.

## What can be shared

Use a public, undecorated function in the same module. It can take no
arguments or [named text inputs](components.md). Return headings, text,
rows, columns, fixed page links and mounted images. The [hug section guide](../../docs/sections.md) describes
the recognized calls. Restrict insertion and shared edits to simple ASCII
function names. Computed content and actions stay in Python.

A page-only launch can show a section in context. Open the file or
project for a list of other uses and to edit a definition. A reference
outside the available selection can block a shared edit. Check callers
in other projects yourself. Previews for one shared change have a
combined 16 MiB limit. Stale files, unsupported references, unresolved
providers and ambiguous placements require another review or an edit
in Python.

## Reuse a map and a page link

In a file that already mounts `/media` and defines a public page at
`/details`, put this column inside a public page layout.

```python
hug.column(
    hug.heading("Tool map", level=2),
    hug.image("/media/plan.png", alt="Floor plan"),
    hug.link("View tools", "/details"),
)
```

Open the file in hug studio. Choose **Create shared section** on this
column and name it `guide`. Check the link destination and alternative
text in **Review Python**. Save, then choose **Insert shared section**
on another group and select `guide`. The page calls the same Python
helper at both locations. **Detach section** turns one call back into
local components. Change its image or link independently.

**Compare page sizes** shows an image placeholder and a disabled link.
The editor does not load the file. Flutter apps need a local PNG. Use an
empty alternative only for decoration. Each destination checks its own
access. For public pages, **Design** opens the destination in the editor.
Follow the return link with the placement number to find the exact call.
For a protected destination, [review the protected link](run.md#test-a-protected-link)
on the saved placement.

## Repair a missing menu destination

If a route changed in Python, **Manage page** → **Site appearance**
identifies missing destinations in a literal menu. The initial preview
omits the broken menu. Choose a listed replacement to retain the label
and order, or remove the link. Every missing destination needs a decision
before review. A protected destination still reveals its label and path
to visitors. A review cannot drop valid links outside the selected pages.
An undo that restores broken links warns that the application may fail
to start. Check the [navigation tests](../tests/test_navigation_runtime.py)
and [browser exercises](../tests/test_editor.py) for the exact cases.
