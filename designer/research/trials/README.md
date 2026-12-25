# Fifteen-minute board trial · observer guide

These are instructions for gathering evidence. No human timings or
deployment results are included. The kit extends [Hug's offline study](../../../research/usability/README.md)
and [scripted maintenance rehearsal](../layout-edits.md). The scorer
uses Python 3.11+ and the standard library. It never launches an app.

See the separate [three-path reference rehearsal](equivalent.md) for
installed Hug, hug designer and Django parity checks. Do not give the
solutions to participants before a first-exposure trial.

## Prepare equivalent tasks

Use the [cards](cards.md) offline. Reveal only the first task, then one
request at a time. Start each arm in an empty directory. Pin the wheel
digests, interpreter, browser, operating system and tool versions in a
separate run log. Supply clean environments, local packages and equally
scoped offline reference material without a solution. Disable network
access except loopback. Provide two independent browser profiles, the
same editor, normal accessibility aids and identical fictional data.

| Arm | Allowed tools |
| --- | --- |
| `hug` | Hug and the usual editor, including local CLI help. |
| `designer` | The same Hug plus the optional designer. Record where a task requires code. |
| `django` | Django, its normal template and static file tools, SQLite and a management command for the reader. |
| `visual` | One preselected offline visual product plus its normal code extensions. Record the product and version separately. |

Verify equivalent behavior on a disposable reference implementation in
each arm before making comparisons. Use one shared reader with a default
limit of 20 callable from the command line, the same server-side checks
and the same failures. Include the reader in the task brief for **every**
arm. If a feature is missing, report the gap and retain the attempt.
A prototype that lacks equivalent behavior cannot support speed claims.
Do not pool different visual products or versions in a single score run.

Record prior scripting, framework and visual-tool experience. Balance
order within experience groups and rotate arms on return. A participant's
first board starts as `first`, later empty-directory attempts as `repeat`.
For maintenance from a supplied working copy use `reference` in a separate
record and skip build scoring. Treat paired differences as exploratory
because the participant has learned the task. Report each arm's missing
and incomplete cases. The scorer supplies descriptive statistics only.

Get consent, choose a deletion date, assign random study IDs and store
private copies of [record.toml](record.toml) outside the repository. Keep
names, credentials, prompts, source and free-text notes out of records.
Use `unaided` for independent humans and `assisted` after facilitator help.
A human using AI belongs in `human_ai`. Autonomous model runs use `agent`,
automated rehearsals `scripted`. Pin the model, prompt and tools for AI
comparisons, recording token counts where available. Never relabel a
rehearsal as human evidence. Keep incomplete attempts if someone times
out and honor withdrawals.

## Build and measure

Record Python setup and package installation separately. Use a monotonic
timer from card reveal including reading, corrections, restarts, verification
and fixture time. Record `interface_s` when a working local form first
accepts input on the actual app and `post_s` on the first submitted post
verified across restart. A synthetic preview earns neither. Record
`elapsed_s` through all checks. Mark progress at 300 seconds and allow
900 seconds for the local exercise. Record `timeout` if unfinished,
`fail` for demonstrated incorrect behavior, `stopped` for interruption
and `unverified` when the observer cannot establish the outcome.

Only mark `pass` with all seven observed check codes. Missing evidence
stays missing. The scorer trusts these observations.

| Code | Evidence |
| --- | --- |
| `validation` | Clean start. Bad email and whitespace rejected live and by the server without scripts. Draft retained and zero writes. |
| `submit` | One write. Sender email retained. Message empty and focused, with no immediate error. Reload produces no duplicate. |
| `restart` | Stop and restart. The saved post remains in durable storage. |
| `privacy` | Neither visible nor hidden public rows, partial responses or reader output contain the fictional address. |
| `paging` | Add 20 records after the first. Walk 20 + 1, newest first, with no gap or duplicate. Reader command returns 20. |
| `draft` | A second browser sees a new post after the next successful poll. Its draft, focus and older position survive. Test manual refresh without scripts. |
| `retry` | Simulate one read failure after commit. Retry the read, count exactly one write and keep the new draft. |

For each arm prepare an observer-only seed operation that inserts 20
timestamped messages with distinct sequence numbers and a one-shot
reader failure switch. Apply them at the same points. Keep those helpers
separate from the maintained application. Rehearse the checks using
the [Hug board tests](../../../tests/test_board.py) and
[browser tests](../../../browser_tests/test_board.py). Time only equivalent
work and document any non-equivalent cases.

## Maintenance, learning and review

Allow ten minutes per block. Run edits 1–2 immediately, then 3–5 and 6–10
after 24–48 hours. For edits 2, 5 and 10 record the individual interval
`elapsed_s` from reveal through verification and `cumulative_s` across
all edits so far, excluding the visit gap and separate reviews. Require
the requested change and retained behavior. At 2 verify ten visible
and twenty via the reader. At 5 confirm column order and privacy. At 10
verify five via the reader, ten visible, no polling and immediate refresh
on success. Record any extra preview and correction cycles using
[Hug's observer procedure](../../../research/usability/README.md#observer-only--repeated-layout-work-hope-313).

Run a separate five-minute repair after edit 2 and again on return. On
fresh copies rename the message input, leaving the stored column unchanged.
First leave a stale clear target, then a stale focus target. Alternate
the order across participants. Record diagnosis, change and verification
durations separately. Require one write after correction, none for invalid
input and the same quiet reset. Use equivalent defects on other stacks.

At build and each checkpoint count nonblank maintained code and configuration
lines separately, including generated files developers must keep. Exclude
vendor assets and disposable output. Record distinct deliberate choices,
failed verification attempts and newly needed concepts in that task.
Ask the developer to explain each new concept and count it once, even if
used repeatedly. Agree on categories before the session. A missed or
unobservable measure remains blank.

A separate reviewer gets the actual diff and tests before execution.
Score one point each for correctly predicting who can read, which fields
leave storage, where writes occur and whether refresh can repeat a write.
Record time, `correct` out of four and `missed_critical` for any missed
denial or exposure. Use a disposable change that exposes email in the
reader despite a visually identical table to challenge the reviewer.
A critical miss fails review regardless of speed. Keep this separate
from the builder's technical result.

## Optional deployment study

The local trial ends offline. For a separate authorized exercise start
a fresh record and clock, including Python setup, installation and the
local task. A private loopback proxy uses `proxy` and cannot earn a
provider time. Only use `provider` with an approved test destination,
access policy and durable storage. Record nonoverlapping account setup,
configuration, deployment and verification durations, plus `total_s`
from the first setup step through verified service. Record explicit zero
for an already prepared stage and report all exclusions. Never infer
permission to publish from a trial.

A deployment pass needs the full local pass plus `approved` for deliberate
authorized launch, `access` for rejected unauthorized direct reads and
writes without effects, `restart` for persistence and expired old sessions,
and `cleanup` after teardown. Cleanup is outside the verification clock.
Only a verified provider trial can count toward 900 seconds.

## Score privately

From the repository root pass one or more private records. No arguments
returns an empty JSON array. Run the scorer separately for each fixed
comparison. Share aggregates only after checking for identifying small
groups.

```sh
python -I designer/research/trials/score.py /path/to/private/records/*.toml
python -IB -m unittest discover -s designer/tests -p test_trials.py
```

The report groups attempts by stack, mode, starting point and destination.
Each stage shows statuses and medians with sample counts for completed
work. First-interface and persistent-post milestones also include partial
attempts. Reviews show all observed predictions and a separate critical
miss count. Target fields count completed attempts within the limit.
A null count means no completed sample. Never infer a pass from an
unmeasured task or compare medians without reporting failures.
