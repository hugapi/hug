# hug everything.

For the local alpha use the matching 3.0.0a3 wheel with sites, browser and MCP extras. Build the static tree with the commands below, then follow [film assembly](film/README.md) for both cuts and offline playback. The phone review models an experimental rebuilt Python APK. The home slider is a separate custom surface. Earlier captures below describe their own revisions.

The site is a conventional Hug application. The installed wheel contributes
its manual. The public tree needs a static file server and no internet
connection. Nothing in the browser invokes a Python server. Only build trusted
sources. The local origin defaults to example.invalid in discovery metadata.
No production origin or hosting configuration is set.

## Reproduce locally

For the human-first campaign, use the [pinned runtime and campaign steps](#ribbon-world-campaign).
The build below documents the earlier standalone site baseline.

### Original site baseline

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
wheel=$(echo target/site-wheel/hug-*.whl)
python -m pip install "${wheel}[sites,mcp,browser]"
hug build website --static --plan
hug build website --static --output target/public
python -m http.server --bind 127.0.0.1 --directory target/public 8843
```

Open http://127.0.0.1:8843/ and try /?view=phone&kg=9 or /es/?view=mcp&kg=8.
Only the sites extra is needed to export. For offline installation supply a
complete local wheelhouse and use --no-index. Install the Chromium revision
matching Playwright if needed with `python -m playwright install chromium`.

The page opens on eight straight ribbons with the koala hidden behind them.
It wrestles them for about four seconds until they are wound around its
body, then they open into the interface labels. Clicking the koala replays
the match. Reduced motion shows the finished picture at once. assets/ribbons.js draws them with one WebGL2 program
and no library. Their path is a spline measured from the page, so each
ribbon meets its label at every width. Running the function sends light down
its ribbon. Choosing an interface floods the demo with its color. Drawing
stops offscreen. Without WebGL2 or JavaScript, CSS supplies flat stripes
and the artwork and demo remain.
Pause ribbons stops the motion. Reduced motion disables them by default.

The other pages use assets/silk.js, a second small WebGL2 program. Each page
names a figure on its canvas, and the figure is a list of points measured
from the page. The ribbon draws itself, settles and stops drawing until the
pointer stirs it. The home page uses the same silk to carry the parcel from
the function to the chosen interface. Without WebGL2 the words, numbers and
controls remain.

Every page is one of the eight stripes from the home page, widened:

- /start: loops that widen, then a band that widens with each step
- /showcase: a tied picture, then screenshots that peel back to their source
- /stdlib: a square root sign, then expressions with inputs you can change
- /mcp: a question mark, then the recorded exchange as two voices
- /phone: the outline of a phone around a working copy of the slider
- /extend: a blank eighth ribbon that takes the name you type
- /migration: strands that change sides one at a time
- /handbook: a ribbon wound around the search field
- /roadmap: a tight weave with loose ends for unfinished work
- /built: ribbons that turn to wire below a button that reads the recordings

The generated /manual and /search.html pages keep the look Hug gives them.
Hug 3.0.0a2 has no theme setting for either, so the site cannot restyle them
without changing the framework. The menu's search opens /handbook instead.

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
temporary loopback origin. Screenshots go to target/embrace-proof.
The last two commands regenerate tracked recordings and gallery assets.
Review their diffs and rebuild after intentional changes. Screenshot pixels
can vary across hosts. The recorded examples are inputs to the static build,
so an export does not need Flutter, Playwright or an MCP server.

The optional paired-client check requires the matching hug-flutter wheel.
Follow extensions/flutter/README.md to build it in isolation and scan both
archives before installing. With that wheel and Playwright installed, run
`python website/check_flutter.py` to exercise all 20 weights in the real
Flutter web form and refresh the screenshot on /built. The helper starts
its own loopback session and keeps the private launch URL out of the site.

## Design and evidence

- The home page opens up the supplied blue banner. lettering.png is cut from
  everything.png and the koala is the original transparent logo. The full
  banner stays in the assets. Interface
  controls pair names, icons and colors. A dashed orange link opens the
  extension workshop. Red Hat Display, Text and Mono are local files. Their
  OFL notices are in the stylesheet and FONT-LICENSE.
- The playground accepts whole kilograms from 1 through 20. That is a
  recording limit. Python accepts floats. CLI, HTTP and MCP results were
  captured from the installed build. Desktop, Web and TUI simulate controls
  and replay CLI values. All 20 values were also checked in the Flutter web
  form and a pseudo-terminal. The actual Linux desktop form returned 5.0
  for 4 kg on a private virtual display. The Android example uses a separate, bounded
  integer calculation in cents. Both the browser trial and the unsigned
  x86-64 Flutter APK built locally. No signing, device installation, physical
  phone, iOS or store testing was done.
- The extension workshop uses the public hooks from tools/check_protocol.py.
  Its copied scaffold built a wheel and sdist. Both passed the extension
  boundary scan. The installed wheel returned QUOTE 5.00 and refused an
  unknown operation, negative weight and unregistered function. Discovery
  works before explicit project enablement. Invocation requires enablement.
- All 37 accepted HOPE links use 3f176a0e14584ae7a685a4b2f5ccaa265b9ffac1,
  the tracked first-class-tui revision. The documents matched the read-only
  sibling checkout at 2ae7dcdc3ec5dca382e55a27a27082f69788fae1 byte for byte.
  The 12 local drafts have offline summaries. Full proposals require network
  access. Supply a real --base-url before any future publication.
- /handbook searches the wheel's own index and the site's pages. It offers two bounded JavaScript
  examples. Their Python and command outputs are checked against the installed
  wheel. /manual and /search.html remain available directly.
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
  matched byte for byte across 181 files. The home page requested about
  330 kB of local resources and the other pages 230 to 345 kB, uncompressed. Local timings do
  not predict public-network performance.

## Ribbon World campaign

For historical reproduction only, the earlier campaign used the runtime from
`938e8843d531c468c4a6306d5add1b20e47f8cd2`. The local Linux abi3 wheel
SHA-256 is `0cb12631bded6b5569e689675195d6f3f50d83136859e621b0076d1f7a368910`.
The site branch started at `20e7dac9c17adfaba1eb3404a0d38e77d9b1c56b`.
Do not substitute the runtime sources on this experiment branch.
Use a fresh environment with that wheel and its sites, browser and mcp extras.
Keep the matching executable on PATH. See [film production](film/README.md)
for additional pins, rendering, media assembly, playback and local preview.

The home calculator passes the last valid whole weight and selected view to
/change or /es/change. Choose an independent proposal, predict, inspect,
approve a local preview or decline, then undo or reset. Reset restores the
first proposal and leaves weight and view intact. A shared URL records
decisions and switches. The review never authorizes a purchase. It uses no
submitted code, backend, external API, live agent or analytics. The recorded
agent proposal is scripted. Python itself is not limited to 1–20. A refusal
above 15 kg deliberately demonstrates a response type change.

    python website/record_changes.py
    hug build website --static --output target/public
    python website/check_examples.py
    python website/check_campaign.py target/public target/campaign-proof
    python website/verify.py

Use fresh output paths. [The study](../ai/ribbon/README.md) is independent
of the polished example. Recompute with python ai/ribbon/report.py
ai/ribbon/runs.jsonl before exporting updated evidence. This writes escaped
template fragments so the static site can serve /records without reading
arbitrary files from a page handler or adding unapproved asset types.
The [draft amendment](../../HOPE/drafts/HOPE-9999--Human-First-AI-Assisted-Development.md)
is at HOPE 19b84c2f70fe2d5091eead1f886febd7f9ff8b90. No accepted proposal
or framework release changed.
