# Inspecting sections that read data

A library can put the same inventory table on several pages. A developer
reviewing a new placement needs to see which reader runs, which columns
become visible, and whether the reader receives the current actor.

```python
import hug
from library import identify, search_catalog


def inventory(*, title: str):
    return hug.column(
        hug.heading(title, level=2),
        hug.table(
            search_catalog,
            key="stock",
            columns=["isbn", "title"],
            filters=["category"],
            page_size=10,
        ),
    )


@hug.page("/desk", provide={"_actor": identify})
def desk(*, _actor):
    return hug.column(hug.heading("Library"), inventory(title="Available books"))
```

Here `library.py` could define `identify(request) -> str` and
`search_catalog(*, _actor: str, category: Literal["All", "Fiction"] = "All")`.
The application owns the authentication and record selection rules.

## Source contract

Use `hug_source::table_section_catalog(path, text, files)` with the entry
module and exact sibling buffers. It neither imports modules nor invokes
the helper, provider or reader. The existing display-only catalog continues
to leave the inventory call opaque.

* `sections` contains display helpers. Each member of `tables` pairs a
  `section` with a `reader` carrying its source path, definition byte span,
  target name, actor requirement and node path relative to the helper.
* The helper is a synchronous, undecorated module function. It returns
  one unkeyed column with a heading and one keyed table. Choose a literal
  heading and no parameters, or a required keyword-only `title: str`
  used as the heading and supplied as a nonblank literal at each call.
  Polling, forms and external event connections are outside this grammar.
* Inspect `section.root.children[1]` for the table. Its `fields` are the
  explicitly selected public columns in order. Its `selected_filters()`
  yields the named keyword-only string Literal filters, choices and
  verified `default_choice` indexes. Other inputs stay unselected.
* The page call is a leaf of kind `table_section` inside a literal row
  or column. Its `section` and optional `arg.title` properties carry the
  original UTF-8 spans. The table belongs to the definition. Each page
  may use that helper once. Transparent groups share a key namespace.
  Repeated handlers in a namespace need distinct explicit keys everywhere.
* For a protected page, use the matching `guarded` projection and verify
  its provider identity. The example reader has path `[1]` within the
  helper and `[1, 1]` in the guarded page's controls. A reader requiring
  `_actor` cannot be placed on a public page. A shared reader on a
  protected page does not automatically receive the actor.

## Limits of the evidence

The inspector checks argument shape, including cursor and limit as a pair,
and requires defaults for other unsupplied public arguments. It cannot
determine which rows a function returns, whether the selected columns exist
in every row or whether a provider enforces suitable permissions. Review
the implementation and exercise allowed, denied and empty results.

Treat opaque roots, missing guarded projections and unresolved calls as
unknown. The verified use list excludes them. Before applying a change,
reinspect the candidate buffers and verify the intended page and call
path. Never infer that a helper has no other callers from this list alone.

Run `cargo test -p hug-source --test table_sections` for the inspection cases.

For installed examples covering pagination, filter isolation and revocation,
see [the table section runtime trial](table-sections-runtime.md).
