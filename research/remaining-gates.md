# Remaining application gates at 875ab246

Reviewed M0–M5 against [HOPEs 300–326](https://github.com/hugapi/HOPE/tree/f488691924e21f4afa7265550ded2b1d96ee46e2/all)
on 25 December 2026. The installed probes used Linux x86-64, CPython
3.12.16 and Hug 3.0.0a2, SHA-256
`2d55e739d82e9827498b01a612ed82f835f72064c799021f898a3a6eca7ac858`.
This is an engineering review of a development build. Repeat against
the chosen artifacts before deciding on release.

## Three reproducible changes in priority order

1. **Keep column checks when moving the reader to another file.**
   In a copy of the [board](../examples/board/board.py), move the entire
   decorated page to `app.py`. Add `import hug` and
   `from board import create_post, recent_posts` above it. Change the
   second column to `"txet"`. Both `hug check --strict app.py --json`
   and its `--runtime` variant returned empty diagnostics. A GET on
   `hug dev app.py` returned 200 with the composer and “Could not load
   this table” even with one stored post. The single-file typo produced
   `HUG-TABLE-001`. Reuse known public row descriptions for a direct,
   unambiguous sibling import, include the second source location,
   exercise an unsaved rename and retain the no-import guarantee.
   Keep runtime checks from invoking page builders to obtain this fact.
2. **Show how to turn a boolean off and pass null in the project reference.**
   Save `def delivery(*, insured: bool = True, limit: int | None = 5): return [insured, limit]`
   in `file.py`. Run `hug docs . --build site`. Both the HTML reference
   and search list only `--insured` and `--limit`. Trusted help also
   lists `--no-insured` and `--null-limit`. Using both alternatives returns
   `[false,null]`. Guessing `--insured false` or `--limit null` exits 2.
   Check agreement after renaming both options. Omit hypothetical flags
   for authored or unresolved interfaces.
3. **Explain a nested record in source output review.** Define two local
   dataclasses, Contact with fields `name: str` and `_email: str`, and
   Person with `contact: Contact`. Inspect a function returning
   `list[Person]` before and after changing `_email` to `email`. Both
   source signatures showed `-> ?`. Strict comparison requested review,
   without naming the expansion. Registering a GET and inspecting
   the runtime output correctly identified `contact.email`. A flat
   `list[Contact]` worked in source. Consider carrying the same bounded
   public paths as the [record input checks](../tests/test_record_inputs.py)
   through inspection and comparison. Keep recursion, custom behavior and
   unresolvable records explicitly unknown. Never infer a page audience.

## Recheck after the first two changes

The next installed Linux wheel tested here, SHA-256
`0119a27d4f59f3865c35eac6fb246eef93b3cb060b1c1b6901876cc991992dea`,
reported `HUG-TABLE-001` at the split page's typo and named
`recent_posts` in `board.py` in the correction. The generated reference,
search, completion and live help now agree after a
[boolean and null flag rename](../tests/test_command_docs.py).
The [nested record reference](../tests/test_record_docs.py) lists the
dotted flags only for a plain callable. 36 checks passed across these
two suites, project docs, docs release checks, completion choices and
table checks. The next installed build closed the third reproduction separately.

## Recheck the nested field change

The [nested receipt test](../tests/test_diff.py) returned only
`owner.name` within the contact until the application renamed `_email`
to `email`. Static inspection then showed `owner.email` and strict diff
returned 1 with that exact addition. Renaming one private field to
another left the comparison empty. The test used a missing interpreter
and an import marker for static operations, then removed the marker
and ran both trusted implementations to compare the real public rows.
All ten comparison tests passed with the Linux development wheel on
CPython 3.15.2. The [reference](../docs/runtime-diff.md) describes
the limits on source evidence.

## What evidence to carry forward

| HOPEs | Current evidence and next acceptance check |
| --- | --- |
| 300–301, 316 | The [board rehearsal](usability/board-walkthrough.md) covers later edits. Keep the [owner walkthrough](usability/owner.md) separate. Review who can approve, which rows change and how recovery works. Deployment remains a separate authorized exercise. |
| 302–304, 321–322 | [Reload](../tests/test_reload.py), [worker migration](runtime-upgrade.md), [packaging](../packaging/reproducibility.md) and [requirements](../tests/test_requirements.py) have executable checks. Repeat the version handoff, broken import recovery and missing dependency on each exact wheel. |
| 305–306, 314 | [Generated references](../tests/test_docs.py) already rebuild after a rename. Include the second change above in live help parity. Keep [offline manual verification](docs-release.md) distinct from project reference checks. |
| 307–312 | The [interruption](interruptions.md), [SQLite recovery](issue-recovery.md) and [overlapping writes](../benchmarks/board_overlap.md) exercises cover real failures and durable outcomes. Prioritize the split board and repeat private proxy recovery. [WebKit](webkit-fragments.md) still needs a real Safari keyboard and speech trial. |
| 313, 325–326 | [Paired installation](studio-pair.md) records protocol 23. The reviewed CLI reports protocol 24. Repeat the paired install and [guarded edit and recovery walk](application-gates.md) on the same digests. Review [native keyboard evidence](native-accessibility.md) separately from real desktop use. |
| 315, 323 | [Nine local targets](../benchmarks/release-review.md) and [sustained overload](../benchmarks/sustained.md) have raw evidence. Repeat on a dedicated runner before making capacity claims. Use [profile outcome tests](../tests/test_profile_outcomes.py) to distinguish refusal from uncertain writes. |
| 317–320, 324 | Actor changes and [legacy evidence](legacy-review.md) now have tests. Providers with matching counts still require human review. Keep direct denials. Apply [editor overlay](../tests/test_lsp_workspace.py) and [fixture](../tests/test_fixtures.py) checks to the revised examples. |

The installed rerun covered `test_docs`, `test_record_docs`,
`test_legacy_review`, `test_actor_diff`, `test_table_checks`,
`test_requirements`, `test_registration_conflicts` and `test_fixtures`.
47 checks passed. Four requiring the optional packaging dependency skipped.
The table links to additional existing evidence outside that rerun.
