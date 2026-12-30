"""CPU-only frozen completion protocol. No execution in the model process."""

import difflib
import hashlib
import json
import os
import random
import re
import sys
import time
from pathlib import Path

ARMS = {
    "python": """Use argparse (python app.py N) and FastAPI app (uvicorn app:app). Share the calculation. Use from fastapi import FastAPI, Body and @app.post('/total') with n: int = Body(..., embed=True). Print CLI result only under if __name__ == '__main__':.""",
    "plain": """Hug 3 runs def total(n: int) -> int via hug run app.py total N and hug serve app.py. It parses n, prints the return and serves POST /total automatically.""",
    "guided": """Hug 3 runs def total(n: int) -> int via hug run app.py total N and hug serve app.py. It parses n, prints the return and serves POST /total automatically.
Guide: Write one plain typed Python function. Keep domain rules explicit. Return the result once. No printing, decorators, imports, main block or adapter code.""",
}
TASKS = {
    "pots": [
        "A nursery fills trays. Return the number of trays for n pots, rounding up to groups of 6."
    ],
    "museum": [
        "A museum sells tickets. Return n times 4 dollars.",
        "Children's day: the first ticket is free for any positive group.",
        "Change price to 5 per paid ticket.",
        "Add a flat $3 booking fee for a nonempty group.",
        "Waive only the booking fee for groups of 10 or more.",
        "Move that waiver threshold to 12 inclusive.",
        "Cap total at $80.",
        "Return -1 for more than 40 tickets before pricing.",
        "Allow up to 50 instead.",
        "Raise cap to $90.",
        "Repair: exactly 12 must pay the fee too. Waive it only above 12.",
    ],
    "storage": [
        "Convert n minutes of footage to the number of 10-minute storage blocks, rounding up.",
        "Use 8-minute blocks instead.",
        "Add two backup blocks even for zero minutes.",
        "Do not add backups at zero, return zero there.",
        "Add one extra index block above 60 minutes.",
        "Start indexing at 60 inclusive.",
        "Reject above 180 minutes by returning -1.",
        "Extend limit to 240 inclusive.",
        "Use three backup blocks instead of two.",
        "Change block length to 12 minutes.",
        "Repair: index only above 60. Exactly 60 has no index block.",
    ],
}


def schedule(pilot):
    rng = random.Random(774 if pilot else 775)
    rows = [
        (t, a, i, m)
        for t in (["pots"] if pilot else ["museum", "storage"])
        for a in ARMS
        for i in range(3 if pilot else 1)
        for m in ([0] if pilot else [0, 1])
    ]
    rng.shuffle(rows)
    return rows


def generate(root, pilot, initial=0):
    import torch
    import transformers

    torch.set_num_threads(10 if pilot else 4)
    states = {}
    loaded = net = None
    for edit in range(1 if pilot else 11):
        for model in [0] if pilot else [initial ^ (edit >= 3)]:
            batch = [r for r in schedule(pilot) if r[3] ^ (edit >= 3) == model]
            if model != loaded:
                del net
                folder = Path(os.environ[("SMALL", "LARGE")[model]])
                tok = transformers.AutoTokenizer.from_pretrained(
                    folder, local_files_only=True, padding_side="left"
                )
                net = transformers.AutoModelForCausalLM.from_pretrained(
                    folder, local_files_only=True, dtype=torch.bfloat16
                ).eval()
                loaded = model
            prompts = []
            for row in batch:
                task, arm, rep, builder = row
                msg = (
                    'Write complete app.py only, no explanation. CLI and HTTP POST /total JSON {"n": 4} must each output a single integer (JSON number for HTTP). n is nonnegative.\n'
                    + ARMS[arm]
                    + "\nApply requirements in order, later changes override earlier ones:\n"
                    + "\n".join(TASKS[task][: edit + 1])
                )
                if edit:
                    msg += "\nPrevious app.py to update:\n" + states[row]
                prompts.append(
                    tok.apply_chat_template(
                        [{"role": "user", "content": msg}],
                        tokenize=False,
                        add_generation_prompt=True,
                    )
                )
            x = tok(prompts, padding=True, return_tensors="pt")
            seed = 3100 + edit * 2 + model
            torch.manual_seed(seed)
            start = time.monotonic()
            with torch.inference_mode():
                answers = net.generate(
                    **x,
                    max_new_tokens=256,
                    do_sample=True,
                    temperature=0.35,
                    top_p=0.95,
                    pad_token_id=tok.pad_token_id,
                )[:, x.input_ids.shape[1] :]
            elapsed = time.monotonic() - start
            for row, prompt, ids in zip(batch, prompts, answers.tolist()):
                task, arm, rep, builder = row
                if tok.eos_token_id in ids:
                    ids = ids[: ids.index(tok.eos_token_id) + 1]
                raw = tok.decode(ids, skip_special_tokens=True)
                match = re.search(r"```(?:python|py)?\s*\n(.*?)```", raw, re.DOTALL)
                src = (match[1] if match else raw).strip() + "\n"
                diff = list(
                    difflib.ndiff(states.get(row, "").splitlines(), src.splitlines())
                )
                states[row] = src
                key = f"{task}-{arm}-{rep}-{builder}-{edit}"
                (root / (key + ".txt")).write_text(raw)
                (root / (key + ".py")).write_text(src)
                print(
                    json.dumps(
                        {
                            "key": key,
                            "model": model,
                            "seed": seed,
                            "batch": len(batch),
                            "seconds": round(elapsed, 3),
                            "input": len(tok.encode(prompt)),
                            "help": len(tok.encode(ARMS[arm])),
                            "guide": len(tok.encode(ARMS[arm][len(ARMS["plain"]) :]))
                            if arm == "guided"
                            else 0,
                            "output": len(ids),
                            "cached": 0,
                            "tools": 0,
                            "retries": 0,
                            "files": int(any(l[0] in "+-" for l in diff)),
                            "lines": sum(l[0] in "+-" for l in diff),
                            "sha256": hashlib.sha256(src.encode()).hexdigest(),
                        }
                    ),
                    flush=True,
                )


if __name__ == "__main__":
    generate(
        Path(sys.argv[1]),
        sys.argv[2] == "pilot",
        int(sys.argv[3]) if len(sys.argv) > 3 else 0,
    )
