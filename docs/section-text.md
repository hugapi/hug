# Review a shared wording change

In the [shipping note example](section-insertion.md), both the store and
checkout call `shipping_note()`. To change the message on both pages, edit
the second child of the helper's column. Leave the heading and both calls
alone.

```rust
let edit = hug_author::set_section_text(
    &files,
    "app.py",
    "shipping_note",
    &[1],
    "Orders placed on weekends ship Tuesday.",
)?;
```

The zero-based path starts inside the helper. Use `&[]` if the helper
returns a single heading or text element. The proposal replaces one
Python string literal. It preserves heading levels, surrounding comments,
page registrations, access providers and event links.

Read every call listed in `edit.review` before saving. Each entry gives
the original file and line, page name, route, child position and any
verified provider. Two uses on the same line get separate entries.
`edit.pages` contains the revised layout of each affected page once.
Check that the new wording is appropriate for everyone who can visit
those pages. A provider binding alone cannot establish who has access.
For a change intended only for checkout, keep separate text on that page.

## What the review covers

Supply the current Python files together. The editor checks direct
references against calls in literal composed pages. An import from a
different file, an alias, an unresolved provider, a wildcard import or
a detected dynamic lookup can stop the edit. An unrelated use of the
same Python identifier can also require manual review. A comment or a
plain string containing the helper name does not count as a call.

This is a source check. It cannot discover external callers, omitted
files, templates or every form of runtime lookup. Review those separately
and recompute the proposal if the buffers change. No Python code runs
and no files are saved.

A review covers 1–256 calls in up to 1,024 supplied `.py` files totaling
at most 16 MiB. Replacement text can contain up to 64 KiB of UTF-8.
