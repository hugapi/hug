# hug-tasks

Install the matching development wheels together. In a trusted project add
`[tool.hug.extensions]` with `enabled = ["hug-tasks"]` to pyproject.toml.
In app.py write the following.

```python
import hug


@hug.task(repeatable=True, retries=2)
def double(number: int) -> int:
    hug.progress(0.5, "Working")
    return number * 2
```

Run `hug task double 21` or enqueue with `hug task double 21 --enqueue`.
Run `hug worker . --once` in another process. Omit --once for a foreground
poller. Use `hug tasks --ui`, `hug tasks logs ID` and `hug tasks cancel ID`.
Use one private trusted directory per principal. The SQLite database includes
plaintext JSON arguments, checkpoints and results. Never serve the directory.

Use `Queue.submit` for explicit durable dispatch and `Queue.drain(workers=4)`
for a thread pool. Pass futures directly as arguments. Automatic retries
require explicit repeatability. Managed writes are quarantined after failure.
Unmanaged writes are invisible. Only mark repeatable work when interrupted
attempts are safe to repeat. Timeouts are cooperative. Inspect uncertain
outcomes outside the queue. Never reissue an ambiguous operation blindly.

Stack `@hug.every(60)` or `@hug.cron("30 1 * * *", zone="America/New_York")`
with `@hug.task()` on a zero-argument function. Cron fields support numeric
lists and stars. The first fold wins. Gaps are skipped. Delayed polls
coalesce missed ticks and skip overlapping jobs.
