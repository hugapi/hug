# Give each library desk its own hours

Save this example as `file.py` in a fresh directory. Run
`hug design file.py` with the [paired installation](../tools/README.md).
The desk notice is a Python function. The location and hours belong
to each call. The card reminder belongs to the definition.

```python
import hug

hug.site(accent="#245c90", font="serif-headings")


def desk_notice(*, location: str, hours: str):
    """Developer-only instructions."""
    return hug.column(
        hug.heading(location, level=2),
        hug.text(hours),
        hug.text("Bring your library card."),
    )


@hug.page("/")
def loans():
    return hug.column(
        hug.heading("Library loans"),
        desk_notice(location="Main desk", hours="Monday to Friday"),
    )


@hug.page("/returns")
def returns():
    return hug.column(
        hug.heading("Book returns"),
        hug.text("Use the drop box when the desk is closed."),
    )
```

1. Open **returns**. Search **Reusable sections** for `hours`. Drag
   **desk_notice** onto the drop box paragraph, or select the paragraph
   and press Enter on **Add section · desk_notice**. Check the parent
   and position. The notice should follow the paragraph.
2. Enter **East entrance** and **Saturday, 9 am to noon**. Review the
   insertion. Check the Python call and who can read both values.
   **Back to section** keeps your inputs. Acknowledge and save.
3. Select **East entrance** and choose **Edit this use**. Pick **hours**
   and change the start to 8 am. **Review this use** should change one
   string in `returns`. Save and follow the link to **loans**. Its main
   desk still opens Monday to Friday.
4. **Edit shared text** offers only the card reminder. Review both
   pages before saving a [shared change](sections.md). Use **Undo page
   change** to review and reverse a saved edit.

## What the palette recognizes

Open the file or project for the section catalog. A page-only launch
can show the notice but cannot edit unselected helpers. Use up to 32
required keyword-only `str` parameters. Supply literal strings by name.
Each argument can occupy up to 64 KiB of UTF-8 without NUL. A heading
needs nonblank text. Each parameter must appear directly in a heading
or text element. Use rows and columns for grouping.

Keep access checks and behavior in Python. A protected page still needs
its original provider. Computed calls and unsupported definitions remain
opaque. Opening the palette and reviewing the layout execute no helper.
The Python diff and preview show the actual text, so keep secrets out of
these inputs. See [Hug's input rules](../../docs/section-arguments.md)
and the [installed tests](../tests/test_site_runtime.py).
