# Measuring the cost of a working change

The scorers read usage records offline. Only the optional
[local driver](evidence/README.md) requests model completions. It uses
explicit local sockets and has no billing integration. A future paid experiment needs separate authorization and
an enforced account cap. Pin the model snapshot, agent, tools, guide digest,
wheels, baseline dependencies, fixtures, context limit and stopping rule.

Use the shipping and workshop examples for guide development. For a pilot
use the board and an unseen Python utility. Start from fresh sessions,
preinstall dependencies, randomize order and hide acceptance tests and
reference implementations. Give each stack equally scoped offline help.
Use the same behavior brief. Run three repetitions of each task on a
well-guided conventional stack, plain Hug 3 and Hug 3 with the pinned guide.
Django is the board reference. Choose the utility baseline before running.
Use designer/research/trials/cards.md for the board, revealing one edit
at a time. Check behavior independently of selector names and code shape.
Include denied submissions, draft retention, privacy, pagination, restart,
recovery, edits 2, 5 and 10 and the final repair. Record initial build and
maintenance separately. Never count copied solutions as agent builds.

Run `python ai/score.py < runs.jsonl` with one row per trajectory,
including terminated and failed attempts. This synthetic example illustrates
the format.

```json
{"model":"sim","task":"board-build","arm":"guide","trial":1,"passed":false,"uncached_input":10,"cached_input":3,"output":2,"microdollars":0}
```

Use disjoint input counters. Include the guide, prompts, tool responses,
reasoning where metered, retries and verification in totals. Keep wall time,
review effort, versions and reasons for failure separately. Report all
attempts, passes and summed tokens divided by passes per arm and task.
Zero passes has no finite score. Check matching trial sets before comparing.
A pilot can reveal a loss. It cannot establish a general advantage. Repeat
with held-out tasks, multiple model families, a simple HTTP-only control,
equal correctness gates and uncertainty intervals before claiming savings.

## Offline authoring protocol

The [driver](trials.py) reserves three small CLI tasks for evaluation.
Their common shape controls scope. They are held out of the guide and
are public fixtures, so keep the repository and key out of model sessions.
The role argument simulates an already authenticated identity. Never
trust such a flag in a real application.

In a disposable environment with Hug installed, set TMPDIR to a private
home-backed directory. From the repository root run

```sh
python -I ai/trials.py plan model-A model-B --seed 301 > "$TMPDIR/schedule.json"
python -I ai/trials.py rehearse > "$TMPDIR/reference.jsonl"
python -I ai/trials.py kit "$TMPDIR/packets" --seed 301
python -I -m unittest discover -s ai/tests -p test_trials.py
python -I ai/controls.py
```

Replace placeholders with fixed model snapshots in an authorized study.
The plan has 54 trajectories for two models, three tasks, three arms and
three repetitions. Use fresh offline workspaces. Give only the brief, one
card at a time and the appropriate command convention. Plain Hug uses
`hug run NAME ROLE UNITS` with file.py. Guided Hug adds `hug init --agents`
and the guide. Conventional Python uses `python -I file.py ROLE UNITS`
with argparse. No third party web stack is needed for a CLI.
Use equivalent local API documentation. Pin Python, Hug, tool budgets,
temperature, time limit and the guide digest in the moderator record.
Complete cards 0 through 2 with the builder. Start a fresh session for
the named handoff model at card 3 with only the working tree, original
brief and completed requirements. Freeze edits 0, 2, 5 and 10. Card 5
changes the inclusive threshold. Keep test-only edits in the history.

Run `verify(root, app, arm, phase)` from the driver on reviewed disposable
copies under isolation. It executes commands, so never point it at an
untrusted checkout. Record failed and timed out builds. For each checkpoint
store builder, handoff, trial, phase, arm, correctness, elapsed seconds,
changed file count from the diff, confidence (1–5 before testing), token
counters and actual microdollars. Use separate score.py inputs for each
phase and handoff direction, with model set to the current editor. Preserve
raw time, file count and confidence alongside the cost report. Reconcile
each run against the schedule and report missing rows before comparison.
Never fill unmeasured token use with zeros.

### Blinded review

Keep moderator.json private. Assign forms 1 through 6 in balanced blocks.
Give each reviewer only the three opaque folders of their form in the
numbered order and a blank answer.json per folder. Hide arm labels,
generation provenance and the key. Syntax can reveal argparse. Each
arm/task pair occurs once clean and once faulty across forms. The seeded
faults change authority, disclosure or equality. Record the packet folder
name, predictions, cited line, confidence and seconds before running code.
Freeze the first response before testing or repair. Time the further
threshold change independently and have the moderator verify its boundary
and denial cases. Record edit_passed and files_touched. Use one JSON line
per answer and one input file per reviewer.

```sh
python -I ai/trials.py grade "$TMPDIR/packets/moderator.json" < answers.jsonl
```

Report accuracy separately for role, response, persisted data and write
destination. Distinguish bug detection on seeds from false alarms on clean
controls. Check cited lines manually. Compare paired maintenance success,
time and confidence separately. Use fresh independent submissions for an
actual model comparison and have a moderator verify the keys again after
seeding. The supplied packets and rehearsal use handwritten references.
Both Hug arms deliberately use identical Python. Rehearsal writes reference
snapshots and runs nine CLI probes at four checkpoints in each trajectory.
Its elapsed time measures the harness. It cannot measure generation speed,
guidance benefit, human understanding or handoff quality.

The [negative controls](controls.py) count snippets with any advisory.
They include deliberate adapters and a known-public record. Report each
warning. This small authored set includes tuning cases and cannot estimate
a population false-positive rate.

For the complete matrix run
`python -I ai/checkpoints.py "$TMPDIR/schedule.json" < agent.jsonl`.
Each JSONL row copies model (original builder), handoff, trial, arm and
task from its scheduled run and includes evidence set to "agent", edit
(0, 2, 5 or 10), seconds, files_touched, confidence, passed and the four
usage counters above. Use disjoint intervals ending at each checkpoint.
The scorer rejects missing or duplicate cells and keeps the actual editor
separate from the builder. Score human forms only with trials.py grade.

### Local evidence on 29 December 2026

[Reference results](rehearsal.json) cover 27 synthetic trajectories and
108 passing checkpoints with guide revision 3. The moderator test distinguished all nine faulty
packets from nine controls. On 14 labelled acceptable snippets three
warnings affected two files (14.3% of this set). One intentional conversion
and one projection were flagged as wrappers. The projection also raised
a possible exposure question. The initial examples audit surfaced a
constructor, an explicit policy predicate and a SELECT query. The rules
now distinguish those cases. After tuning and sharing the Household Clock
name validation, scanning 71 example files raised six nesting questions.
Those examples have no independent quality labels. The [offline pilot](evidence/README.md)
records local model completions. No human participants were contacted.

### Fixed-prompt pilot with guide revision 2

Each checkpoint cell counts passes out of 18. Each row covers two
builders, three tasks and three repetitions. Format failures are included
in those denominators. The last column sums them over all four checkpoints.

| Arm | Build | Edit 2 | Edit 5, new model | Edit 10 | Format failures / 72 |
| --- | ---: | ---: | ---: | ---: | ---: |
| Plain Hug | 6 | 5 | 5 | 2 | 17 |
| Guided Hug | 3 | 2 | 2 | 1 | 17 |
| argparse | 6 | 6 | 6 | 6 | 14 |

Guided Hug passed fewer cases at every checkpoint in this small pilot.
In an exploratory check after the initial builds, HFR011 matched 15 of 15
failed guided builds and 11 of 12 failed plain builds. Printing a value
then returning it can double the output. The brief asked for printing
while the Hug instructions requested returning. This confound, patch
failures, repeated tasks and the lack of feedback limit interpretation.
The result prompted a new example in the manual, an advisory and clearer
guidance in revision 3. The pilot offers no evidence of improvement.

Use [the reproduction instructions](evidence/README.md) to rescore the
216 records, or run [local_trial.py](local_trial.py) with two local
servers and [local_score.py](local_score.py) in a disposable environment.
Never pool this evidence with autonomous agent or human results.

## Ribbon World · local CLI and HTTP study

The [protocol](ribbon/README.md), [failure-inclusive results](ribbon/RESULTS.md)
and [sanitized rows](ribbon/runs.jsonl) cover a separate nursery pilot and
two multi-interface utilities through ten edits. The handoff swaps two sizes
of one model family. Compare creation and maintenance separately. These
fixed-prompt completions do not measure human understanding, distinguish
the impact of each line of guidance or establish productivity savings.
