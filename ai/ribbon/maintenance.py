"""Batched local coding agents. Run with the inference interpreter and a separate judge."""

import concurrent.futures
import difflib
import json
import os
import random
import re
import subprocess
import sys
import time
from pathlib import Path

from trial import ARMS

ADAPTER = """
import argparse
from fastapi import FastAPI, Body
app = FastAPI()
@app.post('/total')
def post(n: int = Body(..., embed=True)):
    return total(n)
if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('n', type=int)
    print(total(parser.parse_args().n))
"""
TASKS = {"crates": (3, 7), "banners": (6, 4)}
POINTS = [0, 1, 3, 5, 6, 7, 9, 10, 11, 22]


def spec(task, step):
    rate, fee = TASKS[task]
    return rate + step // 2, fee + (step + 1) // 2


def starter(task, arm, step):
    rate, fee = spec(task, step)
    return f"def total(n: int) -> int:\n    return n * {rate} + {fee}\n" + (
        ADAPTER if arm == "python" else ""
    )


def check(path, arm, task, step, public):
    from judge import HTTP, run

    rate, fee = spec(task, step)
    points = [2] if public else POINTS
    cmd = ["python", "app.py"] if arm == "python" else ["hug", "run", "app.py", "total"]
    try:
        for n in points:
            if run(path, cmd + [str(n)]) != str(n * rate + fee):
                return "CLI mismatch"
        result = run(path, ["python", "-c", HTTP, arm, *map(str, points)])
        values = [json.loads(v) for v in result.splitlines()]
        if any(type(v) is not int for v in values) or values != [
            n * rate + fee for n in points
        ]:
            return "HTTP mismatch"
        return "pass"
    except (ValueError, subprocess.TimeoutExpired, RecursionError):
        return "execution failed"


def probe(item):
    path, arm, task, step, public = item
    return subprocess.check_output(
        [
            os.environ["JUDGE"],
            __file__,
            "check",
            path,
            arm,
            task,
            str(step),
            str(int(public)),
        ],
        text=True,
    ).strip()


def study(root, model):
    import torch
    import transformers

    torch.set_num_threads(4)
    folder = os.environ[("SMALL", "LARGE")[model]]
    tok = transformers.AutoTokenizer.from_pretrained(
        folder, local_files_only=True, padding_side="left"
    )
    net = transformers.AutoModelForCausalLM.from_pretrained(
        folder, local_files_only=True, dtype=torch.bfloat16
    ).eval()
    pool = concurrent.futures.ThreadPoolExecutor(4)
    rng = random.Random(892 + model)
    rows = [(task, arm) for task in TASKS for arm in ARMS]
    for step in range(-1, 11):
        phase = "generation" if step < 0 else "recovery" if step == 0 else "maintenance"
        rng.shuffle(rows)
        batch = []
        for task, arm in rows:
            key = f"{model}-{task}-{arm}-{step}"
            before = starter(task, arm, max(0, step - 1)) if step >= 0 else ""
            if step == 0:
                before = before.replace("return n *", "return n +")
            path = root / (key + ".start")
            path.write_text(before)
            batch.append((task, arm, key, before, path))
        if step > 0:
            checks = pool.map(
                probe, [(p, a, t, step - 1, False) for t, a, _, _, p in batch]
            )
            assert list(checks) == ["pass"] * len(batch)
        feedback = {}
        for attempt in range(2):
            if not batch:
                break
            prompts = []
            for task, arm, key, before, path in batch:
                rate, fee = spec(task, max(step, 0))
                msg = (
                    f"Use the write_file tool by returning complete app.py in one Python code block. "
                    f"Calculate cost for n {task}, n is a nonnegative integer. Charge {rate} per item plus a flat {fee} even at zero. "
                    'CLI and HTTP POST /total JSON {"n": 2} must each output a single integer. Preserve adapters.\n'
                    + ARMS[arm]
                )
                tool = (
                    "\nread_file(app.py):\n" + path.read_text() + feedback.get(key, "")
                )
                prompt = tok.apply_chat_template(
                    [{"role": "user", "content": msg + tool}],
                    tokenize=False,
                    add_generation_prompt=True,
                )
                prompts.append((prompt, len(tok.encode(tool))))
            x = tok([p for p, _ in prompts], padding=True, return_tensors="pt")
            seed = 19000 + 4 * step + 2 * model + attempt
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
            jobs = []
            for (task, arm, key, before, path), (prompt, tools), ids in zip(
                batch, prompts, answers.tolist()
            ):
                if tok.eos_token_id in ids:
                    ids = ids[: ids.index(tok.eos_token_id) + 1]
                raw = tok.decode(ids, skip_special_tokens=True)
                match = re.search(r"```(?:python|py)?\s*\n(.*?)```", raw, re.DOTALL)
                src = (match[1] if match else raw).strip() + "\n"
                dst = root / f"{key}.{attempt}.py"
                dst.write_text(src)
                diff = list(
                    difflib.ndiff(path.read_text().splitlines(), src.splitlines())
                )
                row = {
                    "key": key,
                    "phase": phase,
                    "arm": arm,
                    "attempt": attempt,
                    "seed": seed,
                    "seconds": elapsed / len(batch),
                    "input": len(tok.encode(prompt)),
                    "output": len(ids),
                    "tools": tools,
                    "cached": 0,
                    "guide": len(tok.encode(ARMS[arm][len(ARMS["plain"]) :]))
                    if arm == "guided"
                    else 0,
                    "files": int(src != path.read_text()),
                    "lines": sum(l[0] in "+-" for l in diff),
                }
                jobs.append(
                    (
                        row,
                        (task, arm, key, before, dst),
                        pool.submit(probe, (dst, arm, task, max(step, 0), True)),
                    )
                )
            batch = []
            for row, item, job in jobs:
                row["test"] = job.result()
                if row["test"] != "pass" and not attempt:
                    feedback[row["key"]] = (
                        "\nrun_tests(n=2): " + row["test"] + ". Fix the file."
                    )
                    batch.append(item)
                print(json.dumps(row), flush=True)


if __name__ == "__main__":
    if sys.argv[1] == "check":
        print(
            check(
                Path(sys.argv[2]),
                sys.argv[3],
                sys.argv[4],
                int(sys.argv[5]),
                bool(int(sys.argv[6])),
            )
        )
    else:
        study(Path(sys.argv[1]), int(sys.argv[2]))
