# One Hug core, shared by every interface, fast by default

Hug extends Python so code can state its intentions and metadata, and so
those can be understood by programs. That understanding of functions,
types, examples, rules, validation and binding must be usable on its own.
Say what a function means once, and every interface understands and
respects it. An app shipping only a CLI or an API installs that interface
plus the core, not the others. Use Rust wherever it gives a measured gain.
Behave the same everywhere.

Stage 0 measured where that is. After it the maintainer chose a core and
interfaces in Python, with Rust for reading source and serving HTTP. The text
below includes that decision.

Work one stage at a time. Commit each stage, report measurements and stop
for a decision at any stop condition. The evidence for the first stage is in
[research/shared-core.md](research/shared-core.md).

## End state

- `hug`: the small core, in Python alone (3.11+), one wheel for every platform.
  Owns `import hug`, descriptions, validation, sensitive-name rules, shared
  errors, examples, invariants and hug.local. No compiled dependency.
- `hug[cli]`, `hug[http]`, `hug[mcp]`, `hug[tui]`: install hug-cli, hug-http,
  hug-mcp or hug-tui. Each owns a private package such as `_hug_cli`, depends
  on hug, and never depends on another interface.
- `hug[storage]` (hug-storage) and `hug[tasks]`: capabilities. They depend on
  core only.
- `hug[dev]`: the four interfaces plus storage and hug-dev (the hug tool and
  source analysis in Rust, docs). Other extras (app, studio and so on) stay additive.
  `hug[everything]` is all of it.
- Code always uses `import hug`. Interfaces load on first use from a fixed
  lookup list (static `__getattr__` table, TYPE_CHECKING imports), with editor
  and type-checker support. A missing one names what to install.
- No file has two owners. One identity per class. Mismatched versions are
  refused.
- Two implementations of the rules, and no third: Python for programs that run
  a function, Rust for tools that read it without importing it and for the
  native server. tests/corpus holds them equal, with listed differences only. A
  new rule needs its corpus cases first. They exchange descriptions as
  versioned JSON.

## Stage 0: prove it first

1. One shared corpus of declarations, inputs and expected results, run
   against hug.Command, hug.CLI, hug-cli, HTTP, MCP, hug.local and the static
   reader. Include examples, require, ensure and ready-made rules. List
   deliberate differences with reasons. Add seeded random comparison. CI runs
   it on Python, Rust and runtime changes. Check that both sensitive-name
   lists match.
2. Integers: strict ASCII syntax, arbitrary size unless a bound or wire format
   limits them. Optional booleans accept `--no-name` unless the app overrides
   it.
3. Prototype isort's real CLI (about 100 options) with help on the native
   core.
4. Prototype the package layout: fresh installs, removal in any order, Hug 2.7
   upgrade with pip and uv, mypy and pyright with one interface and with all.
5. Stop conditions: startup under 2x faster than today's hug-cli, core over
   1 MB compressed, or over 10% of isort's options needing Python.

Items 1 and 2 are lasting work. Items 3 and 4 are prototypes: keep the
reproducible scripts and written evidence, not a new shipped package.

## Stage 1: the core and hug-cli

- One description of a function as versioned, JSON-safe data. Live functions and
  saved plans go through the same checks, built from it.
- One Python command parser. It reads a saved plan, and hug.Command uses it too.
- Apps can generate a plan at build time, with a small launch module outside
  their own package so help never imports the app. Normal `[project.scripts]`
  work. CI fails if the plan differs from the live function. Editable installs
  use live reflection. Dynamic or policy-bearing commands take the full Python
  path.
- The core describes meaning only; presentation belongs to interfaces (for
  example Kind::TextArea is a form control, its meaning is "long text"). Prove
  it by building a small interface outside Hug with only the core's public
  API.
- Examples and invariants are core. Every interface enforces the same rules
  with the same messages, including hug-cli alone. Descriptions list every
  rule: ready-made rules explained fully, custom predicates marked as checked
  only at run time. Stop if enforcement makes simple commands noticeably
  slower.
- hug.local is the one path every interface uses: check inputs and rules,
  call, check result. Interfaces only translate input and present output. It
  raises on bad input and does not convert text unless asked. It is the corpus
  reference. Prepare checks once per function; gate: at least 10x faster than
  today's 196 µs for a simple function with one rule before and one after.
- Design all shared core contents now, but move only what a CLI needs.
- The packages are built beside today's full package, which keeps its name and
  its own copies until Stage 2. The older hug-core, hug-http, hug-mcp and
  hug-tui builds stay until Stage 3 replaces them.
- Gate: core at most 100 KB compressed. On Linux, isort help, version and bad
  options at most 18 ms median. Report real runs separately.

### Core contents (designed in Stage 1, moved in Stages 2 and 3)

- Admission rule: at least two interfaces need it, and it describes meaning,
  not appearance. Record the reason for each addition.
- Semantic outputs: one vocabulary for headings, text, tables, images, links
  and pages of results. Every interface presents each sensibly with a plain
  fallback; none may fail or print internal structure.
- Actions: state once whether a function reads, changes or deletes and whether
  it needs confirmation. Every interface honors it. Never guess it.
- One declaration each for permission, progress, supplied values, files,
  streams, public result fields and error meanings.
- Styling, layout, flags, routes, status codes, login systems and storage stay
  out. Rarely used parts load only when needed. The 100 KB and 18 ms limits
  still apply. The corpus covers every item on every interface.

## Stage 2: move today's full package into hug-dev

- Remove duplicated classes, sibling checks and file-copy staging. `hug check`
  reports interfaces used but not declared. Example apps are tested in clean
  environments with only their declared dependencies.
- Gate: with hug[dev], full Python and Rust suites match the hug3 baseline;
  offline install works from a wheel folder.

## Stage 3: complete hug-http, hug-mcp, hug-tui, then capabilities

- Several routes with authorization, OpenAPI, test client; several MCP tools;
  terminal support on the core. API-only install at most 500 KB with no CLI,
  terminal, MCP or source analysis code. Ask before changing a public HTTP
  contract.
- hug[storage]: today's hug.store on the core; tasks follows the pattern.
  Interfaces and capabilities never depend on each other, only on the core,
  and communicate through core meanings (records, pages, conflicts). Record
  rules apply to every interface and to saved data. SQLite only, no general
  database toolkit. A CLI or API install doesn't include it. Gate: existing
  store tests pass, existing data files open, an app using only hug[storage]
  installs no interface.

## Stage 4: optional, only if measurements justify it

- Native HTTP server add-on. Stage 0 measured 1.6 to 2.8 times the requests of
  the fastest Python setup. hug-http keeps working on any Python server. Rust launcher for near-instant help and completion; stop if pip,
  pipx, uv or Windows makes it unreliable.

## Rules for every stage

- Functions stay directly callable. Static tools never import or call them.
- Never silently lose authorization, precision or validation.
- Test installed wheels outside the checkout. Name every untested platform.
- Do not edit another active branch's worktree.
- Update docs, HOPE proposals and status when they are affected.
- Work locally. Do not push, publish, reserve names or merge without the
  maintainer's approval.
- Upgrades are no concern. Nobody uses Hug 3 yet and hardly anyone Hug 2.
- A float accepts any whole number, as in Python, as an input and as a result.
  This is not lost precision.
- A check belongs to the group that has it, not to the function. One that must
  always hold goes on the function, and every interface asks it or refuses.
- A float input accepts infinity when somebody says so, and never NaN.

## Known before Stage 0

Starting points, all Linux x86-64 on CPython 3.12. Re-measure anything a
decision rests on.

- Full wheel 15.1 MB. Today's hug-cli closure is 28,588 bytes. A scratch
  extension of the hug-core crate plus PyO3 was 473 KB raw and 241 KB
  compressed.
- Bare Python starts in about 11 ms, a hug-cli command in 44 to 45 ms and its
  help in 49 ms. A scratch native core with a prebuilt plan parsed and called a
  trivial handler in 10.8 ms.
- `import isort` alone takes 76.6 ms, so an entry point inside that package
  cannot be fast. Help through an outside launch module was estimated, not
  measured, at 13 to 18 ms.
- The Python and Rust parsers agreed on 25 of 30 cases. Python alone accepted
  `" 2"`, `1_000`, an Arabic digit and 2**70. Rust alone accepted `--no-loud`
  for a boolean defaulting to False.
- Moving files under `hug/` between distributions breaks pip upgrades, because
  pip deletes them. The final layout, where `hug` alone owns `hug/`, is meant to
  avoid that.
- hug.local returns `{'errors': ...}` for a wrong type, converts "10" to 10 and
  costs about 196 µs a call. The small packages refuse functions with
  hug.require, hug.ensure or hug.example. `hug.table(...)` and hug.ui nodes fail
  on the CLI and HTTP.
