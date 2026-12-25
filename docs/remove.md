# Remove a control from a page

Suppose the [board](2.-message-board.md) should display messages without
a form for adding them. Its table refreshes when the form succeeds, so
first [disconnect that event](connections.md). Review the draft, then
select the form in the updated layout.

An editor can prepare both steps in memory. Here `files` contains the
original `board.py` and the caller returns `Result<_, Vec<String>>`.

```rust
use hug_author::{connect, remove_component};

let mut draft = files.clone();
let detached = connect(&draft, "board.py", "home", &[2], None)?;
draft.extend(detached.files);
let proposal = remove_component(&draft, "board.py", "home", &[1], None)?;
```

The heading is child 0. The form at child 1 has a local assignment
`composer = hug.form(...)`. The proposal removes that assignment and
its single placement in the column. The table keeps its columns and
polling interval. The handler, database, imports and routes remain.
**Removing a control does not revoke permission to call a handler elsewhere.**

## Review before saving

- Show the combined diff against the original snapshot. Require explicit
  approval and recheck every file revision before writing. The planner
  never saves a file or runs the application.
- Use zero-based child indices from the root. A nested path such as
  `&[1, 0]` selects the first child in the second group. Reinspect after
  each edit because the next sibling may move into the vacated position.
- For a [guarded page](guarded-layouts.md), pass `Some(&provider)` with
  the reviewed provider's source path and name. The planner verifies
  that binding before and after the edit.

Select one text element, heading, form or table. The parent must retain
at least one child. The planner stops on opaque layouts, event links,
uncertain comments or ambiguous assignment boundaries. Keep whole-group
changes and custom Python logic in the source editor. For a table using
`invalidate_on`, review and remove the link in Python first.
