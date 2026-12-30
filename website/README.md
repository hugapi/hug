# hug everything.

The site is a conventional Hug application. The installed wheel contributes
its manual. The public tree needs a static file server and no internet
connection. Nothing in the browser invokes a Python server. Only build trusted
sources. The local origin defaults to example.invalid in discovery metadata.
No production origin or hosting configuration is set.

## Reproduce locally

Start in the Hug repository root on Linux with Rust, Cargo and standard
CPython 3.11 or later. The tested source base is
`fb282d5c7ec222681e471ea51249c9a58c65b725`. Use a fresh environment and
empty wheel directory. Package version alone cannot identify the manual or
the command. Keep the matching executable on PATH.

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install build
python -m build --wheel -o target/site-wheel
python -m pip install --find-links=target/site-wheel "hug[sites,mcp,browser]==3.0.0a2"
hug build website --static --plan
hug build website --static --output target/public
python -m http.server --bind 127.0.0.1 --directory target/public 8843
```

Open http://127.0.0.1:8843/ and try /?view=phone&kg=9 or /es/?view=mcp&kg=8.
Only the sites extra is needed to export. Prefer an explicit wheel path if
another source offers the same version. For offline installation supply a
complete local wheelhouse and use --no-index. Install the Chromium revision
matching Playwright if needed with `python -m playwright install chromium`.

## Verify and refresh

```sh
python website/check_examples.py
python website/verify.py
python website/record.py
python website/gallery.py
git diff -- website
```

The first command executes trusted examples extracted from target/public.
The second builds twice into fresh directories, compares every file, checks
links, the exported banner and stdlib examples, then runs Chromium on a
temporary loopback origin. Screenshots go to target/website-proof.
The last two commands regenerate tracked recordings and gallery assets.
Review their diffs and rebuild after intentional changes. Screenshot pixels
can vary across hosts. The recorded examples are inputs to the static build,
so an export does not need Flutter, Playwright or an MCP server.

## Design and evidence

- Keep the supplied blue banner intact and support it with the Python
  promise. The parcel uses the original transparent Hug koala. Interface
  controls pair names, icons and colors. A dashed orange link opens the
  extension workshop. The local Red Hat Display font carries its OFL notice
  in the stylesheet and FONT-LICENSE.
- The playground accepts whole kilograms from 1 through 20. That is a
  recording limit. Python accepts floats. CLI, HTTP and MCP results were
  captured from the installed build. Desktop, Web and TUI simulate controls
  and replay CLI values. The Android example uses a separate, bounded
  integer calculation in cents. Both the browser trial and the unsigned
  x86-64 Flutter APK built locally. No signing, device installation, physical
  phone, iOS or store testing was done.
- The extension workshop uses the public hooks from tools/check_protocol.py.
  Its copied scaffold built a wheel and sdist. Both passed the extension
  boundary scan. The installed wheel returned QUOTE 5.00 and refused an
  unknown operation, negative weight and unregistered function. Discovery
  works before explicit project enablement. Invocation requires enablement.
- The HOPE list is a local snapshot of accepted 300–336 and the drafts at
  2ae7dcdc3ec5dca382e55a27a27082f69788fae1. Proposal links require network
  access and the corresponding revision on the public remote. Verify those
  links and supply a real --base-url before any future publication.
- Two independent design reviews covered the prototype and the expanded
  site. Follow-up fixes include stable focus, preserving unsent valid edits,
  correct terminal keys, short-screen branding, and command visibility.
  Local Chromium tests cover both languages, keyboard, emulated touch,
  reduced motion, copying, URL restoration, offline search and no-script
  navigation. Manual screen reader, native mobile and cross-browser testing
  are separate. The manual and deeper guides are English.
- The verification host used CPython 3.15.3, Hug 3.0.0a2, MCP 1.30.0,
  Playwright 1.56.0, Jinja2 3.1.6, Markdown 3.11.5, Beautiful Soup 4.15.0,
  Pillow 13.0.0, Pygments 2.21.1 and PyYAML 6.0.5. Two fresh exports
  matched byte for byte across 172 files. The home page requested about
  795 kB of local resources, mostly the supplied PNG. Local timings do
  not predict public-network performance.
