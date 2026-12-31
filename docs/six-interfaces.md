# Migrate a file to independent interfaces

For a file without functions, see the [Level Zero draft](level-zero.md). The table below describes function modules.

Start with the [calculator progression](../README.md#customize-the-calculator).
Launch only trusted files. Imports and resource hooks can have effects.

| Launch | Without registrations | Register explicitly |
| --- | --- | --- |
| `hug run app.py` | List commands, then pass a function name and arguments | `@hug.cli()` or mounted commands |
| `hug serve app.py` | JSON POST to `/NAME` with GET `/openapi.json` | HTTP methods, streams, forms and pages, including mounts |
| `hug ui app.py` | Desktop forms | `@hug.ui()` or `@hug.ui(name="edit")` |
| `hug web app.py` | Browser forms | `@hug.web("edit")` |
| `hug tui app.py` | Terminal forms | `@hug.tui("edit")` |
| `hug mcp app.py` | Local stdio tools | `@hug.mcp("edit")` |

For offline Android use [the phone builder](application-sharing.md#offline-android-app).
For the shipping example the file command is `hug run app.py shipping 10`.
The directory command is `hug run . app shipping 10`. HTTP uses POST
`/shipping` or `/app/shipping` respectively. MCP exposes `shipping` or
`app_shipping`. Use `--preview` to see the exact names before launch.
The file and single-module directory trials returned 12.5 for 10, rejected
bad input and returned 10.0 for 8 over HTTP, MCP stdio and Flutter web
sessions. Native Linux and terminal keyboard trials returned 12.5.
CLI, HTTP and TUI used core. Desktop and Flutter web used the matching
app wheel. MCP execution used the optional SDK. The HTML server remains
available through `hug web --html`. A platform build for an authored
client still needs its design. Use `hug build app.py` for a source bundle.

A path such as `@hug.ui("/edit")` keeps its HTTP GET and POST form,
including its actor provider. A non-path name selects a desktop tool.
`@hug.page("/")` remains the default component application in the three
interactive clients unless that client has its own tools. Use `--page /PATH`
for a specific page and retain `--sign-in` for protected pages.
`hug web --html` keeps the existing semantic HTML launch path.
`hug dev app.py` runs registered HTTP routes with reload and keeps existing
documentation settings. A group may relocate or disable documentation.
See [group composition](first-class.md) for prefixes and command aliases.

## Before upgrading

1. Run `hug inspect app.py` and compare `hug run app.py --preview`,
   `hug serve app.py --preview` and the other four file previews. These
   read source only. Single-function UI previews still give sample forms.
2. Check every public top-level function defined in the file. A literal
   `__all__` list or tuple limits inference, including an empty list. Imported
   functions, private names, Hug handlers (even unmounted), providers, hooks
   and callbacks stay out. This includes form actions, table readers and response
   background callbacks. You can still name a public form action or table
   reader directly. Public functions linked only through `hug.refresh` remain
   available to the CLI and interactive forms. HTTP and MCP require explicit
   registration for those functions. Explicit registrations are independent of exports.
   A wrapper does not hide a separate public core. Rename private helpers.
3. Register the operations each client should see. The first registration
   replaces that interface's inferred set. Reuse a name across interfaces.
   A duplicate within one interface needs another name or HTTP method.
   Incomplete reviews may lack dynamic names or imported group contents.
   Use `hug inspect --runtime app.py` only after trusting the imports.
   A mismatch can stop startup. For directories, `hug run . --preview`, `hug serve . --preview`
   and `hug mcp . --preview` report an error when there are no eligible
   operations. A missing mount also blocks HTTP launch. Desktop, web and
   terminal previews reject projects whose modules have no eligible entries.
   An empty folder can still open the project browser. Read the exclusions
   before changing exports. If a selected input has an adjacent stub,
   compare its parameter names and kinds with the implementation.
4. Pin each configured invocation, for example `hug serve app.py --explicit`,
   `hug run app.py --explicit sum 1 2` or `hug mcp app.py --explicit --tool total`.
   Removing the final registration then fails closed. Without the pin it
   restores inference. `--tool` can only narrow the selected MCP tools.
   [Directory inference](project-discovery.md) applies independently to each module. Use `hug mcp tools.py` to keep the old names.
5. Test denial and failure. Stacking a new tool on an operation with
   injected inputs, projections, security, custom output formatters or callbacks
   can be refused.
   Use separate wrappers and check authority explicitly. A security scheme
   describes access. The application still needs to enforce it. File launches
   enter module resource scopes. Group HTTP lifespans remain scoped to HTTP.
   Single-function targets and package trust flags remain separate.

## Draft proposal changes

These are proposed changes for review. No proposal status changes here.

- Amend file targets in [303](https://github.com/hugapi/HOPE/blob/46d8a475c674bead3538405f52ce560e2213c906/all/HOPE-303--Function-Discovery.md)
  and [306](https://github.com/hugapi/HOPE/blob/46d8a475c674bead3538405f52ce560e2213c906/all/HOPE-306--Local-Tools.md)
  to use the table above. Review source before import and reconcile
  selected definitions with live bindings before invocation.
- Extend [309](https://github.com/hugapi/HOPE/blob/46d8a475c674bead3538405f52ce560e2213c906/all/HOPE-309--Composable-Interfaces.md)
  with independent selection and protected-stack refusal. Preserve
  [329](https://github.com/hugapi/HOPE/blob/46d8a475c674bead3538405f52ce560e2213c906/all/HOPE-329--Adaptive-Application-Discovery-and-Layout.md)
  layout choices and [336](https://github.com/hugapi/HOPE/blob/3f176a0e14584ae7a685a4b2f5ccaa265b9ffac1/all/HOPE-336--First-Class-Terminal-Applications.md)
  keyboard access. Only an intentional trusted launch starts a listener.
- Revise the [MCP draft](https://github.com/hugapi/HOPE/blob/0e62d12b62575c3f23a3468f9e1c27cf48316d3f/all/HOPE-9999--MCP-Interfaces.md)
  to allow local file inference with the same pinning and narrowing
  rules. Keep library exposure and remote execution separate.

Run the installed checks from `tests` with
`python -m unittest test_surfaces test_surface_launch test_mcp`.
The launch tests rewrite one file, use real loopback and stdio transports,
and compare previews with inspection. Exercise rendered clients separately.
