# Read a page layout without starting an app

The [message board](2.-message-board.md) has one page, a form and a
table. Hug can draw a read-only sketch from their Python declarations.
The preview reads the source without running the page, loading posts or
opening a database.

## What appears

- The board heading, literal text, rows and columns follow the source order.
- **Create Post** shows the public Email and Text labels. Dashed boxes mark
  their positions. The caption below them follows the submit label.
  Changing it leaves the heading outline alone. The preview cannot submit.
- **Recent Posts** shows the explicit Created and Text columns and the
  declared page size. It has no access to stored rows. Email is an input
  and is absent from these columns.
- **Read-only section** marks an expression the preview cannot describe.
  For example, a component returned by another Python function may depend
  on runtime state. Its code and output stay out of the sketch.

Keep secrets out of headings, captions and other display text. A preview
cannot establish whether a write is authorized or a reader returns the
right data. Check the [table options](table-checks.md) and test the
working page separately.

## Trying the integration

Page preview is under development. From the directory containing
`board.py`, `hug design board.py` requests a handoff to the separately
installed, optional hug designer. What the editor displays depends on its
version. The page renderer is currently available to Rust integrations
as `hug_render::preview::page` with the `preview` feature enabled.

To explore a single function with editable sample values, use
[the form preview](presentation.md) instead.

## Preview the site's own styling

For an explicitly selected application, pass its [inspected settings](site-authoring.md)
to `hug_render::preview::page_with_site(&layout, &site)`. A theme also
applies when the navigation list is empty. If links are present, the preview
prints their labels and marks the current page. It emits no destinations,
clickable links or scripts. Invalid settings return a diagnostic. The
original `page(&layout)` entry point uses the default theme without links.

## Preview shared content

Use `hug_source::section_catalog` with the selected file and current
workspace. Pass the result to `hug_render::preview::page_from_catalog`
with the site, page name and matched provider reference. Use `None` for
a public page. The shared [shipping note](section-insertion.md) appears
in place. Its call has one layout address. Words inside the note belong
to the helper definition and have no editable child addresses on the page.

If you use `page_with_sections` directly, obtain the page and sections
from the same source revision. The renderer checks reference locations.
A changed word of the same length can leave those locations unchanged.
Rebuild the catalog whenever the application or a dependency changes.
