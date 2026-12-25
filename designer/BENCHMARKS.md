# Measuring the editing loop

Use the [installed pair checks](tools/README.md) first. Capture both
revision and artifact identities. Run one timed workload at a time on
an otherwise idle host. Keep build, install and browser setup times
separate. A local warm result cannot establish a cross-platform budget.

| Question | Driver and method | Current evidence |
| --- | --- | --- |
| How soon does the editor return a form? | [Startup](benchmarks/startup.md) launches a fresh process, fetches assets and requests a target from a 100-file project. | One early 100-run batch. By name, p50 35.35 ms and p95 50.40 ms. Project p50 36.00 ms and p95 53.62 ms. First label preview p95 1.08 and 1.11 ms respectively. Browser interaction excluded. |
| When can a person see, edit, undo and reopen? | [Chromium](benchmarks/browser.md) checks observable DOM outcomes and paint opportunities for 2, 100 and 1,000 fields. | Smoke runs only. Repeat on a reserved machine before setting a regression threshold. |
| Can a developer build and later change a board? | [Trial kit](research/trials/README.md) defines equivalent tasks, scoring, comparison groups and consent. | [Maintenance rehearsal](research/layout-edits.md) is scripted. There are no human five-minute creation or fifteen-minute deployment results. |

The startup numbers predate separate layout scripts. Update the asset
list and rerun before comparing new versions. Add large nested pages,
repeated external edits, memory over time and long drag interactions.
Track p50, p95, spread, sample sizes and timed-out attempts. Validate
any proposed regression threshold on repeated independent runs and include
the workload with every result.
