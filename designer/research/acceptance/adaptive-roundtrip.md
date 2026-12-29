# Nested application preferences across installed hosts

The round-trip exercise (`7d29a570:designer/research/acceptance/adaptive_roundtrip.py`) uses a temporary delivery
project. Both `delivery/north/tools.py` and `delivery/south/tools.py` define
`sum` and `calculate_shipping`. South re-exports its own sum and also
contains a function with an unsupported input. Each module records its
own imports. North records each handler call.

## Observed behavior

* The installed studio service distinguished both sets of names by path.
  It rejected an unknown scope, the unsupported function, a southern target
  in a northern scope and a write from a file-only session. Static reviews,
  saves, reopening and resets left both import markers absent.
* A project order pinned the two shipping functions separately. The
  northern package put delivery time first and chose a stack. North's
  module put the sum first and chose a sidebar. Studio reported all three
  order sources and the module as the source of the layout.
* Changing the southern implementation between review and save produced
  HTTP 409. The proposed module preference did not reach disk. A refreshed
  review succeeded. Undo and redo restored the exact earlier and later
  TOML bytes. The external edit, original northern source, field settings,
  unrelated TOML table and initial CRLF comment survived.
* The native and browser applications showed Parcel total, Delivery time
  and Parcel cost in the saved sidebar. After the module reset they showed
  Delivery time, Parcel cost and Parcel total in the inherited stack.
  Resetting the package exposed the project grid in studio. Resetting the
  project restored the initial automatic layout and order.
* Each trusted application run logged one northern import, one sum and two
  shipping calls. The sum stayed at 20 while shipping changed from 12.5
  to 45.0. The browser also narrowed from 1,100 to 360 CSS pixels. South
  never imported. The browser form accessible names followed the submit
  captions `Sum` and `Quote`. The headings and navigation used the authored
  titles `Parcel total` and `Parcel cost`.

## Runs and limits

Linux x86-64, CPython 3.12.16, Qt 6.12.1 offscreen, Playwright 1.66.1.
Studio used the installed Python launcher from `f7d7d941` with the
`scope28` development executable in a private copy. The executable SHA-256
was `a49fde9a2a4f80973cdd3b51e8bfa8fd5b51396edf78b2bd2ab57fcf370355c3`.
The studio checks called its loopback API. They do not cover the editor
widgets or a packaged release pair.

| hug wheel | Explicit module | Multiple-module project |
| --- | --- | --- |
| `99cdd247` | Qt, Chromium, Firefox and WebKit passed | Both application CLIs listed qualified names and exited with status 2 without importing code. |
| `desktop124` development build | Qt, Chromium, Firefox and WebKit passed | Both pickers navigated both packages, identified the southern re-export and opened only North after explicit trust. |

The two hug wheel SHA-256 digests, in table order, were
`d5a82a1b50dcdf055d51934c66c8f5b25aa005b9c303ce9bb67ab29c9d14c654` and
`1b4bc56bc2d00fe8cf335ef5e5ce48b67f13eb6a8ad99bdb7de14eed7406ea0b`.
Nine runs covered the three supported launch paths across the three browser
engines. Each run exercised both native and browser applications with the
two saved arrangements. The native picker check instantiates the installed
project widget and drives its reviewed CLI child. The browser picker starts
`hug web --no-open .` and follows its new-tab confirmation. This exercise
covers one deliberately selected module at a time.

## Repeat

From `designer/`, use an environment with matching hug and hug studio,
Qt and Playwright with its local engines. For a separate Playwright
installation, set `HUG_STUDIO_BROWSER_PYTHON` to that interpreter. The
script uses only disposable project copies. Run the second command inside
the loop only with a build that includes both project pickers.

```sh
for engine in chromium firefox webkit; do
    export GUIBUILDER_BROWSER="$engine"
    python -IB research/acceptance/adaptive_roundtrip.py -v
    python -IB research/acceptance/adaptive_roundtrip.py -v --picker
done
```

## Installed Linux pair

A separate run used protocol 28 wheels built from source archives on
Linux x86-64 with Python 3.12 and Qt 6.12.1 offscreen.

| Component | Revision | Wheel SHA-256 |
| --- | --- | --- |
| hug | `ab02a697` | `3fe942379b03c4acff06959c92cd423eb29ba45c958c14b488eda09b317e9131` |
| hug studio | `7ff84c12` | `5abccbe1fccced301d870738d6491a390755f60324c45b323496944ebc8c5bb6` |

The installed pair passed the picker exercise with Chromium, Firefox and
WebKit. Separate suites passed 16 studio checks per engine, 18 native
studio checks, 15 adaptive service checks, 13 session checks and four
native app checks. Offline installation and removal succeeded with 246
checks passing and nine skipped. These suites overlap. The run did not
use a physical display or a human screen reader.

## Groups, visibility and keyboard navigation

The installed Linux pair hug `a6d4cb4c` and hug studio `f5ca0a21`
used source-archive wheels with SHA-256 digests
`253a24f5a5cd0a0ba1da69d2356d3f4747a7c786d6f73b099a37a680505d7cb5`
and `c9729b0e211469dc4c20977a3a74015c1e04620b5efa8d1fdacc5bab51480321`.

The grouped picker case saved Sum under Billing, left shipping in
Other tools and hid Delivery time. A new editor retained all three
settings entries and showed two forms. After studio closed, each app
picker opened the northern module. Native End and Home traversed the
groups and retained the sum of 20 after two shipping submissions.
Chromium, Firefox and WebKit retained the same results after narrowing.
The first native development candidate had stopped at the first
heading on Home. That failed case remains in the exercise.

Separate suites passed 16 adaptive service checks, seven organization
checks, 26 Qt editor checks, 13 session checks, 12 Qt app checks and
103 Chromium editor checks. Offline installation and removal succeeded
with 254 checks passing and nine skipped. The adaptive browser suite
passed 21 checks each on Chromium and WebKit. Firefox initially missed
Space on the last preview in a 60-form grid. A repeat passed all 21.
Forcing a scroll between keydown and keyup reproduced the problem
reliably, so the repeat alone was insufficient to clear that failure.
The follow-up test holds Space across a scroll back to the first card
and verifies the focused field survives until release.

### Held Space and the matched update

Studio `f4e5be00` keeps a card mounted while its iframe owns focus.
The previous check relied on the parent matching `:focus-within`,
which Firefox could report as false. The forced scroll test passed ten
consecutive times on Firefox. All 21 adaptive tests passed in each of
Chromium, Firefox and WebKit. The three engines also passed both nested
picker cases with native Qt offscreen. The 103 Chromium editor tests,
26 Qt studio tests, 13 session tests, 23 service tests and 12 native
application tests passed.

The studio wheel used the shared Rust sources from `f79f4743`. The
matching core update `2ee3b782` also changes CLI and Python code. The
installer rejected the earlier checkout's Python payload comparison.
Running it on the combined source tree `5700c0aa` passed 254 checks
and skipped nine, including successful removal and reinstallation.
The installed pair used these Linux x86-64 SHA-256 digests.

| Component | SHA-256 |
| --- | --- |
| hug | `e26eaf51f6d8792a60552edde3448b45a2924a6561250a568b431ff0773679f0` |
| hug studio | `c7b94e2087a9066d6a03d3bb2661326e54d230647289daeb15c17a9070edf068` |

### Large project navigation

The Linux x86-64 pair used core `2ee3b782` from the preceding table and
studio `ec223895` (wheel SHA-256
`58f84808f49f178d1e15d7de3e613a7384761a2a632bc0a461ec852d85025ba1`).
With more than 256 Python files the first view reads one level at a time.
[Service checks](../../tests/test_project_browse_runtime.py) exercised the
threshold, aliases, excluded paths, pending recovery and retry after a
syntax error. [Discovery measurements](../../benchmarks/adaptive_discovery.md)
report response sizes and timing separately from rendering.

The installed pair passed six browsing service checks and 12 Qt tree
checks. Each of Chromium, Firefox and WebKit passed 27 adaptive checks
and both mixed picker exercises. The Chromium editor suite passed 103
checks. The offline installation run passed 260 checks and skipped nine.
The mixed trials used Qt offscreen. These results cover automated
interaction and cannot establish human task times or screen-reader use.

### Registration filters and layout explanations

The Linux release builds for studio `d130b9e6` and hug `dc3e680c` passed
30 adaptive checks and both mixed picker exercises per browser in Chromium,
Firefox and WebKit. The first run had two failed service checks and one
failed picker exercise. Their exact origin comparisons lacked the new
layout explanation. We added the expected text for each inherited setting
and reran on the same wheels. Offline installation then passed 265 checks
with nine skips and successful removal. Qt offscreen passed 27 overview
checks and 16 folder checks. Chromium passed 103 general editor checks.

The directory review and launch checks now reject a protected page added
in another module without a rescan. An explicit file stays in its own scope.
[Review measurements](../../benchmarks/adaptive_discovery.md#recheck-authored-pages-at-run-review)
cover the additional directory read separately. These checks do not lock
external editors or establish the behavior of imports at execution time.

| Component | Linux x86-64 wheel SHA-256 |
| --- | --- |
| hug | `cad80a26815d87a468c6973678519f0076f45a0e673118c1799da0c5f1ffaae8` |
| hug studio | `34632aa76df9b38ad81358c1cc811fb92cbb419f3d275ef9770c19a48236df69` |
