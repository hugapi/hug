# Review a shipping label change through Linux AT-SPI

On 25 December 2026 two fresh Chrome profiles completed a keyboard
edit in the installed hug studio. **All four openings of Review changes
sent a single focus event to Back to design.** In both profiles
Shift+Tab reached a landmark named **Proposed changes**. The diff
lines remained readable as separate text.

This automated check used Linux’s accessibility interface, AT-SPI.
It complements the [browser tree checks](accessibility.md). No person
or screen reader took part. Speech, braille, reading order in a reader’s
browse mode and human task completion remain unverified.

## What changed in review

| AT-SPI observation | Earlier editor `e5265e00` | Revised editor `4b45ca11` |
| --- | --- | --- |
| Focus gained when Ctrl+S opens review | **Close**, then **Back to design** | **Back to design** |
| Diff before focus | Section with an empty name | Landmark named **Proposed changes** |
| Diff after Shift+Tab | Section named with the entire patch, including the hunk header | Landmark still named **Proposed changes** |

An initial comparison stopped because it expected the earlier section’s
name to stay empty. A repeat logged its actual name on focus and completed
the full sequence. Each revised run checked the focused name against
the one read before moving focus.

## Keyboard sequence and observed state

Start with a disposable copy of [the shipping calculator](../../../examples/shipping/file.py)
named `file.py`. Append a blank line and `open("imported", "w").close()`
as an import marker. Run `hug design calculate_shipping --no-open`
from that directory with the [installed pair](../../docs/runtime.md).
The [test launcher](../../tests/test_runtime.py) checks the loopback
address. Keep its session link private.

1. From the focused document press Tab seven times. Focus passes
   **Skip to properties**, **Choose a function or page**, **New page**,
   **Search layers**, **Calculate Shipping · Form** and **Result** to
   reach the **Weight** button. ↓ goes to **International**, ↑ returns
   to **Weight** and Enter focuses the **Label** entry.
2. Select all and type `parcel mass`. The Layers button and required
   editable spin button in **Synthetic form preview** both acquire
   that name. **Calculate Shipping** stays disabled. The status bar
   has `live=polite` and changes from **Up to date** to **Unsaved changes**.
   Ctrl+Z restores **Weight**. Ctrl+Shift+Z restores the edit.
   Both leave focus in **Label**.
3. Press Ctrl+S. The **Review changes** dialog reports a modal state.
   The underlying entries disappear from the web accessibility tree.
   The dialog contains a **file.hug.toml** heading, a notice that Python
   stays untouched and the lines `+[calculate_shipping.fields.weight]`
   and `+label = "parcel mass"`. Use Shift+Tab to reach the diff,
   Tab to return to **Back to design** and Escape to cancel. **Label**
   regains focus. Only the unchanged Python file exists.
4. Press Ctrl+S again, Tab to **Save changes**, then Enter. Focus
   returns to the **parcel mass** layer. The status reads **Saved**.
   Ctrl+R reloads the new name and **Up to date**. The only new file
   is `file.hug.toml`. Parsing it yields just the one label override.
   The Python bytes are unchanged and the import marker is absent.

## How to check the platform events

Use a disposable graphical session with its own display, D-Bus, home,
runtime directory, project and browser profile. These runs used
Bubblewrap with independent network, process and IPC namespaces,
loopback alone, a virtual KWin display and Xwayland with TCP disabled.
No desktop sockets or audio devices were shared. Chrome ran muted
in an application window with `--force-renderer-accessibility`.
XTEST supplied the keys. There was no browser debugging connection.

Start the AT-SPI bus on that private session with
`ATSPI_DBUS_IMPLEMENTATION=dbus-daemon` and `GSETTINGS_BACKEND=memory`.
Set `org.a11y.Status.IsEnabled` there. Before opening Chrome, register
an AT-SPI listener for `object:state-changed:focused`. Record the
role and name of Chrome events with a true first detail. After each
key, process pending GLib events and compare the focused object under
Chrome’s `document web` with the event stream. Read control states,
the entry text and the diff’s static text children directly over AT-SPI.

**Activation limit.** With the same private bus and listener but without
the Chrome flag, the revised build’s control run found Chrome and no
`document web` within about 6.4 seconds. That run could not exercise
the keys. This leaves automatic activation with a real reader open.

Fedora 45 x86-64 ran Chrome 159.0.8154.58, AT-SPI 2.62.2 and PyGObject
3.58.1. Each pair used a separate CPython 3.12.16 environment with
offline wheel installation.

| Wheel | SHA-256 |
| --- | --- |
| Hug 3.0.0a2 for both editors | `59aa84b6978eb5810191cdbce23e96854e75f23a638fdea37955fd8902d30dfe` |
| hug-studio 0.1.0a1 at `e5265e00` | `68799e0d1a40a701c9d97b478914c1eed4eefc79e9a64286c031b1ab61215e4d` |
| hug-studio 0.1.0a1 at `4b45ca11` | `5448f926a7906bdbb8a0253c9e01e319fd9f1ca01779e90af76db9350ec16cd0` |

## Native editor and shipping app on Wayland

On 25 December 2026 the [native editor](../../docs/native.md) and a separate
copy of the shipping calculator ran in private Wayland sessions. A Python
AT-SPI client called their exposed actions directly. This exercised the
installed launchers without a browser, keyboard injection or an in-process
test hook. No speech engine, braille display or human participant was involved.

### Reproduce the platform check

Use the same private network, session bus and accessibility bus as above.
Give each process its own temporary session and project. Use virtual KWin
at 1520 × 1080 with `QT_QPA_PLATFORM=wayland` and no X display. Set
`HUG_PYTHON` to the paired interpreter and `BROWSER` to a command that
exits unsuccessfully. We used CPython 3.15.2 with system PySide6 6.11.2.
No desktop settings or existing project files were used.

1. Subscribe to `object:state-changed:focused` before launch. For the
   calculator also collect `object:announcement`. Inspect the active
   application with the AT-SPI desktop interface. Check roles, names,
   descriptions and states after each action.
2. Invoke enabled widget actions by name with `Atspi.Action.do_action`.
   Use `Atspi.EditableText.set_text_contents` to replace input and
   `Atspi.Text.get_text` to read the diff and results. Wait for the
   event loop between actions. Compare focused states with focus events.
3. Check the temporary project and repeat in a fresh session for each
   case. TCP listener counts in the private network namespace were zero
   at the start and finish of the shipping and editor workflows. These
   snapshots do not exclude a transient listener.

### Review and save

Run `hug design --native file.py:calculate_shipping` with the same marked
copy as the browser study. The preview’s **Calculate Shipping** button
was disabled and had no actions. Qt exposed the selectable handles as
check boxes. **Press** on the submit handle selected it without submitting.
**Press** on **Weight** returned to the field. **SetFocus** reached the
editable **Label** text. Replacing it with `parcel mass` changed both the
checked handle and disabled preview field. The status became **Unsaved
changes**.

An earlier wheel (`696d7cf4`) displayed the replacement in the editor
while the draft stayed unchanged. Listening to `textChanged` in place of
`textEdited` fixed this input path. Wheel `8fbca8ed` saved the change,
but canceling review returned to **Search layers**.

With `11daf1c9` the following sequence passed on both framework builds.

| Action | Observed through AT-SPI |
| --- | --- |
| **Review changes** | The dialog focused **Back to design**. **SetFocus** reached the read-only text **Proposed changes** with the two added lines shown above. |
| **Back to design** | The focus event and focused state returned to **Label**. The draft remained unsaved and the companion was absent. |
| **Undo**, **Redo** | The current layer changed to **Weight** and back to **parcel mass**. The status alternated between **Up to date** and **Unsaved changes**. |
| Review again and **Save changes** | The same diff appeared. Focus moved to the **Layers** tree with **parcel mass** selected. The status read **Saved**. |
| **Reload**, then **Close** | The new label remained, the status read **Up to date**, and the launcher exited with status zero. |

The file check found only the original Python bytes and the one parsed
label override. The import marker was absent. The platform also exposed
the tree’s current cell as focused while focus events went to other
controls. **Review changes** had a dialog role without the modal state
on this bridge. These observations limit conclusions about focus tracking
in a reader. The offscreen canvas tests (`7d29a570:designer/tests/qt_canvas.py`) cover
pointer and keyboard behavior separately.

### Calculate, correct and retry

Run `hug ui --native calculate_shipping` in a fresh copy of the unmodified
[shipping example](../../../examples/shipping/file.py). Focus started on
**Weight**. On the first framework wheel (`197692da`) no application
control reported focus after success or a handler exception. The updated
framework (`2d55e739`) exposed these focus targets and announcement events.

| Enter or change, then press **Calculate Shipping** | Focus and data | AT-SPI announcement |
| --- | --- | --- |
| `bad` | **Weight** retained the text with the description “weight must be a finite number.” Result was hidden. | Check your submission. |
| Correct to `10` | **Result** contained read-only `12.5`. The field description returned to “Required.” | Done. |
| Toggle **International** | **Result** contained read-only `45.0`. | Done. |
| Clear **Weight** | **Weight** had the description “weight is required.” Result was empty and hidden. | Check your submission. |
| Submit `10` to the separate failing fixture | The **Calculate Shipping** button regained focus. Result was empty and hidden. | Check the outcome before submitting again. |

The [failing fixture](../../../tests/test_desktop_shipping.py) records each
handler invocation and raises an exception. In its disposable copy `bad`
created no call log. The corrected `10` produced exactly one line,
`10.0`. The exception’s private marker was absent from widget names and
descriptions. The announcements were AT-SPI events, with no audio output.

**Open issue with direct selection.** In a separate
[express calculator](../../../examples/express/file.py) run with the
authored labels from the fixture, standard quotes were `12.5` and `45.0`.
After opening **Speed**, the list item’s **Toggle** on the first framework
or `Selection.select_child` on the updated framework reported **express**
as selected. The combo still reported **standard** and submitting returned
`45.0`. These actions did not demonstrate committing the choice. Keep this
distinct from the [Qt keyboard test](../../../tests/test_desktop_shipping.py),
which uses the Down key and checks for `53.0`.

### Native wheels

All used protocol 24 and offline installations. The earlier editor builds
used the first framework. The final editor check ran on each framework.

| Wheel | SHA-256 |
| --- | --- |
| hug 3.0.0a2, first | `197692dadc4492ad76299b8639364cd78e790de6566ce890530e24bf6b09d427` |
| hug 3.0.0a2, updated | `2d55e739d82e9827498b01a612ed82f835f72064c799021f898a3a6eca7ac858` |
| hug-studio 0.1.0a1, initial | `696d7cf405a2fd48b4462cd760fa09d534b63f00fd84351bb49955f1375ee267` |
| hug-studio 0.1.0a1, text input fix | `8fbca8ed3bb3604d72fa02e4ea35626bbb18f8ce90fde772fbbeb6c239dcae71` |
| hug-studio 0.1.0a1, focus fix | `11daf1c9a7cd179366bfc4032a3add038fbf6f8566e6e4bbd6c8308e0e9419b1` |
