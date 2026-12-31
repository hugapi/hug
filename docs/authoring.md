# Help a maintainer review an AI-assisted change

Start by asking who can act, which data leaves the function and what
changes on failure. Read the reservation examples with `hug agents instructions`.
Their shared guide ships in the core wheel. No model, key, global setup
or additional package is needed to read it or run the checks.

## Try it locally

```sh
hug agents instructions
hug init myapp --agents --diff
hug init myapp --agents
cd myapp
hug inspect file.py --data --json
hug check file.py
hug check . --readability
hug agents check
```

A new child directory gets a travel-time function and AGENTS.md. Repeating
the command in an existing child leaves application files alone. In
an existing project, run `hug init --agents` or `hug agents init` at
its root to add guidance only. Review the plan with `--dry-run` or a
unified `--diff`. Both are read-only. To choose just Claude and a skill,
run `hug agents init --target claude --target skill`. The same selectors
work on check and update. Repeat the selection or save it in pyproject.toml.

```toml
[tool.hug.authoring]
strict = false
ignore = []

[tool.hug.authoring.agents]
targets = ["agents", "claude", "skill"]

[tool.hug.authoring.review]
provider = "fake"
```

The names select AGENTS.md, CLAUDE.md and .agents/skills/hug/SKILL.md.
To install the skill for Claude Code, use `hug agents init --target claude-skill`.
This writes `.claude/skills/hug/SKILL.md` and leaves CLAUDE.md alone.
Add `--target skill` to install both skills.

Only AGENTS.md is selected by default. A new skill gets front matter.
Keep local instructions and skill metadata outside the Hug markers.
Check and instructions never write. After upgrading the wheel use
`hug agents check`, `hug agents update --diff` and `hug agents update`.
Update creates missing blocks and replaces only intact stale blocks.
Init refuses stale guidance. A nonzero check means a missing, changed
or unreadable target. For conflicts, compare against version control,
move deliberate edits outside the block and restore its original text
and markers before updating. SHA-256 detects edits, not authorship.
Changes are preflighted together and atomic per file. Avoid concurrent
writers. A disk failure can leave an earlier file updated. Inspect
the diff and rerun. Delete the managed blocks or dedicated files and
remove the settings to opt out. Upgrading never reinstalls them.

## Read a warning

`hug check . --readability --json` returns a file count and ordered
findings with one-based lines and UTF-8 byte columns, rationale, fix
and confidence. It runs a separate Python AST pass. Keep running the
normal `hug check FILE.py` for Hug interface diagnostics. Run from the
project root. A directory selects its own config. A file uses the
working directory config. Use UTF-8 regular files up to 1 MiB. Directory
scans skip links, hidden directories, venv, node_modules, target, build
and __pycache__. Invalid configuration and I/O failures stop the scan.

| ID | Review question |
| --- | --- |
| HFR001 | Does a conditional expression hide a possible write? |
| HFR002 | Is the access decision buried in a return expression? |
| HFR003 | Do matching guards and rejections belong to one policy? |
| HFR004 | Is every returned field intended for this caller? |
| HFR005 | Can a generic verb name the domain action instead? |
| HFR006 | Is a mutable default intentionally shared? |
| HFR007 | Would an early exit simplify three nested decisions? |
| HFR008 | Does the forwarding function buy a real boundary? |
| HFR009 | Can the reader trace nested calls or local injection dependencies? |
| HFR010 | Can this interpreter parse the source? |
| HFR011 | Will a command print the same result twice? |

For example, HFR011 points to a print immediately followed by returning
the same value. Hug prints a command's return value. In a trusted local
file, try the command before and after removing the print.

```python
def label(item: str) -> str:
    print(item)
    return item
```

`hug run label apple` prints two lines. Keep just `return item` to get
one line. An explicit write to a separate stream has different semantics.

A finding is advisory, including syntax in this pass. Set strict to
true explicitly to fail on remaining findings. Use a same-line comment
such as `# hug: ignore[HFR008] public compatibility adapter` on the
reported line. Combine IDs with commas, as in
`# hug: ignore[HFR005, HFR006]`, or list IDs in ignore. A suppression in a string has
no effect. Fix parse errors before expecting comment suppression.
These heuristics use spelling and shape. Dynamic dispatch, aliases,
cross-file policy and actual runtime access remain unknown. A clean
report cannot establish safety. Ask a maintainer to predict behavior
before seeing a generated explanation and compare against tests.

## Development tools

With the optional mcp extra installed, start
`hug mcp --development --allow file.py --allow next.py` in the project.
Only explicitly allowed visible relative Python files are snapshotted
at startup. Without selections, only guide and rule lookups are useful.
Restart after edits. Project configuration supplies the suppression list.
No application tools, provider dispatch, source excerpts, default values,
shell commands or write tools are exposed. Names and paths can still
be sensitive. Use a trusted local client and treat results as untrusted.
The server does not control what a client forwards.

* hug_conventions and hug_examples take no arguments.
* hug_explain accepts a rule ID in rule.
* hug_inspect, hug_check, hug_review and hug_readability take file.
  They summarize exported parameters, check Hug declarations, surface policy
  questions and reproduce the CLI readability report respectively.
  Inspection honors static exports and omits private inputs. Check returns
  the diagnostic IDs, severity and spans from `hug check --stdin FILE.py --json`.
  It omits explanations that can quote project text and never reads siblings.
* hug_diff accepts before and after. It compares exported names, input bindings,
  required flags, inferred controls and authored surfaces. Compare full
  saved inspections with `hug diff` for
  annotation, default and contract changes.

The optional hug-review extension previews the destination, distinct rule
IDs, bundled explanations and a fixed request. Only IDs come from the report.
The default is a deterministic fake. To use a trusted offline model, select
its Unix socket explicitly and confirm the exact preview. See
`extensions/review/README.md` for setup and opt-out, `ai/BENCHMARK.md`
for the evaluation protocol and `tests/test_authoring.py` for installed
checks. The Human-First AI-Assisted Development proposal remains a draft.
