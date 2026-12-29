# Run a Python project

Start in `examples/shop`. Review the directory before you trust its imports.

```sh
hug inspect . --discovery
hug inspect . --discovery --json
hug serve . --preview
hug run . billing invoices create 50
hug serve .
```

Send `{"amount":50}` as JSON to `POST /billing/invoices/create` at the printed
loopback address. Check `GET /openapi.json`. Stop the server before trying
`hug serve billing/`, where the same operation is `POST /invoices/create`.
Use `hug dev .` or `hug serve . --watch` during edits. The development listener
can start empty. It reports unavailable during replacement or on failed
startup. Correct the file to retry. An interrupted write may have taken effect.

Open `hug ui .`, `hug web .` or `hug tui .`. Browse billing, then invoices,
review the source and confirm the import. Enter 50 and choose Create.
Use Tab and Enter in the terminal and type yes to confirm. The Flutter clients
need the matching renderer. A single root file retains its direct form or page.
Use `--project-browser .` for saved multi-module layout reviews.
Run `hug docs .` for the guide and searchable references or
`hug docs . --build site` for an offline copy. Configured guides and module
allowlists still apply. Documentation describes source, including helpers,
and does not authorize execution.

## Names and selection

The directory argument is the public root. Drop a leading src directory,
the .py suffix and the final __init__ component. Namespace directories count.
Join the remaining components and operation with spaces for commands, slashes
for inferred JSON POST routes, dots for the picker and underscores for MCP.
Authored HTTP paths keep their routes. Group names, mount prefixes and CLI
aliases stay inside the module command path. Duplicate modules or public
names in an interface stop selection. Rename one source or exclude it.

A bare command such as `hug run greet Bo` still selects a matching public
function. Write `hug run ./greet` to force a directory. Bare lookups follow
the project exclusions. Select a trusted helper directly with
`hug run file.py:name`. For a mount, include the defining module and use
a literal group import. Unresolved mounts block directory HTTP and command
dispatch. Compatible groups share API documents with their ordinary
siblings. Groups with docs disabled stay out of the document.

Each module independently uses the [file rules](six-interfaces.md).
Try adding `import hug` and `@hug.get("/invoices")` on a new function in
billing/invoices.py. The HTTP inferred invoice routes disappear. Payment
routes and plain invoice commands remain. Use `--explicit` to suppress
inference across the chosen interface. Put discovery options before the
command words. Inspect incomplete rows before launching. Dynamic bindings
can be refused at startup. A launch executes trusted imports and hooks.
Preview, source inspection and docs never execute application functions.

## Upgrading MCP clients

**Directory selection now includes siblings and descendants.** To retain a
tools.py-only client and its old names, change its arguments to
`hug mcp tools.py`. To migrate, run `hug mcp . --preview`, review the
entire stdio list and update names, for example `tools_greet` or
`billing_invoices_create`. Punctuation normalizes to underscores. Use
`--tool billing_invoices_create` to narrow selection. Install the mcp extra.
Neither running MCP nor serving loopback needs a second exposure switch.

## Boundaries

The selected directory also starts a new rule scope. In particular,
`hug serve billing/` does not inherit the parent project's excludes or
ignore file. Put shared rules in billing/.hugignore or repeat the exclusions
relative to billing. Preview the exact directory you intend to serve.

1. Links, hidden and private paths (except package initializers), virtual
   environments, caches, test files and directories, build and dist are skipped.
2. Root files are depth zero. `--depth N` overrides max_depth and
   `--no-recursive` means zero. A stop pattern retains files inside each
   matching directory and prunes its child directories.
3. Repeatable `--exclude GLOB` and configured excludes take precedence over
   ignore files. Quote shell globs. Each .hugignore uses Git patterns relative
   to its directory. The last matching rule wins within a file and the nearest
   matching file wins across directories. A leading ! can restore a file
   under an included parent. An excluded directory is never entered.

```toml
[tool.hug.discovery]
exclude = ["generated/", "scratch.py"]
stop = ["billing/*/"]
max_depth = 4
```

Here billing/eu/invoices.py remains eligible but billing/eu/history/ is
pruned. No .hugstop file is needed. Discovery is not an import sandbox.
Selected modules may import excluded helpers or run package initializers.
