# Keyboard review of the private issue tracker

The [browser inbox](../examples/issues/tracker.py) reuses the issue example's
bearer provider and account-scoped operations. It lets each user open and
list issues. The table shows title, status and revision. The form discards
the returned issue record, keeping the generated ID out of the result.
The [two-window trial](../examples/issues/README.md#try-the-private-inbox-with-a-keyboard)
uses fresh accounts. Status edits and explicit revocation remain in the
separate JSON example. Data lasts for one worker.

## A lost keyboard position

In Chromium, open an issue and tab from Title through Open issue and the
scrollable rows to Refresh. Remove the bearer header and press Enter.
Before the change, the 403 response removed the rows and the focused link.
The replacement notice had no focus. A background denial could also remove
rows silently while the user worked elsewhere.

The enhanced reader now focuses the replacement paragraph if it removed
the active control. Shift+Tab returns to Open issue. When focus is elsewhere,
a read denial uses the existing polite status to name the unavailable table.
A failed form already provides its own feedback. Removing one or several
tables in that path adds no extra status. This is a change to the shared
browser behavior. Authorization still runs on the server.

## Reproduction

Use an installed wheel built from the same source and the
[browser test environment](../browser_tests/README.md). Set
`HUG_AXE_JS` to a trusted local copy of axe-core 4.10.3 to include scans.

```sh
hug check examples/issues/tracker.py --strict
for engine in chromium firefox webkit
do
    for suite in 'test_tracker*.py' test_revocation.py test_accessibility.py
    do
        HUG_BROWSER="$engine" python -IB -m unittest discover -s browser_tests -p "$suite" -v
    done
done
python -IB -m unittest discover -s tests -p test_issues.py -v
```

The local run used Linux, Python 3.12, an isolated Hug 3.0.0a2 wheel and
Playwright 1.66.1. The original 13 checks in these browser suites passed on each of
Chromium headless shell 1260, Firefox 1589 and WebKit 2413 (Playwright
build numbers). A subsequent [delayed denial check](cross-engine.md)
passed on all three as well. All seven JSON tests passed separately. WebKit used
isolated Ubuntu 24.04 runtime libraries. The tracker regression failed at
the unfocused notice on Chromium before the change.

The keyboard tests used a 320 CSS pixel viewport.

- Ada used enhanced navigation and Lin used native forms. Each submitted
  whitespace, followed a keyboard-accessible error link, corrected the
  title, and saw one private row and an empty, focused title field.
  A fresh Ada page still omitted Lin's issue.
- A guest got HTTP 403 with no form. Dropping the bearer header before
  a POST left the draft in place, focused the failure feedback and removed
  old rows. A fresh authenticated read showed no new issue.
- Dropping the header before a keyboard refresh removed the private row
  and preserved keyboard position. The separate revocation fixture checked
  denial during polling and after a write, including stopping future polls.
- Axe reported no violations on the enhanced tracker validation, success,
  denied-read and denied-write states. Page width stayed within the viewport.
- The standalone launcher ran headlessly with three copied files outside
  the checkout. Ada wrote an issue and Lin still saw an empty list. The
  tests also checked missing browser diagnostics, server cleanup after a
  failure, and refusal to forward credentials to another origin or
  follow a cross-origin redirect.

These checks do not establish speech output, actual zoom behavior,
interoperability with every browser, or usability with real participants.
Repeat the hands-on trial with a screen reader and with browser zoom.
Check that losing access is announced once and that a background refresh
leaves the editing caret in place. The example supplies no production
login or session management.
