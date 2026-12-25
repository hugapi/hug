# Offline interface suggestions

An editor can ask Hug for design ideas before opening a preview. Start with
one saved file. In the message board, `create_post` has an email input and
a text input. Hug suggests stacking these controls in declaration order.
The name `recent_posts` and its cursor and limit suggest a paginated view.
The two names share a noun, so the editor can ask whether to place those
components together.

That question leaves the actual behavior to the developer. Does reading
posts change any data? Who may post? Which columns can a visitor see?
Should a successful submission refresh the list? Check those decisions in
the application before connecting anything. The suggestions contain no
routes, permissions, selected columns, event handlers or action chains.

## Use the Rust API

From the repository root, an editor using the workspace crates can obtain
these suggestions with the following code.

```rust
use std::path::Path;

let source = hug_source::discover_file(
    Path::new("examples/board"),
    Path::new("board.py"),
)?;
let notes = hug_author::suggest::suggest(&source);
for candidate in &notes.candidates {
    println!("{} — {}", candidate.name, candidate.kind);
}
```

The example uses `?` in a function returning `Result<_, String>`.
Discovery reads Python source. The suggestion function works entirely
in memory. Neither imports Python, calls a handler, opens the database
or needs a model. Refresh the source facts after an edit.

| Kind | What the editor can show |
| --- | --- |
| `form` | A column of known public controls in signature order, with a reason and required flag for each. |
| `read` | A possible paginated list. Confirm the result shape and read behavior before selecting any fields. |
| `authored` | Existing direct registrations, such as the four CLI commands in the expenses example. Keep their current interfaces visible. |
| `review` | Incomplete inputs, uncertain source or no visible parameters. Leave the layout open. |

Show both project and candidate `unknowns` with the reasons. A subset of
known controls cannot substitute for an unresolved signature. The
`relationships` entries are pairs for visual review. They have no execution
order. Use a [separate inert preview](designer.md) for a selected target.

## Where the hints stop

- The first reader pattern recognizes `recent_*` or `list_*` with public
  parameters `cursor: str | None = None` and `limit: int` defaulting to
  1 through 100. It accepts a missing or unresolved return type or
  `Page`. Names and signatures cannot prove read safety.
- The grouping hint looks for a form named `create_<noun>` and a reader
  ending in `_<noun>s` in the same file. It can miss irregular plurals.
  It cannot establish that two functions use the same records.
- Candidates sort by name. Duplicate public names are skipped until the
  editor narrows the selection. This experiment uses portable ASCII
  identifiers. Indirect registrations can escape static discovery.
- Suggestions include public names, line numbers and recognized interface
  kinds. They omit filesystem paths, docstrings, defaults, literal choices,
  raw annotations and source warnings. Keep them local.

Run `cargo test -p hug-author --test suggest` to exercise the board,
expenses, ambiguous shipping examples and privacy fixtures.
