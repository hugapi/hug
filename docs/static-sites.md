# Publish a website from ordinary pages

Install the local Hug development wheel with the `sites` extra in a fresh
environment. Use the matching Studio wheel for visual edits. Keep the Hug
command and interpreter in the same environment. From a source checkout,
`python -m pip install '.[sites]'` builds the native code too.

Save this as `app.py` in an empty directory.

```python
import hug

hug.site(navigation=[("Home", "/"), ("About", "/about")])

@hug.page("/")
def home():
    return hug.heading("Low Tide")

@hug.page("/about")
def about():
    return hug.column(hug.heading("About"), hug.text("Notes from the inlet."))
```

Inspect before trusting a project. The plan reads literal decorators and
source without importing application modules, executing pages, resolving
templates or calling generators. It cannot enumerate registrations made at
runtime. The trusted build reconciles registrations and can reject a plan.

```sh
hug build . --static --plan
hug build app.py --static --base-url https://journal.example
python -m http.server --bind 127.0.0.1 --directory dist 8000
```

Open the local root and follow About. Copy only the static output to the
host. Each page has a directory index. The public URL ends in a slash.
Use directory targets with an app.py or a single Python module. The
default output is dist beside the module. A relative --output uses the
working directory. Leave out website flags for ordinary application bundles.
The documentation exporter still accepts `hug docs . --build NEW_DIRECTORY`.

## Decide what can be public

A build, dev or serve command runs trusted Python, including imports.
Review all helpers, decorators, generators, assets and application data.
Use a clean process with no credentials. Static inspection cannot prove
purity. A file in an asset mount is public even when only a protected page
uses it. Keep private data outside mounts, public templates and Markdown.
Avoid importing files with side effects.

Fixed public pages with simple returns work directly. Use `static=True`
to assert that a reviewed helper is deterministic and public. Choose
`static=False` for request-dependent reads. Guards, providers, query
inputs, managed effects and runtime forms belong on the backend. A
purely static build rejects runtime routes. A local POST form must
resolve to a matching POST handler. Links need a readable destination.
The route manifest records the allowed methods for each path. Only use `generate` for an
explicit, public finite enumeration of named path fields. The native
router converts the concrete fields before the handler sees them.

```python
from pathlib import Path

notes = {p.slug: p for p in hug.collection(Path(__file__).parent / "content")}

def posts():
    return notes.keys()

@hug.page("/posts/{slug}", generate=posts)
def detail(slug: str):
    post = notes[slug]
    return hug.markdown(f"# {post.title}\n\n{post.body}")
```

Start a file called content/tides.md with YAML between lines containing
three hyphens. Use text for title, description and lang. Use boolean
draft or private to omit a post. Filenames determine slugs. Raw HTML
in Markdown and author scripts are trusted. Fenced code with a language
uses local syntax highlighting. See examples/field_notes for typed links.
Use one dictionary per generated URL for multiple captures. The compiler
stops above 10,000 items per generator.

## Customize the output

Use Jinja inheritance under templates, or [composed navigation and
themes](site-authoring.md). Mount assets with
`hug.assets("/assets", directory="assets")`. Copy a shared stylesheet
between sites and select it with theme. Keep custom JS relative to the
document or derive paths from the script URL. The builder rewrites markup,
not strings inside JavaScript. Put settings in site.toml beside app.py.

```toml
title = "Low Tide"
base_url = "https://journal.example"
base_path = "/repo/"
theme = "/assets/site.css"
updated = "2026-12-29T00:00:00Z"
optimize = true

[locales]
es = "es"
```

Set the publication timestamp explicitly for Atom. Without one the feed
uses the Unix epoch for reproducibility. Supply your real public origin
before publishing. The preview default is example.invalid. Inspect
canonical links, Open Graph fields, RSS, Atom, robots.txt and sitemap.xml.
Search runs locally in search.html with an embedded index. Translation
text belongs in pages. See website/site.toml for alternate-language links.
The website's manual setting embeds the installed Hug manual with its
own local search and reference tree.

Repeated builds verify the previous inventory before reuse. Python,
configuration, content, route and asset-name changes invalidate page
caches. Literal template includes and inheritance invalidate consumers.
Assets are rebuilt separately. List additional local dependencies in
`include = ["helpers.py", "data"]` at the top of site.toml. These files
also ship in a hybrid backend. Use --clean after toolchain or external
input changes. Never rely on automatic tracking of arbitrary Python I/O.
Linux updates exchange complete directories atomically. On hosts without
atomic exchange, choose a fresh directory. If verification reports stale
output, inspect the differences and build to a fresh directory.

## Add a backend

Keep both original pages. Add this operation, then change the build flag.

```python
@hug.post("/contact")
def contact(message: str):
    return {"received": len(message)}
```

```sh
hug build . --hybrid --output release
hug serve release
```

Only release/public is public. Keep routes.json and backend private.
Run the artifact with a matching installed Hug and project dependencies.
Use the printed loopback address to POST JSON or form data to /contact.
The local host is for development and verification. It does not supply
public TLS, process supervision or production concurrency. The
examples/hybrid account denies requests without a matching bearer value
and FIELD_OFFICE_KEY. This is a local demonstration, never a deployed
identity service. A site.toml opts a directory into `hug serve .` and
`hug dev .` for mixed hosting and browser reload. Without that file,
use `hug dev . --hybrid` or retain existing project discovery.

## Edit visually

Run `hug design . --site` and open the printed private loopback URL.
With the Flutter Studio wheel, `hug design . --site --native` opens the
same source editing and export workflow in a desktop window.
Edit literal headings and text or add a fixed page. The preview shows
text without loading project code or assets. Save, reopen and review
the source before checking trust and exporting the saved revision.
Use the ordinary Studio editor for broader component design. Computed
expressions stay in their source files.

## Rehearse a static host locally

From a Hug checkout, use a fresh staging directory.

```sh
hug build examples/blog --static --base-url https://owner.github.io/repo/ --output stage/repo
python -m http.server --bind 127.0.0.1 --directory stage 8000
```

Visit /repo/, /repo/about/ and /repo/assets/site.css. Repeat with
examples/field_notes and website in separate staging directories.
The page at /repo/posts/tides/ should contain highlighted code without
client rendering. Use a fresh output directory for each project.

- **GitHub Pages**. Use the final project URL above. Set the
  [Pages workflow artifact](https://docs.github.com/en/pages/getting-started-with-github-pages/using-custom-workflows-with-github-pages)
  root to stage/repo. The project URL supplies the repo prefix once.
- **Cloudflare Pages**. For a root domain build with
  `--base-url https://journal.pages.dev --output stage/cloud`. Select
  stage/cloud as the [static output directory](https://developers.cloudflare.com/pages/get-started/direct-upload/).
- **S3**. Build with the final public origin. Preserve the folder hierarchy
  and configure [index.html as the website index](https://docs.aws.amazon.com/AmazonS3/latest/userguide/IndexDocumentSupport.html).
  For an object origin behind a CDN, resolve directory requests to their
  index documents at the edge. Test both the root and a deep link.

These commands only build and serve locally. Keep a reviewed previous
artifact for rollback and check deleted URLs before replacing a live tree.

## Limits of this development build

Load collections at module scope. Store project-local inputs in a dedicated
folder. Imported local Python modules and observed collection directories
are included in the private hybrid tree. A hybrid build checks the staged
entry in a fresh interpreter, so imports must be safe to repeat. Serve
runs from a disposable copy. Writes beside the module disappear on restart
or reload. Configure a separate application data directory for durable state.
Do not put application state or secrets under dist.

Use the Studio website editor for literal headings and paragraphs in a
named template as well as component text. Save one file per change.
Jinja expressions and inherited fragments remain handwritten. Studio
does not render scripts or evaluate Jinja for a preview. Both editors check for project source changes before saving or exporting.
Reopen after an external edit. Trust is cleared after each export attempt.

The local host supports ordinary buffered HTTP requests. Keep streaming,
WebSockets and root PWA installation on the standard Hug host. Site assets
share the eight MiB limit for images, fonts, styles and client scripts.
Use fresh output directories on Windows. The macOS exchange path needs
platform testing.

## Versioned API routes

Use the explicit version path, for example `/v2/quote`, on the hybrid host.
It matches the exported route manifest before dispatch. A query selector
such as `/quote?api_version=2` cannot add a missing `/quote` route.
