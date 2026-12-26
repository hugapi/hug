# Check keyboard focus in Chromium’s accessibility tree

A layer can look selected while the browser has lost keyboard focus.
To check both, the [installed tests](../../tests/test_accessibility_tree.py)
read Chromium’s accessibility tree and press the next key. They also
check the visible layer’s `aria-current` attribute in the document.

## Two failures found

1. Create a new page, add **Text** and use ↑ to select **Welcome**.
   Press Enter and rename it **Welcome back**. Return to Layers,
   focus **New text** and press Ctrl+Z. On the earlier build the
   heading changed back. Chromium reported no focused control, just
   the root web area. ↓ did nothing.
2. Start a project with two or more targets. In **Choose a function
   or page**, open the shipping calculator with Enter. The dialog
   disappeared and the document body received focus. The same issue
   affected a parameterized route with no editable layer.

When a preview arrives, the editor now checks whether focus is still
in Layers before replacing the buttons. If so, the selected button in
the new list receives focus. Moving to a search box while waiting keeps
focus there. The chooser sends focus to the target’s selected layer,
first repair control or visible source action. This second rule applies
to an explicit choice in the dialog.

## What the checks observed

| Task | Browser evidence |
| --- | --- |
| Open the project and create a draft | The modal dialogs expose their titles. Focus goes to **Search files and functions**, **Page heading** and then **Search components**. |
| Navigate and edit | **New text · text** has the description **2 of 2 in Column, level 2**. The inspector keeps focus while editing. The synthetic frame exposes the new level-one heading. |
| Review without saving | The access acknowledgment receives focus. **Save changes** is disabled until Space checks the box. Escape restores focus to the previous layer. |
| Undo and redo | Undo focuses the original heading. ↓ reaches the next layer. Redo restores the text and ↑ reaches the renamed heading. A separate case delays a real request and moves focus to search before the response. |
| Rename **Weight** at 320 × 720 | The chosen layer is in view. The synthetic textbox uses decimal input mode, exposes **Parcel weight in kilograms** and receives focus in Preview. The submit button stays disabled. Escape goes to **Design**. |
| Open a saved page after discarding a draft | Focus reaches the outer column. → selects its heading. |
| Open a read-only route or repair at 320 × 720 | **View Python location** is in view and retains focus after dismissal. After a recorded Python parameter changes, the first unresolved mapping is visible and has no preselected value. |
| Start in an empty folder at 320 × 720 | The start heading and actions are present. Enter on **New page** focuses its heading field. Escape returns to the visible button. The folder stays empty. |

## Repeat locally

Use the [paired installation](../../docs/runtime.md) with Playwright
and Chromium available. From the checkout root run the following.

```sh
"$CHECK/both/bin/python" -IB designer/tests/test_accessibility_tree.py -v
```

The tests use disposable projects and the installed editor on loopback.
They start headless Chromium with `--force-renderer-accessibility` and
read `Accessibility.getFullAXTree` for the editor and the preview
frame separately. They omit ignored nodes and exclude the root web
area when checking the active control. They do not store tree dumps.
The project includes a marker to reveal accidental Python imports.

The original Undo failure reproduced on editor `860d9eaf` with Hug
`0898ef1b`. The chooser failures reproduced with editor `39917bb3`
after the Undo correction. On 25 December 2026 all eight tree checks
passed on the following pair with CPython 3.12.16, Playwright 1.66.1
and Chromium 161.0.8219.4 on Linux x86-64.

| Installed wheel | SHA-256 |
| --- | --- |
| Hug 3.0.0a2 at `3b955b80` | `e313f69149aa1deb374da156e6d6feabb25769f9310566b628493802285b7953` |
| hug-studio 0.1.0a1 | `af842f749b52585c94d9c6be53e2699ced7ebca0164df4ac89783675d519a123` |

Six existing [editor checks](../../tests/test_editor.py) also passed
in Chromium, Firefox 162.0.1 and WebKit 27.2. They cover filtered
layer navigation, keyboard review and reset, moving a connected group,
a route that needs an address, an empty project and search after reload.
Only Chromium supplied accessibility-tree evidence.

## What still needs a screen reader

The host had Orca 51.2, AT-SPI 2.62.2, Speech Dispatcher 0.12.1 and
eSpeak NG 1.52.0 installed. This exercise left desktop settings alone
and started no reader. Actual spoken announcements, braille output
and human task completion remain unverified. In a separate assistive
technology session, check whether a listener can locate the active
layer after Undo, tell which setting needs repair, hear the full
review warning and return from the preview. Also check the
[running application](../../docs/checks.md#scope) with real validation
errors and asynchronous updates.

## Review and cancel

A [shipping regression](../../tests/test_editor.py) records the focus
events when opening Review. The first button is **Back to design** and
the keyboard-scrollable diff is the **Proposed changes** region.
The [request race check](../../tests/test_watch.py) holds a real review
request, cancels the dialog and opens the project picker. When the
earlier review returns, search retains focus and the typed query. The
picker offers no Save action and closing it restores the unsaved draft.
Both checks passed with the `4b45ca11` wheel in Chromium, Firefox and
WebKit on Linux. The new request race ran separately from the 284-test
suite. See the [Linux AT-SPI observations](assistive.md) for platform focus events.
These checks do not measure what a screen reader speaks.
