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
