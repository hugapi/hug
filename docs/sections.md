# Reuse a display section

Define a Python function for a piece of a page you want to show in
several places. Save this as `app.py`, run `hug dev app.py` and visit
`/` and `/archive`.

```python
import hug


def pickup_hours():
    return hug.column(
        hug.heading("Tool pickup", level=2),
        hug.text("Saturday, 9 am to noon"),
    )


@hug.page("/")
def home():
    return hug.column(hug.heading("Tool library"), pickup_hours())


@hug.page("/archive")
def archive():
    return hug.column(
        hug.heading("Previous loans"),
        hug.row(hug.text("Bring your receipt."), pickup_hours()),
    )
```

Changing the Saturday hours once updates both pages. Each placement
calls the function when the page runs. A section needs no decorator,
registration or template.

## Inspect without executing Python

For an editor, call `hug_source::section_catalog(path, text, files)`
with a workspace-relative path, the current UTF-8 source and any
sibling Python buffers in a `BTreeMap<String, String>`. The current
buffer wins over a saved copy in the map. Nothing is imported or read
from disk. Use `sections_in_workspace` with the same arguments if only
the list of sections is needed.

The catalog keeps a section's display tree separate from its calls.
For the example, the `pickup_hours` section has two uses.

| Page function | Zero-based child path | Source at the call span |
| --- | --- | --- |
| `home` | `[1]` | `pickup_hours()` |
| `archive` | `[1, 1]` | `pickup_hours()` |

The definition span covers the function statement. The line number
starts at one. Spans use UTF-8 byte offsets with an exclusive end in
the supplied buffer, including original line endings. In `catalog.pages`
a recognized call is a leaf of kind `section`. Its `section` property
names the helper and its node span locates the call. Guarded page bodies
stay opaque there. Use `catalog.guarded` for layouts with a verified
[provider binding](guarded-layouts.md). Checking a binding cannot prove
what access the provider grants.

The catalog uses Python's normalized Unicode identifiers. For example,
`ｒésumé()` resolves to `résumé` and its call span still covers the
exact characters in the buffer. Names starting with `_` and names omitted
from a literal `__all__` are excluded. The authoring tools currently
require ASCII helper names for inserting calls and editing shared text.

Each call records its page name and child path. To limit repeated copies
of long names, the catalog budgets 4 MiB across all public and guarded
page references in the module. Each reference costs 64 bytes plus the
UTF-8 length of the normalized page name and 8 bytes per path step.
For each argument, add 64 bytes plus the UTF-8 lengths of its name and
value.
If the budget is exceeded, inspection fails without returning partial
results. Shorten page names or split the module before trying again.

## What the catalog can recognize

Keep a public, uniquely bound, synchronous helper in the same module
as the page. Omit decorators, type parameters and return annotations.
An optional docstring can precede a single return statement. The Rust
catalog exposes it to the editor and omits it from serialized layouts
and rendered content.
The returned tree may contain literal `hug.row`, `hug.column`,
`hug.heading`, `hug.text`, `hug.link` and `hug.image` calls. A link needs a
literal label and a fixed local page path. An image needs a literal path
and an explicit alternative, including `alt=""` for decoration. These
facts identify the code. They do not verify a mount, load an image,
grant access or establish that a destination exists. The authoring
planner checks the page and mount declarations when proposing reuse.

Keys, actions, computed text,
other helpers and additional statements are outside this projection.

A helper can take no inputs or use [named display arguments](section-arguments.md).
Declare up to 32 required keyword-only `str` parameters. Use each directly
in `hug.text` or `hug.heading`. Callers supply literal strings by name.
A definition stores the parameter reference under `parameter` in place
of a literal `text` property. Each `SectionUse.arguments` entry identifies
the value and byte span at the call. The corresponding layout property
is `arg.NAME`. Keep the definition and all uses in one catalog snapshot.

The catalog counts direct calls inside literal rows and columns on composed pages. A call that makes up the whole page,
a conditional use, or a call through an alias may stay opaque. An empty
uses list means no supported placement was found. Check other Python
references before renaming or removing the helper.

The ordinary layout APIs continue to leave helper calls opaque. A span
identifies source for review. To propose another placement, use the
[section insertion workflow](section-insertion.md) and review the diff
against the same source revision.

For a helper that submits data, see [Share a form between two pages](form-sections.md).
