# Hug 3 local integration trial

28 December 2026 UTC. Start 09:02, feature freeze 15:02, deadline 17:02.
No publication. Work is isolated on t3/refine-agent-delegation.

## Baseline

- Prepared 777ef01c fast-forwarded through codex/hug-3 d1bec6c3 and
  codex/household-tui f92af659. Terminal work was committed and clean.
  Execution 6d378cae and overnight d97e8a18 remain separate historical pins.
- 284df46b copies the primary checkout's pending PWA implementation and
  tests. Original worktrees, unrelated artwork and private milestone notes
  remain untouched. Active beta eee5a44b + 84c2656f and previous pair
  d5181998 + 59d9bef1 remain available. Studio 653a1b15 diverges by 595
  commits on its side and 62 on primary. Test compatibility separately.
- Clean CPython 3.12.16 installation returned 12.5 for shipping 10.
  Initial source archive checker rejected the two new PWA icons. Added
  both exact paths to the expected source list to verify their content.

## Coordination

Four isolated workstreams own stub resolution, MCP, static inventory and
Flutter. Integration owns CLI dispatch, worker, shared explorer invocation,
wheel checks and final builds. Navigation uses static metadata. Execution
requires a separate deliberate action in a local session. Runtime signature
constraints take precedence over hints. Browser access must stay local.

## Gate A · 09:06 UTC

Clean archive a3783bf5, CPython 3.12.16, Linux x86-64. The wheel checker
passed offline install, manual generation, reinstall and uninstall after
fixing an unavailable offline guide link. The earlier wheel passed 14
terminal and four PWA tests. The beta is unchanged. Terminal and application
sharing workstreams joined after the baseline check. HOPE primary 5604e05
and terminal 3f176a0 are clean, with 336 on the latter.

## First integration

- Merge the offline stub reader, Typeshed data and static catalog. Preserve
  the live shape check for named untyped functions before applying stubs.
- Run reviewed data operations in a fresh isolated interpreter with a
  timeout. Show other members in browse-only mode. No general Python
  evaluation or automatic exposure of discovered exports.
