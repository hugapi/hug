# Draft a page from selected Python functions

An editor can offer a page made from functions the developer has
selected. Hug reads the supplied Python source, explains the inferred
controls and proposes a layout. The developer chooses the new entry
file, page name, local route and functions. No source runs or changes
during this step.

## Try the shipping example

Supply the contents of `examples/shipping/file.py` as the string
`shipping_source`. The following Rust example uses `?` in a function
returning `Result<_, Vec<String>>`.

```rust
use hug_author::{plan, propose, Target, Workspace};

let files = Workspace::from([("file.py".into(), shipping_source)]);
let quote = Target {
    path: "file.py".into(),
    name: "calculate_shipping".into(),
};
let batch = propose(&files, "app.py", "shipping", "/quote", &[quote])?;

for note in &batch.review {
    println!("{note}");
}
if let Some(intent) = &batch.intent {
    let draft = plan(&files, intent)?;
    println!("{}", draft.files["app.py"]);
}
```

The resulting draft references `hug.form(calculate_shipping)`. The
weight field and international checkbox follow the Python signature.
Changing the public inputs later calls for a [signature review](reconcile.md).

## Review a batch

Pass several targets to propose independent forms on a single page.
The page title comes from its function name. Each form gets a heading
from its own function name. Selection order controls reading order,
even if the source modules are sorted differently. Generated local
names avoid conflicts with other selections. Each submission stands
alone. The draft shares no input values between calculators.

- Show `batch.suggestions` for [control reasons and unknowns](author-suggestions.md).
  These notes can include visual grouping ideas. They never connect actions.
- Show `batch.deferred` alongside the draft. Existing registrations,
  possible readers and unresolved signatures need individual choices.
  A table requires an explicitly selected reader and public columns.
  If all targets are deferred, `batch.intent` is absent.
- Review `batch.review` and render the exact proposed diff. The planner
  validates each generated intent against the supplied workspace. If a
  selected form fails validation, the batch fails. Nothing is saved.
  Recheck the complete source snapshot before an explicit save.

**The generated page has no access provider.** Anyone who can reach
the page after it is run can use its controls. Review access, side effects,
return data and module initialization first. Keep protected behavior in
Python. Use distinct public names in standalone sibling modules.
The [import checks](origins.md) catch collisions such as `time.py`.
The interpreter still determines what loads.

The API does not choose a deployment target, publish the route, import the
application, call a reader or submit a form. Run
`cargo test -p hug-author --test propose` for the shipping, batch,
deferred-reader and rejection cases.
