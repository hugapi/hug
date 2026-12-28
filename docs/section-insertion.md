# Reuse a display section on another page

A store may show the same shipping note on its front page and at checkout.
Keep the note in one ordinary Python function. Each page calls it explicitly.

```python
import hug


def shipping_note():
    return hug.column(
        hug.heading("Shipping", level=2),
        hug.text("Orders placed on weekends ship Monday."),
    )


@hug.page("/")
def home():
    return hug.column(hug.heading("Store"), shipping_note())


@hug.page("/checkout")
def checkout():
    return hug.column(hug.heading("Checkout"), shipping_note())
```

Changing the note affects both pages. Review every place that calls it
before changing the shared words.

## Propose the second call

Start with the same file, omitting `, shipping_note()` from the checkout
page. In the Rust authoring API, select the checkout column with the
empty child path and the gap after its heading with index 1.

```rust
let edit = hug_author::insert_section(
    &files, "app.py", "checkout", &[], 1, "shipping_note", None,
)?;
```

The proposal adds one call and a separator. It leaves the definition,
imports, handlers, success links and other page declarations in place.
Check the diff against the current buffers before saving. Planning runs
no Python code. The application calls the helper when building the page.

Choose a public, synchronous helper in the same file with no decorators,
parameters or return annotation. Use a single return statement with
literal headings, text, unkeyed rows and unkeyed columns. A group can
include a local link to a verified fixed page or an image under an
existing literal asset mount. The proposal reports labels, destinations
and alternative text even if the diff shows only the new call. Review
the audience again for each placement. No asset contents are checked.
Choose a nonempty row or column for the destination. A nested group's
path uses zero-based child indices. Unknown expressions on the edited
page and ambiguous comment placement can prevent the edit.

For a [guarded page](guarded-layouts.md), pass the reviewed provider as
`Some(&actor)`. The section receives no account identity. Only include
content every visitor admitted to the destination may see. Keep
account-specific reads in explicit [page controls](guarded-readers.md).

This operation uses the opt-in section catalog to verify the call in the
revised layout. Ordinary layout discovery still treats helper calls as
opaque. Other editing operations may therefore leave this page read-only.
