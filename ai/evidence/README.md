# Local completion pilot, 29 December 2026

These are [checkpoint records](local-completions.jsonl) for two local
models. Neither model could run tests, use tools or ask for clarification.
No humans participated. Each of three small commands uses the same
role, range and append pattern with different names and limits. Those
tasks were held out from the guide. They are closely related and offer
little evidence about other domains or real access control.

## Recompute the tables

From the Hug root, use a private home-backed temporary directory.
The schedule generator only uses the model names, task keys, arms,
repetitions and seed to determine the order.

```sh
export TMPDIR="$HOME/.cache/hug-trials"
mkdir -p "$TMPDIR"
a=Qwen3.6-35B-A3B-Q4_K_M
b=Qwen3-Coder-Next-Q4_K_M
python -I ai/trials.py plan "$a" "$b" --seed 301 > "$TMPDIR/plan.json"
python -I ai/checkpoints.py "$TMPDIR/plan.json" --evidence completion \
    < ai/evidence/local-completions.jsonl > "$TMPDIR/groups.json"
```

The 72 groups retain the builder, editor, task, arm and checkpoint.
Each covers three repetitions. The initial builder also attempted edit 2.
The other model took over for edits 5 and 10. The moderator bundled
intervening test cards into the checkpoint requests. Files touched counts
changed snapshots of the single application file. Confidence is a
self-report from 1 to 5, missing for some invalid responses. Times are
wall seconds per request including queueing, with eight concurrent
requests sharing two CPU servers. Cached prompt, uncached prompt and
generated tokens are separate. Zero microdollars reflects local inference
without API billing and excludes electricity and equipment costs.

The digest identifies the source snapshot. A failed patch can leave the
previous snapshot in place for the next request. Format errors count as
failures even if the previous version would pass. A behavior failure
means at least one CLI probe failed. The probes stop on first failure
and check exit status, response and the expected ledger. They cannot
establish freedom from other side effects. Raw completions and model
weights are excluded. The records allow recomputing summaries. Checking
the underlying behavior again requires retained private snapshots or
new inference.

## Repeat with local models

The exact frozen prompts, revision 2 guide and scoring inputs are in
Hug commit `d9f90868b9ce8bcb1441cdb83cd334c9839f5e09`. Use that
revision in a separate checkout to repeat the pilot. The oracle used
Python 3.12.16 and a Linux x86-64 Hug wheel built from `fecbabd6`
(SHA-256 `f762c880fad1f165632e994608beeee238ca6079ff361b6754f220c9106cae81`).
The two GGUF files in command order had SHA-256 digests

- `4ac6a06bce551257267f49ad2226f8671a22519ccc1a4dde9d5b433d1f2a410d`
- `45a41e10dcf61d287ebd6ce52e25be11e3e65aff40c6d6d758186eddea1a9e96`

Use two dedicated local llama.cpp servers (pilot build 448147d),
each with its corresponding preexisting weights. Use a private socket
directory and disable networking. For each server substitute its
weight path, socket path and name below. The pilot assigned models
by launch order and socket. Current runs also require matching server
aliases and check each response. Adding an alias helps detect a swapped
socket but cannot authenticate the weights. Verify the files separately.

```sh
llama-server --offline --no-repack --no-webui --no-mmproj \
  --host "$socket" -m "$weights" --alias "$name" -t 5 -tb 5 \
  -c 12288 -np 4 --reasoning off --no-warmup --no-slots
```

Run from a clean disposable venv with the selected Hug wheel installed.
The moderator directory must be new. Use `--resume` only with unchanged
inputs and trusted moderator records. The scorer needs Linux, bubblewrap,
prlimit, working unprivileged namespaces and a system Python under /usr.
It mounts the system runtime and venv read-only, unshares the network
and uses ephemeral storage for the working directory. Use a disposable
machine without secrets for untrusted submissions. Never run them in
the project. A namespace alone cannot protect against all hostile code.

```sh
python -I ai/local_trial.py "$TMPDIR/study" \
  --socket "$TMPDIR/a.sock" --model "$a" \
  --socket "$TMPDIR/b.sock" --model "$b"
python -I ai/local_score.py "$TMPDIR/study" --execute-isolated > "$TMPDIR/new.jsonl"
python -I ai/checkpoints.py "$TMPDIR/study/plan.json" --evidence completion \
  < "$TMPDIR/new.jsonl"
```

Temperature was 0.4, with seeds derived from 301, schedule index and
checkpoint. The limits were 512 output tokens for full files and 256
for patches. Scheduling and hardware can change outputs. The pilot
brief used “print” while Hug's calling convention requested a return
value. It left the exit status for denials implicit and didn't explicitly
label earlier changes at handoff. These ambiguities could affect arms
differently. The next protocol clarifies them and bounds captured output.
Keep its results separate. No pilot result measures the revised guide.
