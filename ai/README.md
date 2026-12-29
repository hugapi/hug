# Optional AI for Hug 3

Start with [the workshop](examples/workshop.py). Ask for two boards of oak.
One simulated model call extracts the request. Ordinary Python calculates
1,600 cents, asks for approval and checks stock and authority before a write.
The stock is fictional and lasts for one process. The manager flag is a
test fixture. Never use a command-line flag as authentication.

From the repository root, use a new environment. No changes to the Hug wheel
or installed beta are needed. Dependency installation may contact a package
index. The examples make no model network requests.

```sh
python3.12 -I -S ai/examples/workshop.py
work=$(mktemp -d)
export UV_CACHE_DIR="$work/cache" TMPDIR="$work"
uv venv --python 3.12 "$work/env"
py="$work/env/bin/python"
uv build --wheel --out-dir "$work/wheels" ai
uv pip install --python "$py" "$work"/wheels/*.whl
"$py" -I ai/examples/lookup.py
"$py" -I ai/examples/workshop.py --ai
"$py" -I ai/examples/workshop.py --ai --manager
```

Type `yes` when prompted. The first attempt is denied even with approval.
The manager attempt leaves three boards. Answer anything else to decline.

## A typed response

```python
import asyncio
from dataclasses import dataclass

from hug_ai import Script, Session


@dataclass
class Count:
    boards: int


async def main():
    session = Session(Script(['{"boards":2}']), "simulation", call_ceiling=0)
    result = await session.ask("Two boards", Count)
    print(result.boards)


asyncio.run(main())
```

Use `await session.text(prompt)` for plain text. For fragments use
`async with contextlib.aclosing(session.stream(prompt)) as parts` and
`async for part in parts`. Escape untrusted text for its destination.
Partial output cannot authorize a write. Cancel the consuming task to stop.
The deadline bounds cooperative provider reads. Closing a connection does
not guarantee cancellation or a refund upstream. No automatic retries.

## Choosing a provider

A provider is an async generator accepting model, prompt and maximum output
tokens. It yields strings. Use Script for deterministic tests. Chat accepts
an explicit Chat Completions endpoint with one JSON data line per SSE event,
uncompressed UTF-8 text deltas and a final [DONE]. For a separately managed
local server construct `Chat("http://127.0.0.1:8080/v1/chat/completions")`.
For a hosted server supply an approved HTTPS URL, `hosted=True` and an
explicit token if required. No environment key lookup, redirects, ambient
proxy or automatic model discovery. Creating Chat performs no request.
A local process could itself forward data. Review its configuration.

Calling the session transmits the supplied prompt and, for ask, a generated
JSON schema. Review descriptions, defaults and field names before sharing.
Use a fresh session per task on one event loop. Only pass necessary data.
No implicit transcript, persistence, retrieval, actor, tool result or
project scan enters a prompt. Keep scoped memory in application variables.
History holds event names and tool names only. Treat names as public.

Set calls, steps, timeout in seconds, max_tokens, max_bytes and budget.
Each request and reviewed execution consumes a step. A call reserves
call_ceiling integer microdollars before transmission, even on failure.
For example budget=6000 and call_ceiling=3000 allow at most two calls.
Use zero only for free providers. Supply a conservative upper bound for
input and output at the configured sizes. Hug enforces reservations and
cannot verify pricing. Require a provider-side cap for actual charges.
The response byte limit and 1 MiB transport cap are separate. Sessions
are local controls, not durable shared billing or isolation for plugins.

## Tools and drafts

[Lookup](examples/lookup.py) binds one trusted function and validates a
model's proposed keyword arguments. Only the application chooses the tool.
Tool.describe returns JSON schemas and the docstring. Use simple typed,
JSON-compatible public values. Bind user identity outside model-controlled
inputs. Trusted registration evaluates annotations. Use pure data types
without effectful hooks. Pydantic constraints apply here. Hug-specific
annotations and output projections require explicit application checks.
Return a dedicated public result type. Nothing forwards it automatically.

Tool registration rejects top-level arguments with Pydantic `exclude` or
`exclude_if`. Use dedicated reviewable inputs. Nested models and custom
serializers can still hide values, so check their output before binding them.

Propose returns a one-use callable. Pass a synchronous review callback
receiving the name and validated argument JSON. Both review and the current
policy must return True. Recheck access and state atomically inside a real
write. A failed result can follow a committed effect. Reconcile before retry.
The local lock cannot deduplicate separate proposals or survive a restart.

For a page draft, use an isolated Hug 3 CLI built from this branch.

```sh
"$HUG_AI_TEST_CLI" inspect examples/shipping/file.py --data --json |
    "$py" -I ai/examples/compose.py
```

The example shows compact field facts on stderr and a Python fragment on
stdout. Only selected names can appear in the draft. It assumes a free
home name and root route. Review imports, collisions, access, data and
effects before use. No source is written or executed. See the
[agent skill](skill/SKILL.md), [trial protocol](BENCHMARK.md) and
[integration assessment](INTEGRATION.md).
