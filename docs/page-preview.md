# Read a page layout without starting an app

The [message board](2.-message-board.md) has one page, a form and a
table. Hug can draw a read-only sketch from their Python declarations.
The preview reads the source without running the page, loading posts or
opening a database.

## What appears

- The board heading, literal text, rows and columns follow the source order.
- **Create Post** shows the public Email and Text labels. Dashed boxes mark
  their positions. There are no usable controls or submit action.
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
installed, optional GuiBuilder. What the editor displays depends on its
version. The page renderer is currently available to Rust integrations
as `hug_render::preview::page` with the `preview` feature enabled.

To explore a single function with editable sample values, use
[the form preview](presentation.md) instead.
