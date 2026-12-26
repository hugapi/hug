# Start with a form and finish the function in Python

Use an empty disposable folder and a matching [installed pair](../tools/README.md).
If you want **Open in …**, configure your [editor](jump.md) before starting.
This example uses the real hug renderer with sample inputs. It cannot calculate
a price until you implement the function.

```sh
mkdir quotes
cd quotes
hug design --web
```

1. Choose **New function**. In a project with several functions, use that
   command in the project picker. The starting example proposes `actions.py`
   and a function named `calculate_shipping`.
2. Review the inputs. **Weight** has type `float` and is required.
   **International** has type `bool` and defaults to false. Clear a name
   to try an invalid signature. Restore it and inspect the preview.
3. Use **Review function**. Check the complete diff and the placeholder.
   The generated module has no route. Only **Save function** writes it.
4. Choose **View source details**. Copy the file and line or explicitly
   launch your configured editor. Replace `raise NotImplementedError`
   with the calculation below. Keep the rest of the signature intact.

```python
def calculate_shipping(
    *,
    weight: float,
    international: bool = False,
) -> float:
    return weight * (4.50 if international else 1.25)
```

5. Save in your editor. Return to hug studio to see the active function
   reload. The preview still uses synthetic values. Review the trusted
   [run workflow](run.md) and try 10 with International unchecked.
   Expect 12.5. Stop the local process.
6. Close hug studio. In the same folder run
   `hug web actions.py:calculate_shipping` with hug alone. Check the box
   this time. A weight of 10 should return 45.0.

## Try an example before writing Python

Open a disposable copy of [quotes](../../examples/quotes) with
`hug design .` or `hug design --web .`. Select `quote_shipping` and
[load International](examples.md#load-a-source-example). Choose **New
function**. Keep the proposed shipping fields. Leave page creation off.

In the browser, choose **Use loaded example** beside the proposed form.
On desktop choose **Review function**, then **Use loaded example**.
The preview should show 10 and a checked International box. The original
example expects 45. The proposed Python still defaults to false. No
calculation runs and the example stays with its original function.
Clear the example or edit the draft to return to synthetic samples.

If you save the function, you can [add a regression example](examples.md#save-a-regression-example)
before implementing it. Write the expected value independently.
The new function still raises `NotImplementedError`. Replace the
placeholder in your editor, reload and check the saved expectation.
A price change in Python should never rewrite the expected answer.

## Add a page during creation

**Create a page for this function** starts unchecked. Turn it on to add
a separate module with an explicit route, heading and form. The
[print studio exercise](../research/acceptance/paired.md) shows what to
review. Anyone who can reach this running page can submit it. Leave the
box off if the function needs protection and configure the identity
provider in the page workflow. Saving neither runs the app nor implements
the calculation. Use **Go to function** to find the placeholder.

After a restart, Run checks the saved function or the selected page’s
direct forms for a bare `raise NotImplementedError`. A warning identifies
the first matching action, file and line. This works for simple local
functions and directly imported sibling functions. Dynamic code can hide a
placeholder. Reading the warning never imports the project or restores an
earlier session’s undo history.

Check both files during undo and redo. A changed module, new consumer or
pending recovery can prevent removal. Stop local servers first. See the
[grouped save limits](transaction.md) before using a shared directory.

## Change the inputs

Each input gets a Python name and type. The available types are `str`,
`int`, `float`, `bool` and `list[str]`. The return annotation is optional.
**Allow None** permits a null argument. An input stays required unless
you choose a default. A blank text default, the text `None` and Python
`None` have different meanings. A list cannot use a shared mutable default.

For a menu, add a text input named `delivery`. Enter `regular` and
`express` on separate lines under **Choices**. Keep these values public.
Choose one of them as the default or require the caller to select one.
Check the ordered `Literal` annotation and the `typing` import in your diff.
If you add a delivery option, decide how it changes the calculation in Python.

## Undo and maintenance

Before implementing the function you can review **Undo function creation**
to remove the complete new module and **Redo function creation** to restore it.
The editor checks that the file is untouched. After you implement it, manage
the Python with your normal editor and version control. Check other clients,
dynamic imports and uses outside the selected folder before removing any
module. Changes to presentation in the ordinary form editor still use
the sibling TOML file.

See the [installed checks](../tests/test_stub_runtime.py) and
[browser exercises](../tests/test_signature_runtime.py).

## Inspect a file input

Open the [file example](../../docs/file-input.md) with
`hug design --web file.py:count_lines`. Select **Document** to check the byte
limit and file type hint from Python. You can change the label and help
text in the companion file. The picker stays disabled in **Design** and
**Preview**. Keyboard preview skips it. This function is available as a
standalone form and stays out of the page component list.

Use **Run locally** only after reviewing the code. Submitting a file
sends its contents and filename to the local server. The function receives
bytes and decides how to handle them. Check the contents even when the
picker suggests the right type. After a correction, choose the file again.

## When the form declares providers

A Python function can receive a value from the application instead of
a visitor. A provider declaration alone cannot establish who may use
the form. For a recognized standalone `hug.ui` registration with a
nonempty provider mapping, open **View Python location** and inspect
the registration in your own editor. The same read-only view appears
if the route or provider mapping cannot be resolved. No projected fields,
sample inputs or presentation repair are available there. A literal
`None` or empty mapping leaves ordinary form editing available.

If a provider appears while you have unsaved changes, **Compare** lets
you keep the draft or discard it and reopen. It will not automatically
reapply the draft. The file watcher can return to the editable form
after you change the Python and save it. Review the application's
access rules independently before using **Run locally**. A registered
standalone form runs through `hug dev file.py` in a separate process
with all registered web routes and automatic reload.

These checks use hug's source facts about recognized registrations.
Dynamic registration elsewhere, imports and arbitrary decorators can
change actual runtime behavior. Seeing a form preview gives no assurance
about access, required credentials or side effects.
