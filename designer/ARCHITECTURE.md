# From Python to the canvas and back

Read the [decision record](docs/decisions/001-local-editor.md) and
[framework boundary](INTEGRATION.md) alongside this overview.

1. **Select.** Hug resolves the requested project, file or symbol and
   launches the optional isolated [Python module](hug_designer/__main__.py).
   It starts the native editor installed beside the CLI. Installation of
   the framework alone excludes the editor.
2. **Inspect.** The [service](src/main.rs) binds an ephemeral loopback
   port. [Project](src/editor.rs) enumerates public targets using Hug's
   source tools. A browser refers to a list index. Disk locations are
   resolved server-side. The editor never calls a handler for inspection.
3. **Project.** For forms, Hug reads the full companion and supplies the
   inferred values, field types, sparse overrides and inert HTML. For
   pages, Hug supplies a tree with original UTF-8 spans, known properties
   and opaque sections. Only the server computes replacement ranges.
4. **Edit.** [The client](static/editor.js) holds selection, grouped
   undo and redo, responsive size and sample values in the tab. The
   [page inspector](static/layout.js) walks Hug's tree. Each accepted
   structural edit gets a fresh tree before another can change indices.
   The sandboxed frame loads a Hug-rendered document with no scripts.
5. **Review.** Form edits update one table in a TOML document that must
   survive an unchanged round trip. Page edits use a separate
   [transformer](src/layout.rs) that reparses every operation and compares
   protected relationships. The service computes a unified diff and binds
   the candidate to the target and revision. Saving revalidates it.
6. **Commit.** [Storage](src/storage.rs) checks both files, directory and
   permissions before staging a single replacement. See
   [platform limits](docs/storage.md). Reload from disk after success.
   A changed page requires fresh inspection because child indices are
   meaningful only for a particular draft.

## Where to extend

Extend inference, rendering and event semantics in Hug through an agreed
contract. Add editing commands, controls and interaction tests here. A
new component needs both a runtime interpretation and an inert projection.
Unknown constructs remain visible as limitations. A public name does not
establish permission or eligibility to expose an interface.

## Current limits

Project discovery is a snapshot. New top-level targets require reopening.
Polling covers the active file pair. Drafts and samples are in memory,
and a crashed tab can lose them. A page save resets that draft's operation
history. Large batches reparse the file for each operation. Measure before
adding caches. No remote editor, plugin interpreter or application server
runs inside the designer.
