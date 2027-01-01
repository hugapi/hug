# Read after a component action

A normal component view already redraws after each submission or button press.
Use that for cheap state like a score. Traditional pages already connect
one or several form successes to multiple tables, with filters, cursors,
invalidation and optional peer notices. Keep those pages for semantic HTML
forms, guarded routes and tabular data.

Use a linked display when a particular success should request public text.
For example, the [bakery counter](../examples/order_counter/app.py) reads
its total and its three latest orders only after placing an order or
requesting Refresh. It uses an ordinary scalar form and local SQLite.
From a disposable copy of that directory try these commands separately.

```sh
hug ui app.py --page /
hug web app.py --page / --no-open
hug tui --page / app.py
```

In a new directory enter 3 and choose Place order. Expect Total bags: 3
and Latest orders: 3. In the terminal press Enter, 3, Enter, Enter.
Refresh or F5 reads again. Other windows see changes on their next read.
The file is shared by everyone using that copy. Keep this example local.

Previously both reads would run even on open and after invalid input.

```python
ui.display(total())
ui.display(recent())
```

Now the application chooses the sources. Each reader takes one public key.

```python
ui.display("Total bags", key="total", refresh_on=("order", "refresh"), read=total)
ui.display("Latest orders", key="recent", refresh_on=("order", "refresh"), read=recent)
```

The source can also be a placed form's `form.success`. The default form key
is the function name. Use stable, unique keys and never reuse a key for a
different resource. A direct Python call emits nothing. The session passes
no draft, action result, bound argument or state object to a reader. Return
plain public text, or return None to keep the ordinary label for this render.
For example, `def notice(key): return {"order": "Order saved"}.get(key)`
selects one message. An unrelated event restores the ordinary label. There
is no retained result cache. Use a regular view for persistent display state.

## Group controls

Before, each key repeated its label, argument and identity.

```python
pad = [ui.button(k, press, k, key=k, style=style(k)) for k in "123"]
```

The [calculator](../examples/composed_calculator/app.py) now uses the same
button descriptions as this smaller example. Each shortcut stays explicit.

```python
pad = ui.buttons("123", press, style=style, shortcuts={"1": ("1",)})
ui.row(*pad)
```

Use individual buttons for distinct labels, arguments or disabled states.
A style function runs during composition and must only describe appearance.

## Lifetime and failure

- Inspect `session.connections` for display keys and ordered source keys.
  Studio's terminal preview shows literal keys in direct return trees.
  Computed layouts and form references can remain opaque. Preview never
  calls a reader, action or state factory.
- Each accepted change runs one action. Only success triggers reads, once
  per linked display in tree order. Results cannot trigger another action.
  Reader functions are trusted application code. Keep them read-only and
  check current access inside each writer and reader. Visibility grants nothing.
- Connect only controls on this page. Remove a source from the tuple or
  omit both display options to disconnect. Both renders must contain the
  edge and the same action binding. Use a stable function or bound method.
  For linked controls, bind only plain str, int, float, bool or None
  arguments. Hug skips the read for other bound values, even the same
  list instance, to avoid calling application equality. Keep mutable data
  on the session state and bind a method such as `state.add` instead.
  Replacing a form under the same key cannot transfer success. Toggling
  a checkbox keeps its action when only the checked state changes.
  Closing a session retires every link. Stale revisions are rejected.
- Actions must finish synchronously. A generator or async generator
  cannot confirm a write. Closing during a read stops further delivery.
- A correction skips linked reads. An unexpected action exception closes
  the session with an unknown outcome. Never replay it automatically.
  A failed read replaces only that display with a completion notice.
  Provide a separate read-only control for recovery. Independent queries
  may see different snapshots under concurrent writes.
- The Flutter and terminal clients receive ordinary displays. Component
  HTML keeps the page's fallback. No renderer protocol or scheduler changed.

The design borrows grouped sources, selection and mapping from
[connectable](https://github.com/timothycrosley/connectable) and limits
delivery to successful actions and synchronous text reads under HOPE 310.
See [installed regressions](../tests/test_display_refresh.py) and
[desktop and web interaction checks](../flutter/check_order_counter.py).
