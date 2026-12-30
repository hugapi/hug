# Fresh-start maintenance trial

Keep the [earlier results](RESULTS.md). This trial isolates three jobs. Generate
a new app, recover a deliberately broken multiplication or maintain a passing
one. Each maintenance snapshot starts from a freshly verified app at the
previous step. A failure cannot poison later edits. Both projects change
one price or fee on each of ten steps. They test narrow arithmetic edits,
not a representative sample of software or proof of human comprehension.
The two price schedules are closely related. Do not treat 40 edits per stack
as 40 independent projects.

Use the same two local base models, tokenizers, CPU inference environment,
arm cards, moderator dependencies and bubblewrap limits as [the earlier
protocol](README.md). The new arms keep shared logic in argparse and FastAPI
or use a typed Hug function with and without the fixed guide. Tools are
orchestrated. Each agent reads app.py, writes a complete replacement and
receives a public CLI and HTTP smoke result for n=2. Failure permits one
repair using the failed file and a terse diagnostic. These are small local
coding loops. They cannot choose shell commands or inspect the private oracle.
The moderator checks ten different values over CLI and POST after generation.
Only the isolated moderator executes proposals. A single wrong answer, crash
or timeout fails that snapshot. Keep failed outputs private.

Set SMALL, LARGE, MODEL_PYTHON and JUDGE to absolute paths. Use the clean
judge interpreter with Hug, FastAPI and uvicorn, separate from inference.
From the repository root, with a new private output directory D, run

```sh
umask 077
mkdir "$D/study"
export HF_HUB_OFFLINE=1 OMP_WAIT_POLICY=PASSIVE PYTHONDONTWRITEBYTECODE=1
"$JUDGE" ai/ribbon/check_judge.py
for i in 0 1; do
  "$MODEL_PYTHON" ai/ribbon/maintenance.py "$D/study" "$i" > "$D/$i.jsonl" &
done
wait
"$JUDGE" ai/ribbon/score_maintenance.py "$D" > "$D/score.json"
```

The generator records shuffled batches, seeds and the 256-token limit per
attempt. Read input and generated output are additive. Guide and tool text
are standalone tokenizations already included in input. Retry counts both
input and output on the second attempt. No cross-request cache or separate
reasoning channel. Time is batch inference wall seconds allocated equally
among active rows, excluding initialization, tokenization and verification.
File counts measure changed writes and lines count additions plus removals
against the previous file per attempt. Failed attempts remain in all costs.
No success means undefined cost. The four cell counts are ordered by model
size then crates and banners. Compare the range of cell results before
drawing conclusions. Do not infer a savings rate from this experiment.
