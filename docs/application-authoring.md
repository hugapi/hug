# From Python functions to a page

The experimental `hug-author` Rust crate plans a page without importing
the application. GuiBuilder owns selection, review, saving and trusted
execution. The examples below exercise the shared planner directly.
The normal Python worker runs its output without GuiBuilder.

## Try both directions

From a checkout with Rust and the matching Hug development wheel, inspect
the proposed files on stdout. Neither command saves a project.

```sh
cargo run --locked -q -p hug-author --example author_fixture -- board < examples/board/board.py
cargo run --locked -q -p hug-author --example author_fixture -- shipping
```

The first result contains a new `app.py` beside the existing board.
The selected form clears and focuses only the text field. Its success
refreshes a reader with two public columns. [Examine the registration
and access decisions](authored-app.md) before running it.

The second starts with controls, proposes a [typed function](stubs.md)
and imports it into a page. The function raises `NotImplementedError`
until you implement the formula. No placeholder claims to have saved data.
Exercise both workflows against an installed wheel in temporary projects.

```sh
cargo build --locked -p hug-author --example author_fixture
HUG_AUTHOR_FIXTURE="$PWD/target/debug/examples/author_fixture" \
  python -IB -m unittest discover -s tests -p test_generated_app.py -v
```

## Editor contract

Build a `Workspace` from exact UTF-8 text keyed by project-relative names.
Use `hug_source::symbols_from_text` and [offline suggestions](author-suggestions.md)
to explain the choices. For a new standalone entry point, pass
`Intent::CreatePage` to `hug_author::plan`. A form binds to one public
function in a sibling file. A table names its reader and public columns.
Its optional `refresh_on` contains the chosen local form name. Polling
is explicit. The first planner supports distinct target names, plain
modules and literal components. Keep unknown or protected bindings in
Python. A new page has **no access guard** by default. The developer must
review this choice and the callable's effects before accepting it.

A `Proposal` includes complete candidate files, parsed layouts and review
items. Render each layout with `hug_render::preview::page`. Show the exact
diff, including imports and registration. [Check route conflicts](routes.md)
and [review route moves](route-changes.md). Recheck source and destination
revisions before saving. Treat an existing destination as a conflict.
Running a project executes module-level Python code. Require an explicit
trusted run. A local run never authorizes deployment.
