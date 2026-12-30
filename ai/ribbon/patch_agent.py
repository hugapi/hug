"""Secondary maintenance experiment with single-line edits and sandbox feedback."""

import argparse
import concurrent.futures
import json
import os
import random
import re
import time
from pathlib import Path

from maintenance import ARMS, TASKS, probe, spec, starter


def apply(source, answer):
    command = answer.strip().splitlines()
    if not command:
        return source, "Empty tool call"
    action = command[0]
    if action in ("read_file()", "run_tests()"):
        return source, action
    match = re.fullmatch(r"replace_line\((\d{1,3}),\s*(.+)\)", action)
    if not match:
        return source, "Expected replace_line(number, JSON string)"
    index = int(match[1]) - 1
    lines = source.splitlines()
    if not 0 <= index < len(lines):
        return source, "Line out of range"
    try:
        value = json.loads(match[2])
    except (ValueError, RecursionError):
        return source, "Use double quotes"
    if not isinstance(value, str) or not value.isprintable():
        return source, "Expected one printable line"
    lines[index] = value
    return "\n".join(lines) + "\n", "Saved"


def study(root, model):
    import torch
    import transformers

    torch.set_num_threads(3)
    folder = os.environ[("SMALL", "LARGE")[model]]
    tok = transformers.AutoTokenizer.from_pretrained(
        folder, local_files_only=True, padding_side="left"
    )
    net = transformers.AutoModelForCausalLM.from_pretrained(
        folder, local_files_only=True, dtype=torch.bfloat16
    ).eval()
    pool = concurrent.futures.ThreadPoolExecutor(3)
    rng = random.Random(2091 + model)
    jobs = [
        (task, arm, step) for task in TASKS for arm in ARMS for step in range(1, 11)
    ]
    rng.shuffle(jobs)
    for offset in range(0, len(jobs), 10):
        batch = {}
        for task, arm, step in jobs[offset : offset + 10]:
            key = f"{model}-{task}-{arm}-{step}"
            src = root / (key + ".start")
            src.write_text(starter(task, arm, step - 1))
            batch[key] = (task, arm, step, src, "")
        assert list(
            pool.map(
                probe, [(p, a, t, s - 1, False) for t, a, s, p, _ in batch.values()]
            )
        ) == ["pass"] * len(batch)
        for turn in range(2):
            if not batch:
                break
            prompts = []
            costs = {}
            for key, (task, arm, step, path, feedback) in batch.items():
                rate, fee = spec(task, step)
                lines = "\n".join(
                    f"{i}: {line}"
                    for i, line in enumerate(path.read_text().splitlines(), 1)
                )
                tool = f"\nread_file() returned app.py:\n{lines}\n{feedback}"
                message = (
                    "You edit Python. Reply with one tool call only. Tools: read_file(), run_tests(), "
                    'replace_line(line number, JSON string including indentation). Example: replace_line(7, "    return x + 9"). '
                    f"Update the price for {task} to {rate} per item plus a flat fee of {fee} even for zero. "
                    "Preserve CLI and POST /total. "
                    + ARMS[arm]
                    + tool
                    + "Make the edit now."
                )
                prompts.append(
                    tok.apply_chat_template(
                        [{"role": "user", "content": message}],
                        tokenize=False,
                        add_generation_prompt=True,
                    )
                )
                costs[key] = len(tok.encode(tool))
            x = tok(prompts, padding=True, return_tensors="pt")
            seed = 45000 + offset * 4 + model * 2 + turn
            torch.manual_seed(seed)
            start = time.monotonic()
            with torch.inference_mode():
                answers = net.generate(
                    **x,
                    max_new_tokens=40,
                    do_sample=True,
                    temperature=0.35,
                    top_p=0.95,
                    pad_token_id=tok.pad_token_id,
                )[:, x.input_ids.shape[1] :]
            elapsed = time.monotonic() - start
            pending = []
            for (key, (task, arm, step, path, _)), ids, prompt in zip(
                batch.items(), answers.tolist(), prompts, strict=True
            ):
                if tok.eos_token_id in ids:
                    ids = ids[: ids.index(tok.eos_token_id) + 1]
                answer = tok.decode(ids, skip_special_tokens=True)
                (root / f"{key}.{turn}.call").write_text(answer)
                before = path.read_text()
                updated, status = apply(before, answer)
                dst = root / f"{key}.{turn}.py"
                dst.write_text(updated)
                row = {
                    "key": key,
                    "phase": "maintenance",
                    "arm": arm,
                    "attempt": turn,
                    "seed": seed,
                    "seconds": elapsed / len(batch),
                    "input": len(tok.encode(prompt)),
                    "output": len(ids),
                    "tools": costs[key],
                    "cached": 0,
                    "guide": len(tok.encode(ARMS[arm][len(ARMS["plain"]) :]))
                    if arm == "guided"
                    else 0,
                    "files": int(updated != before),
                    "lines": 2 * int(updated != before),
                    "action": status,
                }
                pending.append(
                    (
                        row,
                        (task, arm, step, dst),
                        pool.submit(probe, (dst, arm, task, step, True)),
                    )
                )
            batch = {}
            for row, item, future in pending:
                row["test"] = future.result()
                if row["test"] != "pass":
                    batch[row["key"]] = (
                        *item,
                        f"{row['action']}. run_tests(n=2): {row['test']}. Try again.\n",
                    )
                print(json.dumps(row), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("model", type=int, choices=[0, 1])
    args = parser.parse_args()
    study(args.root, args.model)
