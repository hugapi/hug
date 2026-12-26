# Nested application preferences across installed hosts

The [round-trip exercise](adaptive_roundtrip.py) uses a temporary delivery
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
