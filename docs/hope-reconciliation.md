# Hug 3 proposal reconciliation

The current inventory pins `30f647bc0900151280c68d9b8e948288a4c37ade`. It brings 51 accepted proposals and 18 drafts together, including explicit API and command groups. The HOPE repository’s `RELEASE_REVIEW.md` records proposed clarifications for public selection and text inputs. No draft gained approval. The historical review below explains the earlier sources.

The provider mapping follows the removal of legacy HTTP emulation in `907e9bde`. The three retired tests are replaced by startup refusals in both HTTP hosts and live credential challenges. The mixed directory checks exercise SDK listing, failures and recovery alongside adjacent stubs.

Use the [verification workflow](hope-verification.md) to inspect evidence
by requirement. This review concerns the architecture of the local workspace.
The inventory includes ongoing governance and earlier decisions. It does
not certify complete implementation of any proposal.

## Proposed release boundaries

These are recommendations for the current development line. They leave
proposal status, acceptance criteria and verification counts unchanged.

| Disposition | Scope | Evidence still needed |
| --- | --- | --- |
| Proposed for shipping | Ordinary Python functions, explicit per-interface registration, static inspection and previews, local CLI, Linux terminal UI, HTTP, core semantic HTML, single-user stdio MCP, paired Linux Flutter clients and Studio | Recheck the exact distribution, installation, access controls, keyboard recovery and startup for each advertised platform. Record human usability separately. |
| Optional for shipping | Authored Jinja templates with the templates extra | Check escaping and missing dependencies with the installed template engine. |
| Experimental | Tasks and GraphQL extensions, HOPE 324 navigation with the experimental LSP build, bespoke applications and non-reference renderer targets | Exercise the actual packaged client on its target. A feature build cannot satisfy the default wheel's navigation check. |
| Deferred draft work | Multi-user stdio grants and revocation, independent recipient application distribution and rollback | Demonstrate actor identity and revocation per operation, and a verified recipient upgrade followed by safe restoration of application and data. HTTP revocation and switching the paired developer beta cover different operations. |
| Unsupported in the proposed scope | Sharing a trusted local stdio process between mutually untrusted users, automatic retries after an uncertain outcome, exposing arbitrary library objects and assuming every desktop, phone or cloud environment works | Use separate trusted processes, reconcile effects before another call, and explicitly select public values in a reviewed wrapper. Qualify each host before advertising it. |

Track [terminal acceptance](terminal-acceptance.md) and the
[installed first run](first-minutes.md) separately from simulated adapter
checks. A local offline installation on Linux cannot certify macOS or Windows.

## Which text governs

* Start at HOPE 0 and 1. The earlier corpus at
  `0e62d12b62575c3f23a3468f9e1c27cf48316d3f` preserves the numbered
  inventory of parent `3f176a0e14584ae7a685a4b2f5ccaa265b9ffac1`,
  the direct child of
  `5604e05c2b6c2daac9c13272efc9348bb518d591`. This adds 336 and terminal
  cross-references without losing storage and uniqueness decisions.
  Both descend from the previous roadmap reference at `46d8a47`.
* Read the independent execution draft and its research at
  `3b10d5da785d55a56312d24a0edc32c9f85c9bb9`. It separates the executing
  owner, selected operation and interaction. A destination change cannot
  silently transport live objects or replay an interrupted operation.
  Retain the local path. No cloud or remote proxy work follows from this.
* The time and shared-private-application drafts remain distinct proposals.
  The record relationships file points to 335. Exclude it and all category
  symlinks from counts. The five local drafts at 0e62d12 have the
  same canonical bytes as the earlier draft snapshot at d60f61b. They await a champion
  and review. None has a permanent number or acceptance.
* Earlier HOPEs 2–10, 20 and 257 carry Hug 3 decisions that qualify older
  sketches. In particular use a single Rust workspace, explicit providers,
  ordinary annotations, omission-aware defaults, explicit test selection,
  visible final bindings and deliberate retry. Follow 8, 11 and 257 for
  style, participation and documentation. An old API example alone does
  not establish a compatibility requirement.
* The prior-art study tests field-level customization and independent
  page composition. The development-practices notes call for stable
  descriptions, separate public shapes and evidence for interrupted writes.
  The execution research distinguishes submitting work from receiving
  a result. These are sources of test ideas. Keep measured results separate.

## Nine topics, five working drafts

| Topic | Decision and proposed scope |
| --- | --- |
| Interactive Python objects | Draft **Interactive Python Objects**. A single trusted Python owner keeps live bindings and resolves explicit argument references. Reject stale references, bound resources and separate review from Run. |
| MCP | Draft **MCP Interfaces**. Review individual tool selection and actor scope, reuse binding and projection, deny local object handles. Existing local commands alone cannot define the transport contract. |
| Type resolution | Consolidate under 303–305 and 328. Clarify in 304 that supported adjacent stubs contribute before example checking, while live reconciliation can still refuse entry. Add precedence and unresolved-evidence examples to 328 after review. |
| Semantic results | Keep public filtering in 317 and display conventions in 311. The objects draft covers private bounded adapters and deliberate evaluation. Propose an additional 311 acceptance exercise for keyboard access to sample rows and image alternatives. |
| Composable operations and source | Draft **Python Operation Export**. 309 composes interfaces. Python expressions must independently preserve result dependencies, ordering and mutation. Avoid replay on preview or save. |
| Library adaptation | Apply 328, 313 and 333. Present an explicit choice when several conversions would change meaning. Extend 319 review examples to show changed origin, selected overload, wrapper and output conversion. |
| Standalone distribution | Draft **Standalone Application Distribution**. 321 installs Hug and 322 describes portable source. A recipient with no development environment needs separate relocation, license, recovery and offline-launch evidence. |
| Workspace discovery | Apply 303, 328, 329, 330 and 336. Preserve named targets and current project defaults. Propose a 329 journey from an empty directory to an installed class and back without granting authority. |
| Executable verification | Draft **Executable HOPE Verification** as Process. Govern the evidence mechanism separately from the application examples and interface checks in 320 and 327. |

## Decisions still requiring review

1. Require session approval per callable and revision. A previously reviewed
   receiver does not grant arbitrary member access. Review whether any
   property adapters can run automatically and what size and memory limits
   suit a long-lived session. Until decided, keep evaluation deliberate.
2. A cancelled mutation may already have effects. Preserve uncertain outcome
   and expire references when the owner dies. Never infer durable idempotency
   from a token. Keep refresh, retry and author-approved replay distinct.
3. Decide how source export should handle non-reproducible or sensitive
   inputs. Prefer a named required input or explicit refusal. Do not recover
   secrets from a preview, history or an automatically captured example.
4. Keep independent evidence for renderer interactions, installed artifacts
   and performance. A widget check cannot prove an accessible native
   window. An adapter check cannot qualify a live MCP client. Shared-host
   timings cannot settle a dedicated reference-machine target.

See the dashboard's design conflicts for affected proposals, concrete
checks, files and outstanding work. The next useful verification is to
change a declaration, withhold approval and interrupt a mutation, then
observe binding, invocation count, public output and restored navigation.

## What the evidence can settle

A failed method can change its receiver before raising. A recovered
program therefore stops at the last completed step. Review the shorter
program independently. A one-time write also blocks creating a reusable
function from that history. The export checks exercise both refusals
and replay a reviewed function with changed arguments.

Two draft requirements still lack implementations. The local MCP host
cannot revoke an actor’s grant between listing and calling a tool. The
portable builder creates fresh output and removes failed builds, but
does not activate an upgrade or roll back a launcher. The report keeps
these gaps visible alongside passing local and packaging checks.

A browser once exposed the expected swatches to its accessibility tree
while a capture showed only white. Retain the failed capture, repeat the
interaction and inspect both files. The [verification guide](hope-verification.md)
explains how to attach host observations without declaring a manual pass.
