# Edit Night shift on the desktop and the web

Use the [orchard journal](blog/app.py), a fictional public site. Add an
archive in the native editor. While a menu change is under review, correct a
story in the web editor. Both editors must keep the correction when the
native editor saves a fresh design.

## Try the handoff

Work in a disposable copy of the two-page journal with a
[matching native installation](../../docs/native.md). Start
`hug design --native app.py` from the copy. Open the entire file so
the site menu and the uses of `entry` are visible.

1. Open **about**. Under **Page**, choose **Add page to this file**.
   Enter **November notebook**, `archive` and `/archive`. Select **Public ·
   no provider**. Preview, read the access notes and Python diff, then
   acknowledge and save. Anyone who can reach the app can read the new page.
2. On **archive**, use **Page → Insert shared section** twice. Choose
   `entry` and enter the [two November stories](blog.md#add-the-archive)
   in order. Each review should show the new headline, date and story.
   Check that the diff adds only a call. The byline stays in `entry`.
3. Choose **Page → Site appearance**, **Classic blue** and **Spacious**.
   Add three links in order, **Journal** to `/`, **November** to `/archive`
   and **About** to `/about`. Check the destination and replace the
   suggested label each time. Review and save.
4. Change the second label to **Earlier notes** and open the review.
   Leave that review open. From another terminal in the same directory,
   start `hug design --web app.py`. Follow the [web corrections](blog.md#correct-one-story-and-redesign-the-journal)
   through the byline undo and redo. Stop before changing the theme.
5. Try to save the original native review. The editor should refuse the
   stale change and keep **Earlier notes** in the dialog. Copy that text
   before canceling. Wait for the native editor to reload the updated file.
   Check for four moths instead of three and two updated bylines.
6. Open a fresh site dialog. Reapply **Earlier notes**, choose **Serif**
   and **Compact**, and set `#175348`. Review the new diff before saving.
   Reopen **archive** in both editors. Check the menu, stories and credits.

## Run the installed exercise

Use the active environment with matching hug and hug studio wheels and Qt.
The offscreen driver (`7d29a570:designer/research/acceptance/native_blog.py`) also needs Playwright and its
[Chromium headless shell](../../benchmarks/browser.md). The
[browser helper](native_blog_web.py) can use a separate interpreter with
Playwright installed. In that case set `HUG_STUDIO_BROWSER_PYTHON` to the
absolute path of that interpreter. Both editors use the wheels installed
beside the Qt interpreter.

Run this from the repository root. The test uses temporary projects and
loopback listeners. It starts desktop and web runtimes for this trusted
example only.

```sh
export QT_QPA_PLATFORM=offscreen GUIBUILDER_BROWSER=chromium
python -IB designer/research/acceptance/native_blog.py -v
```

The driver replays reviewed diffs against the previous bytes and compares
saved files with the same expected sources as the [browser study](test_blog.py).
The Qt event loop continues while Chromium changes the file. A refused save
must preserve both the new source and the proposed label. Canceling discards
that local proposal. The test deliberately re-enters it after reload.

After the final byte comparison, the web worker serves the saved file with
`hug dev app.py`. The test requests all three pages and checks the escaped
headline, corrected story and byline counts. A separate `hug ui --native app.py`
launch runs the known final source plus a test-only lifespan function in
another temporary directory. This observer visits the three destinations
by keyboard, records visible text and the active link, and exits. It never
appears in the edited journal.

## Evidence and limits

The workflow passed on 25 December 2026 on Linux x86-64 with CPython 3.15.2,
Qt and PySide6 6.11.2, and protocol 25. Chromium 161.0.8219.4 ran through
Playwright 1.66.1 on CPython 3.12.16.

| Installed wheel | SHA-256 |
| --- | --- |
| hug 3.0.0a2 | `04df2dd4abf6f52b911f4b22c7c1095388c0092145f3e4e4e122e03d069b1f33` |
| hug-studio 0.1.0a1 | `ec51dc3e8c45ef90c985be5cf3235e63861edb4c915afce47cba1541f95c1626` |

An earlier build showed only `entry` when reviewing each insertion. The
recorded pair displayed all three arguments in both reviews. The reopened
Qt preview used plain text for `Moths & <moonlight>` and requested serif
headings. Platform font selection and colors can vary.

On the recorded pair, editing a section argument in place and changing
shared text across callers used the web editor. Native insertion and site
changes do not establish full feature parity. This scripted case covers
one local publication with synthetic content. It provides no human timing,
screen-reader results, distribution checks or public deployment evidence.
