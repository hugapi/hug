# Trace a shared print collection notice to its Python definition

Workshop visitors and members collect prints at different times. Both
desks need the same packing advice. This exercise extends the existing
[print studio](../../examples/studio/app.py) with an ordinary Python
function. It deliberately skips a heading level to test how an author
can find and repair one mistake on two pages.

## Try it on a copy

Copy `app.py` into an empty directory. Above `@hug.page("/")`, add
this helper. The `Designer` lines provide [component and field
help](../../docs/components.md). The function owns the heading level
and advice. Each call owns its desk name and opening time.

```python
def collection(*, desk: str, hours: str):
    """Internal draft notes.

    Designer: Tell visitors where to collect dry prints.
    Designer.hours: Give staffed times after the ink has dried.
    """
    return hug.column(
        hug.heading(desk, level=4),
        hug.text(hours),
        hug.text("Keep prints flat on the way home."),
    )
```

In `welcome`, add this last child after `visitor_note(...)`.

```text
        collection(desk="Workshop pickup", hours="Saturday from noon"),
```

1. Run `hug design --web app.py` and open **studio**. Keep the outer column
   selected. In **Search components**, type `staffed`. Tab to **Add
   section · collection** and press Enter. The match comes from the
   field help. An empty or blank heading leaves **Review insertion**
   disabled.
2. Enter `Member pickup` for **desk**. Tab to **hours**, check the
   guidance about when the ink has dried and type `Tuesday from 16:00`.
   Review the new call at the end of `studio`. These are public pages.
   Acknowledge with Space and choose **Save page change**.
3. Open **Accessibility and behavior**. Choose **Check heading level ·
   Member pickup**. The jump from H2 to H4 puts focus on the
   `collection` layer. In Properties, read **Definition** for the
   helper's file and line. Choose **View section source** for a copyable
   location and optional editor launch. **View source details** identifies the
   enclosing page. Follow **welcome · 0.4** and check the same warning
   for **Workshop pickup**.
4. With that layer focused and dialogs closed, change only `level=4`
   to `level=2` in `collection` in your Python editor. Save the file.
   When **Reloaded from disk** appears, focus should still be on
   `collection`. Check **Heading order** for the new H2. Follow
   **studio · 0.4** and check the member heading too.
5. On the member notice choose **Edit shared text**. Enter `Carry dry
   prints in a flat folder.` and choose **Review shared change**.
   Check the one change to the definition and inspect both options
   under **Preview affected page**. Both should show the new advice.
   Save and open the trusted copy with `hug dev app.py`. Check the
   hours and workshop table at `/` and `/studio`.

## Repeat the installed check

Prepare the [paired and hug-only environments](../../docs/runtime.md)
and [Playwright](../../benchmarks/browser.md) in the paired environment.
Install the matching browsers and their system dependencies before
going offline. With `ROOT` and `CHECK` from the environment instructions,
run the following in a POSIX shell.

```sh
set -eu
cd "$ROOT"
unset GUIBUILDER_BIN
export GUIBUILDER_HUG_ONLY_PYTHON="$CHECK/only/bin/python"
for engine in chromium firefox webkit; do
    GUIBUILDER_BROWSER="$engine" "$CHECK/both/bin/python" -IB \
        designer/research/acceptance/test_custom_component.py -v
done
```

The [script](test_custom_component.py) adds a marker on module import.
It checks the exact Python bytes before and after the two reviews. The
only file before running the app must be `app.py`. Opening the two saved
routes with hug alone creates the marker. With browser scripts disabled,
both routes must show their own H2 and hours, the shared advice and the
existing Botanical posters row. Component guidance stays out of the
rendered text.

## Observations on 25 December 2026

In Chromium on `4b45ca11`, automatic reload moved focus to the document
body and cleared the current layer. The regression check now requires
the same unchanged layer to have focus and `aria-current="true"` after
the repair. The corrected build passed in Chromium 161.0.8219.4,
Firefox 162.0.1 and WebKit 27.2 on Linux x86-64 with CPython 3.12.16
and Playwright 1.66.1.

| Installed wheel | SHA-256 |
| --- | --- |
| hug 3.0.0a2 | `59aa84b6978eb5810191cdbce23e96854e75f23a638fdea37955fd8902d30dfe` |
| hug-studio 0.1.0a1 | `078cde1f02cf0c5d194452bfd0b612c0da74e91c587069644def282d7d7f7327` |

This is a scripted check of a documented display section in one module.
It uses named controls, key presses and focus assertions. It cannot
establish unaided discoverability, spoken output or support for arbitrary
Python widgets. The editor can point to the shared definition. An author
still chooses the right heading hierarchy and edits the helper in Python.
