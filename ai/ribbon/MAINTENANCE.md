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

## Secondary line tool experiment

After seeing frequent failures to preserve adapters, we ran a separate,
exploratory maintenance arm with the same two frozen models and two tasks.
This change to the tools was made after the first runs began. Do not pool
the studies or use this arm to claim a preregistered comparison.

The [line agent](patch_agent.py) gets a numbered read of the passing file
and can request another read, a test or a one-line replacement. The first
line of each response is parsed as a tool call. The host accepts one
printable JSON string, never evaluates tool syntax, returns the file again
and runs a sandboxed public test. Two calls of at most 40 generated tokens
each, including any unused output, are available. The random order spans
all ten steps. Guide means the extra cue in the guided prompt, not the
entire repository guide. The model does not have shell access.

Use the same environment and a separate scratch directory P.

```sh
mkdir -p "$P/study"
for i in 0 1; do
  "$MODEL_PYTHON" ai/ribbon/patch_agent.py "$P/study" "$i" > "$P/$i.jsonl" &
done
wait
"$JUDGE" ai/ribbon/score_maintenance.py --patch "$P" > "$P/score.json"
python -IB -m unittest discover -s ai/ribbon
```

The line tool accepted 13 of 240 calls. The models requested 59 reads and
32 tests. Another 68 calls failed JSON quoting, 46 selected a nonexistent
line and 22 used an unrecognized command. No final file passed the hidden
checks in any of the three arms. The conventional agent spent 25,718
tokens, plain Hug 15,854 and guided Hug 18,274 on 40 independent snapshots
each, including repairs. There is no cost per successful change for these
runs. This exposes difficulty with the tool format and budget. It cannot
rank frameworks or predict how people or larger agents would fare.

## Observations on the merged baseline

Hug 3.0.0a2 from b1e863f6, FastAPI 0.170.4 and uvicorn 0.58.0 were
installed in the moderator environment. The models were Qwen2.5-Coder
Instruct 0.5B and 1.5B. We retained the same moderator environment for
both tool experiments. Costs include all attempts within each row. A dash
means no success, so there is no finite unit cost.

| Whole file | Stack | Pass | Four cell counts | Attempts | All tokens | Tokens per pass |
| --- | --- | --- | --- | --- | --- | --- |
| generation | python | 0/4 | 0, 0, 0, 0 | 8 | 4042 | — |
| generation | plain | 0/4 | 0, 0, 0, 0 | 8 | 3597 | — |
| generation | guided | 1/4 | 0, 1, 0, 0 | 8 | 2844 | 2844 |
| recovery | python | 0/4 | 0, 0, 0, 0 | 8 | 3792 | — |
| recovery | plain | 0/4 | 0, 0, 0, 0 | 8 | 2773 | — |
| recovery | guided | 0/4 | 0, 0, 0, 0 | 8 | 3082 | — |
| maintenance | python | 0/40 | 0, 0, 0, 0 | 80 | 38093 | — |
| maintenance | plain | 1/40 | 1, 0, 0, 0 | 79 | 29381 | 29381 |
| maintenance | guided | 0/40 | 0, 0, 0, 0 | 79 | 31338 | — |

| Per pass | Input | Output | Cache | Tool | Guide | Retry | Inference seconds | Changed file writes | Changed lines |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| generation guided | 1622.0 | 1222.0 | 0.0 | 294.0 | 264.0 | 1747.0 | 8.0 | 72.0 | 126.32 |
| maintenance plain | 15337.0 | 14044.0 | 0.0 | 4715.0 | 0.0 | 16752.0 | 67.0 | 898.0 | 1456.09 |

Only the smaller model passed any hidden checks. Guided generation
passed on banners after a repair. Plain maintenance passed on crates at
step four. Both answers added a public helper and an unnecessary file read.
We would reject both in review. Numeric correctness alone does not establish
safe exposure, preservation of scope or maintainability.

For each nonzero row, omitting its one successful cell leaves no successes.
The observed maintenance range was zero to one success per ten changes per
cell. The repeated edits share templates and models, so treating them as
independent would understate uncertainty. There is no useful ranking or
evidence of dramatic savings. The line experiment above also left every
unit cost undefined. Raw prompts and files remain private.
