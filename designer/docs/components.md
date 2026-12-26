# Give each library desk its own hours

Save this example as `file.py` in a fresh directory. Run
`hug design --web file.py` with the [paired installation](../tools/README.md).
The desk notice is a Python function. The location and hours belong
to each call. The card reminder belongs to the definition.

```python
import hug

hug.site(accent="#245c90", font="serif-headings")


def desk_notice(*, location: str, hours: str):
    """Show desk details to visitors.

    Designer: Display visitor directions at pickup.
    Designer.hours: List staffed times in local time.
    """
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

## Help someone place the notice

Search for `staffed` in **Reusable sections**. The search includes both
the section description and the help attached to each input. When you
add the notice, the hours field explains which time zone to use. The
editor displays only explicit [help lines](../../docs/section-help.md).
Keep docstrings safe to publish. They can appear in generated reference
documentation even when the rendered page leaves them out.

## Give each desk its own reminder

After adding the second notice above, choose **Edit shared text**.
Select **Give each use its own text**. Enter `reminder` as the new Python
parameter and choose **Review shared change**. The helper now requires
a keyword-only string. Both calls should pass the original card reminder.
Check the diff, preview both pages and look for external callers before
saving. A caller outside the inspected files may need an update.

Choose **Edit this use** on the returns page, select **reminder** and
enter `Drop boxes accept books only.` Review and save. The main desk
should still show its card reminder. Try this on a disposable copy first.
The editor refuses hidden callers it can identify, including known
imports from other project files, and rechecks access providers on save.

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
these inputs. See [hug's input rules](../../docs/section-arguments.md)
and the [installed tests](../tests/test_site_runtime.py).

## Reuse a workshop schedule

Copy [the print studio](../examples/studio/app.py) to its own directory
and run `hug design --web app.py`. Open **welcome**. Select **This week at the
press**. Check the reader's location, visible columns, table key and
process filter in Properties. Choose **Edit this use**, enter a new title
and review the Python diff. Check that only one call changes. Save and
open **studio**. Its schedule should still say **When the presses are in use**.

To try inserting the helper, start with another copy and remove just
the `schedule(title="When the presses are in use"),` line in Python.
Open **studio** again and select its outer column. Under **Reusable
sections**, choose **schedule**, give this placement a title and review
the call before saving. Use **Run locally** in a trusted copy to check
the filter. Screen printing should return only Botanical posters.

For a [protected inventory](../../research/table-sections.md), a reader
requiring `_actor` appears only on a page with a verified provider.
A reader that receives no account could show the same rows to everyone
on that page. Review the Python that chooses the rows before running.

Each helper can appear once per page. Its definition must return a column
with one heading followed by one explicitly keyed table. Use a distinct
key in the surrounding group. A polling table or a table connected to
another action needs its own placement outside the helper.

## Reuse a form on protected pages

In a module with a `save_note(item: str, note: str, *, _actor: str)`
writer and an identity provider, define a helper like this one.

```python
def note_form(*, title: str):
    return hug.column(
        hug.heading(title, level=2),
        hug.form(
            save_note,
            key="note",
            button="Save & continue",
            clear_on_success=["note"],
            focus_on_success="note",
        ),
    )
```

Open the file, select a protected page and choose **Manage page**,
**Insert component**, then **Shared section**. On a page already using
sections, choose **Insert shared section**. Pick `note_form`. Inspect
the writer, fields, key and success settings. Enter a title. Check the
diff and which account the writer receives before saving. A provider
can identify the caller. The writer still needs to check that caller's
permission to perform the action. Try a denied submission in a trusted
test project.

A layout that already uses this helper cannot add it twice. Each page
has its own title. Edit the Python definition to change behavior. A
reader outside this helper cannot subscribe to its internal form.
See the [two-page fixture](../tests/test_form_section_runtime.py) and
[installed keyboard test](../tests/test_shared_action.py).

### Repair a shared writer after an input rename

Suppose you rename the writer's input `note` to `message` in Python.
Its old success settings may make the page unreadable to the editor.
Open the whole module on an affected page. In **Manage page**, choose
**Repair shared form**. Select `note_form`, enter the missing name
`note` and the new name `message`. Review both affected pages and
check that only the clear and focus names changed. The form key
remains `note`. Save explicitly. If a provider, writer or use has
changed since review, reopen the module and inspect it again.

## Start from a group you already designed

With a public page open in Design, select a nested row or column of
headings and text. Leave **Edit layout** first by saving or discarding
its changes. Choose **Create reusable section**, give it an unused
public name such as `pickup`, then choose **Review section**.

The [example Python diff](../../docs/extract-section.md) adds a
function and replaces the group with a call. Check the helper name,
any comments and the wording. A helper can be imported elsewhere.
hug studio keeps protected wording inside guarded pages and refuses
to extract a group with actions or readers. Save to see the new
helper in **Reusable sections**. Undo removes the new definition and
restores the group. Redo makes it available again.

## Copy a saved layer

In Layers, select a child. Use **Copy** (Ctrl+C or Command+C) and
select a destination on that page. **Paste inside** adds the copy at
the end of a row or column. **Paste after** adds it after a leaf.
Ctrl+V or Command+V does the same from Layers. **Duplicate** (Ctrl+D
or Command+D) places the copy after the original. These commands
use the layer address in this tab. They leave the system clipboard
alone. Changing pages or reloading the source clears the address.

Review every paste. A copy of a display-only section shares its definition
and keeps its own arguments. For a shared table or form, insert the helper
once on each page through **Reusable sections**. Copy a connected table together with its
writer. In the [two-desk example](../../docs/copy-component.md) the
second table refreshes after `editor_copy.success`. It can read the
same data and perform additional work. Placement keys separate
feedback and paging. Check the action and reader's permissions in
Python. If the provider or source changes, reopen and copy again.

See the [keyboard workflow](../tests/test_editor.py) and the
[guarded stale-save checks](../tests/test_actor_runtime.py).
