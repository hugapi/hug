# Working on Hug 3

Start with FOUNDATION.md. Before changing a milestone, read the relevant
sections of ROADMAP.md and IMPLEMENTATION_STATUS.md.
Use accepted HOPEs at the revision linked there. Record design decisions
and keep evidence current. This is a greenfield Rust framework for ordinary
Python functions. No dependency on Hug 2 behavior.

- Keep domain rules, authority, data exposure and effects visible in the application.
- Prefer a concrete example and existing Python conventions. Remove repetitive plumbing.
- Keep static tools import-free. Never invoke handlers for discovery, validation or previews.
- Test success, denial and failure. Preserve actionable diagnostics and keyboard use.
- Check formatting, lint, relevant Rust and installed-wheel tests per CONTRIBUTING.md.
- Before handoff, inspect the diff for hidden policy and unnecessary layers. Report untested claims.
- Never commit credentials, generated distributions or workstation paths.

## Integration

Local `hug3` is canonical. Use an isolated feature branch and linked worktree
per task. Sync committed hug3 before final verification. Request independent
integration-review and run combined regressions on the reconciled revision
before merge. One designated integration owner manages the canonical checkout
and merges. Rehearse beta candidates only from verified commits. Candidate
testing never authorizes activation, publication or remote changes.
