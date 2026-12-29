# Choose navigation and styling for composed pages

See [static and hybrid publishing](static-sites.md) for a portable HTML build.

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

## Offer installation on the home screen

To make the example above installable, add one declaration at module level.

```python
hug.pwa("Workshop Notes", short_name="Notes", theme_color="#225e98")
```

Run `hug dev app.py` to check the manifest at `/hug-pwa/app.webmanifest`.
For everyday use, serve the site at a stable, dedicated HTTPS origin.
The temporary loopback port will change. Use the browser’s install or
Add to Home Screen command where available. The browser controls the
install prompt and may require prior interaction.

The public name, color and built-in hug icons are the same for every
visitor. Keep personal information out of the names. Installation opens
the composed `@hug.page("/")` through the usual access checks. Opening
from a nested page never saves the current URL, query or private link
in the manifest. The app may ask for a fresh sign-in.

By default hug registers no service worker. Add `offline=True` to
`hug.pwa(...)` for a connection notice when a later launch of `/`
fails offline. Visit once online first. The worker handles only a GET
navigation to the clean root. It uses no Cache Storage, stores no
records and never queues or replays writes. A failed submission can
have an unknown outcome. Check the journal before submitting again.

The app reserves `/hug-pwa/` and the optional worker has root scope.
Use a separate origin for each app and avoid registering a second worker.
Removing the setting does not immediately unregister workers on existing
devices. Clear the site's worker registration when retiring it.

This option applies to composed semantic HTML. Templates, custom HTTP
adapters and Flutter apps have separate document hosts. The
private Flutter shortcut (see `research/flutter-private-proxy.md` in the source tree)
keeps its own launch and sign-in flow.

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

## Style only the semantic HTML website

Use the example at the top of this page. Keep `hug.site(...)` in `app.py`.
Create `app.hug.toml` beside it, or append this table to the existing file.

```toml
[_html]
version = 1
css = '''
h1 { color: #245c90; font-family: serif; font-size: 2rem }
p { line-height: 1.7 }
.column { gap: 2rem }
'''
```

Run `hug web --html app.py`. Inspect both pages. Stop and restart after
editing the settings. Remove only `[_html]` and its two keys to restore
the site's original styling.

The rules apply inside `.hug.composed main` on **all composed pages** of
this entry module, including protected ones after authorization.
`hug.site()` is enough to opt in without a menu. Existing function settings
can share the file. Flutter, standalone forms, API responses and template
pages keep their own rendering. CSS cannot change permissions, validation
or document order.

| Selector | Available properties |
| --- | --- |
| `h1` through `h6`, `p`, `.page-link` | `color` using a high-contrast six-digit hex value, `font-family` using serif, sans-serif, system-ui or monospace |
| Same text selectors | `font-size` from 1rem to 3rem, `font-weight` from 400 to 800 in steps of 100, `line-height` from 1.2 to 2, `text-align` using start, center or end |
| `.row`, `.column`, `.reader` | `gap` from 0.5rem to 3rem |

The paragraph rule excludes form content and paragraphs with classes.
Choose one selector per rule and write each property once. Use at most
4096 bytes of CSS. Imports, URLs, scripts, comments, custom selectors and
unsupported declarations are rejected at HTML launch. For full markup and
asset control, choose a template and explicitly mount the public files.

For editors, `hug_render::website::describe(text)` returns the verified CSS,
scope, selectors and an empty resource list from a complete companion
snapshot. `plan(text, Some(css))` proposes an edit. `plan(text, None)`
resets the table. Review the diff and affected site pages before saving.
Pass candidate text to `hug_render::preview::page_with_website` with an
inspected layout, site and sections to preview it without importing
Python or fetching assets.
