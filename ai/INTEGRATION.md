# Hug 3 integration

On 2026-12-28, merge `7998e625` combined AI preview `3887a0a4` with the
Objects branch at `2ce91fb3`. The preview remains a separate Python 3.12+
package. Core already provides `hug mcp`. The preview does not register
tools with that server or share its authorization policy.

The installed Core and AI wheels passed the static inspection marker test.
The simulated composition example selected the shipping function. After
review, adding its page fragment and importing Hug produced a working
terminal form. Weight 10 with international shipping returned 45.0.
No live provider was contacted. See [setup and examples](README.md).

## Original independent assessment before the merge

Base codex/hug-3 at d1bec6c3. All changes live under ai/. No active
milestone code was inspected for integration, copied or incorporated.
Potential conflicts below are predictions. No changes to the installed
beta, Studio, root packaging, HOPE, roadmap or release evidence are needed.

## Decisions and evidence

The base uses Rust for discovery, a Python execution plan for trusted calls
and hug-author for reviewable edits. See ARCHITECTURE.md, FOUNDATION.md,
ROADMAP.md, IMPLEMENTATION_STATUS.md (application authoring), and
crates/hug-cli/src/data.rs. The accepted HOPE set at 46d8a47 informs
reviewability (301), discovery and typing (303–306), public data (317),
change review (319) and progressive complexity (331). The authoring
checkpoint also links 325 at 74fd454. Keep the local draft unnumbered.

The council favored a small binding over a model-controlled loop. Its
strongest objection was ongoing maintenance of provider formats that
existing SDKs handle. Use one pluggable async generator boundary and one
narrow wire adapter. No vendor choice in application functions. Keep
streaming in Python. A GET preview or replay must never spend money.

A proposed alternative used private native worker APIs immediately.
Their packaging and type contracts would couple this experiment to the
parallel milestone. Instead use a removable Pydantic adapter for trusted
Python only. No second parser, automatic discovery, retained object
session, persistent memory or source writer. The page fragment demonstrates
a constrained selection. It cannot replace the existing planner. No MCP
implementation or accepted dedicated AI protocol was found in the pinned
base. JSON schemas alone do not implement an MCP server.

## Reproduction

First follow README.md to build the optional wheel in a temporary directory.
Use an isolated Cargo home populated with registry sources for the locked
dependencies, or allow dependency downloads into a new cache. For the
offline run seed only registry index and cache. Use the repository root.

```sh
export CARGO_HOME="$work/cargo" CARGO_TARGET_DIR="$work/target"
export CARGO_BUILD_JOBS=1 CARGO_PROFILE_DEV_DEBUG=0
cargo build --offline --locked -p hug-cli
cargo test --offline --locked -p hug-author --test propose
export HUG_AI_TEST_CLI="$CARGO_TARGET_DIR/debug/hug"
for file in ai/examples/*.py; do "$HUG_AI_TEST_CLI" check --strict "$file"; done
tests="$PWD/ai/tests"
(cd "$work" && "$py" -I -m unittest discover -s "$tests")
uv pip install --python "$py" ruff
export RUFF_CACHE_DIR="$work/ruff"
"$work/env/bin/ruff" format --check ai
"$work/env/bin/ruff" check --target-version py312 ai
```

Linux, CPython 3.12.16, Pydantic 2.14.4, HTTPX 0.29.0, Ruff 0.17.8.
21 Python tests passed outside the checkout using the installed preview
wheel, including the static CLI import sentinel and draft check. Five
Rust proposal tests passed. All three example files passed strict source
checks. Workshop approval and read-tool examples ran against Script.
Local HTTP and hosted HTTPS request shapes used MockTransport. No real
model, account, network inference, token savings or model quality verified.
No graphical runtime or generated application was executed. The base CLI
was built directly. No core wheel was installed. Rustfmt and Clippy were
unavailable. No Rust edits or full workspace rebuild.

## After Make Python Come Alive stabilizes

1. Compare the stabilized static data report with the fixture and
   rerun the marker test. Reject unknown evidence versions. Revisit
   object methods only with explicit receiver ownership and expiry.
2. Replace the temporary Tool binding behind describe/propose with the
   shared live callable plan once it has a supported public adapter.
   Test strict defaults, aliases, nested private fields, result projection,
   actor changes and denial on direct calls. Do not expose arbitrary objects.
3. Check available MCP capabilities then. Reuse its transport, negotiation
   and tool definitions. Bind any pending write to actor, session, reviewed
   values, revision and expiry. Test concurrent approval, stale state and
   disconnect without retry. Never let a model approve its own proposal.
4. Feed selected names into hug-author propose, plan and reconcile. Show
   exact edits, deferred readers, permission gaps and stale snapshots in
   Studio. Replace the example fragment generator when that path exists.
5. Reassess optional packaging and provider SDK parity. Verify live
   endpoints only with separately approved fictional data and spend caps.
   Run the held-out benchmark after the guide stabilizes. Review release
   and integration decisions separately. No installation or merge implied.
