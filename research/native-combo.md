# A selected popup row can differ from the shipping choice

At 10 kg with International checked, the [express example](../examples/express/file.py)
returns **45.0** for standard and **53.0** for express. On stock
`QComboBox` and the original Hug native form, asking the accessible list to select
express returned true. Return still activated standard. Pressing Down
in the popup first made Return activate express.

The popup has both a selection and a current row. Return followed the
current row in these trials. The form correctly submitted the combo
box's committed value. Do not read a temporary popup selection at
submission time. Down followed by Escape can leave express selected
in the popup while the committed value is still standard.

## Before the change

Each case started with standard at index 0. We recorded selected rows,
`view().currentIndex()`, `activated(int)`, `currentIndex()` and the
accessible value. The quote column comes from submitting the installed
Hug form after each sequence.

| Popup action | Selected / current before final key | Final key | Activated | Quote |
| --- | --- | --- | --- | --- |
| Selection interface selects express | 1 / 0 | Return | 0 | 45.0 |
| Express item's Toggle action | 1 / 0 | Return | 0 | 45.0 |
| Select express, then list Set Focus | 1 / 0 | Return | 0 | 45.0 |
| Down | 1 / 1 | Return | 1 | 53.0 |
| Down | 1 / 1 | Escape | None | 45.0 |
| Down, Up | 0 / 0 | Return | 0 | 45.0 |

The combo advertised Show Menu and Press. The list offered Set Focus
and a selection interface. The items offered Toggle. No advertised action
committed the chosen row in these trials. Clearing the selection first
also failed. With the popup closed, Down, End or typing E each chose
express directly. The [keyboard shipping test](../tests/test_desktop_shipping.py)
covers Down and a separate submit.

## Reproduce the distinction on stock Qt

Run this in a disposable environment with PySide6. The events target
only the offscreen widgets inside this process.

```sh
QT_QPA_PLATFORM=offscreen python -IB - <<'PY'
from PySide6.QtCore import Qt
from PySide6.QtGui import QAccessible
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QComboBox

app = QApplication([])
QAccessible.setActive(True)
for action in ("select", "down"):
    box = QComboBox()
    box.addItems(["standard", "express"])
    box.show()
    app.processEvents()
    iface = QAccessible.queryAccessibleInterface(box)
    menu = iface.child(0)
    actions = iface.actionInterface()
    actions.doAction(actions.showMenuAction())
    app.processEvents()
    view = box.view()
    if action == "select":
        assert menu.selectionInterface().select(menu.child(1))
    else:
        QTest.keyClick(view, Qt.Key.Key_Down)
    selected = [i.row() for i in view.selectionModel().selectedIndexes()]
    current = view.currentIndex().row()
    activated = []
    box.activated.connect(activated.append)
    QTest.keyClick(view, Qt.Key.Key_Return)
    print(action, selected, current, activated, box.currentText())
    box.close()
PY
```

Expected output includes `select [1] 0 [0] standard` and
`down [1] 1 [1] express`.

## Aligning the popup cursor in Hug

Hug’s choice control (`7d29a570:python/hug/_desktop.py`) now listens for
`selectionChanged`. When the popup is visible and exactly one selected
row differs from the current row, Hug moves **the popup cursor** using
`model.setCurrentIndex(index, QItemSelectionModel.SelectionFlag.NoUpdate)`.
Qt still owns activation, cancellation and the committed value.
Both Select and Toggle then gave 53.0 after Return. Escape left the
quote at 45.0. Selection before the popup opened still gave 45.0.

The updated wheel matched stock Qt in 288 keyboard comparisons.
We tried 18 sequences across four starting states (unselected, first,
middle and last), two Qt versions and two styles. Cases covered closed
keyboard navigation, type-ahead, opening with F4, cancelling, reopening and
confirming. One consequential detail remains. Select, Escape, reopen,
Return now commits express on the second visit, just like Down, Escape,
reopen, Return. The unmodified accessibility sequence committed standard
on the second visit. A selection change alone does not identify its
source. Verify pointer hover, cancellation, reopening, spoken feedback and
native popup behavior with real assistive technology on supported platforms.

All observations used Linux x86-64, offscreen Qt, CPython 3.15.2 with
PySide6 6.11.2 and CPython 3.12.16 with PySide6 6.12.1. Both Fusion and
Qt's Windows style gave the same results. These observations use the
installed native plan for the unmodified synchronous function. They do
not establish how a screen reader or OS accessibility bridge behaves on
a real desktop. No external input was injected.

## Installed verification and construction cost

| Linux wheel | SHA-256 |
| --- | --- |
| desktop32, before | `a2cf83e9b31c50d49034edef9245b4c8263ae427b0a4ae473d5ae8e8c2c47369` |
| desktop34, after | `37ffa437deb774de2b5127ac87aa6386ed19df3c4e44113e5f229e7eb96cb076` |

Run the regressions (`7d29a570:tests/test_desktop_combo.py`) from the checkout
with the updated wheel and native extra installed.

```sh
python -IB -m unittest discover -s tests -p test_desktop_combo.py -v
```

All three tests passed on both Qt versions and both styles. The checks
exercise Select, Toggle and Down with Return or Escape, submit a separate
quote, verify a closed popup cannot commit, and compare common keyboard
paths to the platform control. A broader installed run covering the combo,
accessibility, controls, defaults, page, theme and shipping suites passed
38 tests on each version.

Does connecting to the selection model construct extra list views? On
both versions the previous Hug control already contained one
`QAbstractItemView` on construction. One hundred unshown choices with
three options each had 100 views on both wheels. The first batch's
increase in Linux resident memory was about 2.5 MiB before and 2.7 MiB
after. This includes allocator effects. Median wall time per batch in two
fresh processes per wheel, 15 batches each, ranged from 6.9 to 11.3 ms
before and 8.2 to 16.1 ms after. Shared-host variation limits attribution.
These measurements exclude painting and opening a menu. Deferring the
connection would still leave one view per control in this trial.
