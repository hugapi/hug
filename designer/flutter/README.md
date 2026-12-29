# hug studio on Flutter

The private Linux wheel includes the native window, the browser client
and the Rust editor. Install it alongside the matching hug core and
hug-flutter wheels in an isolated environment. A user's Python project
needs no Flutter SDK or generated Dart. The current beta may use an
earlier wheel. Check its revision before following this guide.

## Try both editors

1. In an empty folder run `hug design .`. Choose **New function**, give it
   a name and add inputs. Use **Choices** for text options. For optional
   notes select **str**, check **Optional input** and leave the default blank.
2. Review the proposed Python file, acknowledge the placeholder and save.
   Implement the function in your preferred editor. Refresh from disk.
   Studio flags a changed file and leaves an unsaved draft in place.
3. Change a label, hint, input order, title or result guidance.
   **Review changes** shows the exact sibling TOML diff. Saving requires
   confirmation. Undo after saving prepares a reversal for review.
4. Close the window. Run `hug design --web .` and open the private local
   link. Check the same label. Keep this address private and use Ctrl+C
   to stop the local host.
5. For a trusted, saved function choose **Run app**, then **Desktop** or
   **Browser**. Read the effect warning and confirm. **Stop app** cannot
   roll back actions. After closing studio the application still runs with
   `hug ui file.py:double` or `hug web file.py:double`
   using your file and function name.

## Read extension panels

If a canvas opens, choose **Close canvas** first.
From the project editor toolbar choose **Extension panels** or press F8.
Escape closes the dialog. Each opening reads installed documentation as
plain text. It does not execute a panel, import the project or submit work.
If a panel is unavailable, run `hug extensions check` in the same environment.
The library browser has no project panel access.

## Find out where a style comes from

Select a layer and open **Style sources** in each preview. The top line
for a property gives its current value. The next lines identify the
winning rule and the value you would get after resetting that rule.
Choose **Show all 3 text size sources** when there are three matches.
The count follows the layers that apply to this preview. If two
containers on the path share a name, look for their layer IDs beside
the name to tell them apart.

For example, a project can set text size to 110%, a module to 115% on
narrow screens and a page to 120% on narrow screens. The phone shows
120%, inherits 115% and lists 110% when expanded. The wide preview
shows just 110%. If the module changes to 125%, the page keeps 120%
until you reset its narrow text size. Reset only that property in
**Page styles** to keep the other page choices intact.

## Try an ordinary Python function

For `def greeting(name): return f"Hello {name}!"`, explicitly choose
`hug design file.py:greeting`. Studio describes the provisional text
input. Try `007` in the separate app to check the leading zeroes.

## Projects and pages

Use **Project** to explore a folder, inspect registrations, adjust the
generated layout and organize functions. Large folders initially browse
one module at a time. Choosing full project editing can require a scan.
Use `hug design calendar` to explore a library. Static discovery is inert.
Inspecting a live signature requires a separate trust decision.

**New page** can combine forms and tables. Drag a verified function or
choose its role with the keyboard. Select columns and success events,
check provider and data exposure, and review Python before saving.
The [fictional exercise](../research/acceptance/offline-log.md) explains
persistence and correction. These remain the author's Python decisions.
An interrupted save blocks editing. Back up the folder including hidden
files, reconcile it against trusted history and follow the recovery steps
before refreshing. No automatic replay occurs.

**Examples** loads a selected case without executing it. An expected
result is simulated. Authorized tests run one saved assertion and can
have effects. Use disposable data. Actual results require a separate
disclosure choice. New regressions reuse inputs and leave the expected
answer to the author. Review the exact companion file before saving.

## Boundaries

Desktop uses child pipes. Browser access uses loopback, a private fragment
and origin checks. Both hosts use the same Rust session, Flutter controls,
bundled fonts and local assets. App previews stay inert and unbranded.
The studio icon and web favicon use the supplied koala PNG.

Managed Flutter runs support ordinary functions and public root pages.
The [packaged trial](../research/acceptance/flutter-studio.md) predates
module and library Run. Those require a matching launcher with project
and library review support. Choose the visible module or a specific
library function, check its origin, types and effects, then confirm a
single launch. Use App status to stop it after changing the selection.
Unsupported registrations, controls and opaque Python require review
outside that flow. Page previews
show layout and site facts without fetching data. Page reversal covers the
last supported operation in this editing session. Keep version history.
The standalone Linux wheel is independent of Qt. The original distribution
and its tests remain available during the migration under
[HOPE 330](https://github.com/hugapi/HOPE/blob/91f2d53359981499ec94f373adb420fbaa75c125/all/HOPE-330--Flutter-Application-Rendering.md).

## Build and verify privately

From a clean committed checkout in designer/, with cached SDK, fonts,
offline Pub dependencies, Rust dependencies and Python build tools, choose
new output directories. Use the same revision for the clients and wheel.

```sh
python3 -IB flutter/build.py --controls ../flutter/lib/controls.dart --out "$BUNDLE"
python3 -B tools/flutter_wheel.py HEAD "$BUNDLE" "$WHEELS"
"$PAIR_PYTHON" -IB flutter/test_web_host.py
"$PAIR_PYTHON" -IB flutter/test_page_host.py
"$PAIR_PYTHON" -IB flutter/test_installed_run.py
python3 -IB flutter/rehearse.py "$TEST_LAUNCHER" --app-launcher "$APP_LAUNCHER"
```

Install all three matching wheels into a disposable environment before
the last four checks. TEST_LAUNCHER runs the supplied command using
that environment. APP_LAUNCHER must point to a separate environment with
only hug and hug-flutter installed. The extra board rehearsal verifies a
reviewed page, stale refusal, undo and an independent app restart. The rehearsal needs Chromium and Playwright. A narrow
browser is not evidence of phone support. Other desktop platforms,
phone installations, complete accessibility coverage and distribution
licensing require separate verification.
