# Repair every form that uses a renamed input

A board has two message composers. Both call the same Python function.
After changing the function's `text` input to `body`, each composer
still tells Hug to clear or refocus `text`. Changing just one leaves a
broken form on the board.

```python
@hug.page("/")
def home():
    quick = hug.form(send, key="quick", clear_on_success=["text"])
    full = hug.form(send, key="full", focus_on_success="text")
    return hug.column(quick, full)
```

Keep the last working project as `before` and the version with the edited
function as `after`. Include the page modules and their Python siblings in
both workspaces. Call [reconcile](reconcile.md) to review changes first.
Choose a replacement for each use explicitly.

```rust
use hug_author::{repair_fields, FieldRepair};

let choices = ["quick", "full"].map(|form| FieldRepair {
    path: "app.py".into(),
    page: "home".into(),
    form: form.into(),
    old: "text".into(),
    new: "body".into(),
});
let proposal = repair_fields(&before, &after, &choices)?;
```

The form name is the local variable in the page function. The first edit
changes only `clear_on_success`. The second changes only `focus_on_success`.
A single choice updates both options when both reference that field.
The labels, keys, connections, implementation and stored data stay intact.

## Review the complete change

- Supply 1–256 choices. Each names one removed input and one added input
  of the same action. Choose distinct destinations within a form.
  Different forms can choose different replacements.
- Include every known stale clear or focus reference to the selected
  actions, including those on other pages or in sibling modules. Missing
  choices return a list of unresolved uses without a partial proposal.
  The [single-form helper](repair.md) enforces the same rule.
- Review the proposal against **after**. It contains only changed files.
  Hug projects each changed module against the complete candidate
  workspace. The returned layouts are grouped by file name in sorted
  order. Use the paths in the review and file map to distinguish pages
  with identical names. Recheck the input revisions before saving all
  files together.
- Check manual review notices. Unrelated actions with the same name in
  another module keep their own references. Guarded pages, dynamic
  layouts and unverified imports require inspection in Python. The tool
  cannot prove coverage of unsupplied files, new callers or unresolved
  code. It never infers permission to edit a protected page.

The API only proposes source changes. It does not run Python or save
files. Verify each affected form after applying the reviewed diff.
