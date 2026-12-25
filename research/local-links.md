# Local links in composed pages

A page can place a link next to its content.

```python
@hug.page("/")
def home():
    return hug.column(hug.heading("Library"), hug.link("Browse titles", "/books"))
```

## Reading source

The source inspector recognizes two positional Python string literals. The
label must be printable and nonblank. The path uses the literal route grammar,
including a leading slash and any trailing slash. A scheme, authority, query,
fragment, placeholder or dot segment makes the call opaque. Computed arguments,
keyword arguments, spreads and adjacent string concatenation also stay opaque.

A `link` node exposes `properties["label"]` and `properties["path"]` with decoded
values and UTF-8 byte ranges including the quotes. The call and argument ranges
work like those for headings. The node has no callable target, binding, reader or
action. Reusable section definitions still accept their existing display
vocabulary. Inspection alone establishes neither registration nor permission.

## Proposing changes

Pass `Component::Link { label, path }` to `attach_page`, `attach_with_actor` or
`insert_component`. Choose the destination from `site_routes` in the same
entry file. Register a destination first. A new file has no existing page
to choose. Copying a component, moving it or duplicating a page also checks
the affected links. The proposal identifies each destination and whether it
has a verified actor provider. A visible link can reveal the destination's
address to everyone who sees its containing page. Access still depends on
the destination's own rules.

Use `set_link(files, path, page, node, label, destination, actor)` to revise
the selected link, including one whose old destination has disappeared.
Pass the child index path from the inspected layout, with an empty slice
for a root link. Supply the containing page's exact actor provider when
guarded. Only changed literals are replaced. The review names the old and
new values and identifies the new destination's access policy.

Before changing a route or removing a page, resolve incoming links. For
example, `hug.link("Browse", "/sh\x6fp")` points to `/shop`. The authoring
tool checks direct `hug.link` calls throughout the entry module, including
conditional bodies, and refuses unresolved paths. It never rewrites references
as a side effect. Remove an individual link with `remove_component` when
another child remains. Review aliases, other modules, templates and external
bookmarks separately.

Run `cargo test -p hug-source -p hug-author` for the source and proposal
contracts. These checks execute no application code.
