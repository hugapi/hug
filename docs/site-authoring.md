# Choose navigation and styling for composed pages

Save the following as `app.py` and run `hug dev app.py`. Open the printed
address and follow the Archive link.

```python
import hug

hug.site(
    navigation=[("Home", "/"), ("Archive", "/archive")],
    accent="#225e98",
    font="system",
    spacing="comfortable",
)


@hug.page("/")
def home():
    return hug.column(hug.heading("Notes"), hug.text("Today's notes"))


@hug.page("/archive")
def archive():
    return hug.column(hug.heading("Archive"), hug.text("Earlier notes"))
```

Every option is independent. Omit `navigation` for a theme without a menu.
Links appear in the order you supply. Use distinct labels and the exact
local paths of composed pages in this application. Template pages, API
endpoints, assets and external addresses cannot be menu destinations.

**Every visitor who sees the menu can see its labels and paths.** Check
whether naming a [guarded page](guarded-layouts.md) reveals information.
Following a link still requires access at the destination. Leaving a page
out of the menu grants no protection.

Choose a six-digit hexadecimal accent with enough contrast against the
default surfaces. Try `#225e98` if a lighter color fails validation.
Fonts are `system`, `serif`, `serif-headings` and `mono`. Spacing can be
`compact`, `comfortable` or `spacious`.

## Propose a change from an editor

For display, call `hug_author::existing_site(&files, "app.py")`. Applications
without a declaration can keep their existing import order. Computed site
settings return a diagnostic. Use the stricter `inspect_site` before editing.

Use `hug_author::site_routes(&files, "app.py")` for a list of eligible
destinations in source order. Each candidate has a Python `name`, a
`route` and a `guarded` flag. A verified provider binding does not
establish what the provider allows. Selecting a menu link exposes its
label and path on every composed page. A missing destination stays out
of the list while you repair the declaration.

Supply the current entry file and sibling sources in a Rust `Workspace`.
The following example preserves the existing navigation and changes
only the requested setting in the site description.

```rust
use hug_author::{inspect_site, set_site};

let mut site = inspect_site(&files, "app.py")?.unwrap_or_default();
site.font = Some("serif-headings".into());
let proposal = set_site(&files, "app.py", Some(&site))?;
```

The caller returns `Result<_, Vec<String>>`. The planner replaces the
complete literal declaration, so begin with the inspected settings.
Passing `None` removes the declaration. The returned draft leaves imports,
handlers and unrelated source intact. Review the diff and any warnings
about links to guarded pages. Compare every source revision before saving.
The planner runs no Python and writes no files.

The editor accepts a standalone module with a direct `import hug` and
at most one module-level `hug.site(...)` call. Keep computed settings,
conditional registration, comments inside the call and unresolved
layouts in Python. A [route change](route-changes.md) stops if it would
break a navigation link. Remove the link first, move the page, then add
the reviewed destination. Remove the site declaration before removing
the last composed page.

## Repair a missing destination

Suppose a manual edit removed `/archive`, but the menu still links there.
Moving another page to `/archive` would put its contents behind the existing
Archive link. The planner checks the menu before and after moving, copying,
attaching or removing pages. It stops if a link is already broken.

Review the original declaration in Python. For a missing literal path,
use `set_site` with a complete replacement that preserves the other links
and styling, or explicitly remove the entire declaration with `None`.
`inspect_site` continues to report the broken link until the repair is
applied. Check the repaired menu before reusing the path. A computed
declaration, an ambiguous route or a link to an existing API or template
still requires a manual edit.

## Check the application

Run `hug check --runtime app.py` in a trusted checkout. This imports
the application and validates the full menu, even when an individual
page does not appear in it. Runtime registration snapshots validate the
settings too. Whole-application [snapshots](runtime-diff.md) include visible
menu labels and paths in order. Review the Python diff for styling.

Hug checks [text contrast](https://www.w3.org/WAI/WCAG22/Understanding/contrast-minimum.html)
at 4.5 to 1 for accent text on the supplied surfaces and white text on
accent buttons. It checks the [focus indicator](https://www.w3.org/WAI/WCAG22/Understanding/non-text-contrast.html)
against the error panel at 3 to 1. Check keyboard flow and readability
in your own pages, especially with long labels and narrow windows.

Use `site_for_repair(&files, "app.py")` only to populate a repair dialog.
It can recover literal settings that still mention a missing destination.
Compare each link to `site_routes`, review the exact replacement and pass
it to `set_site`. Validate the resulting workspace with `inspect_site`
before using it for preview. A repair candidate is not a verified menu.
