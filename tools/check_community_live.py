"""Observe one gated job from installed clients. Invoked by check_community.py."""

import asyncio
import json
import runpy
import sys
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import urlsplit

import httpx
from hug_tasks import Future, Queue
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

CLI = Path(sys.executable).with_name("hug")
WORKER = Path(__file__).with_name("community_activity_worker.py")
TERMINAL = Path(__file__).resolve().parents[1] / "tests/test_tui_pty.py"


@asynccontextmanager
async def process(root, *args):
    child = await asyncio.create_subprocess_exec(
        *args, cwd=root, stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE
    )
    try:
        yield child
    finally:
        if child.returncode is None:
            child.kill()
        await child.wait()


def public(text):
    assert "Processing a partition" not in text and "private output" not in text
    return text


async def progress(lines, target):
    async for line in lines:
        if not line:
            continue
        event = json.loads(public(line.removeprefix("data: ")))
        if event["kind"] == "progress":
            assert event["fraction"] == target, event
            return event["offset"]
    raise AssertionError("Stream ended before progress")


async def cli_lines(reader):
    async for line in reader:
        yield line.decode()


async def observe(future, updates):
    events = future.follow()
    while (event := await asyncio.to_thread(next, events, None)) is not None:
        if event["kind"] == "progress":
            updates.put_nowait((event["fraction"], event["offset"]))


async def exercise(terminal, root):
    transcript = bytearray()

    async def expect(text):
        transcript.extend(await asyncio.to_thread(terminal.expect, text))
        public((transcript + terminal.pending).decode(errors="replace"))

    scope = root / ".hug-tasks/scope.json"
    async with (
        process(root, sys.executable, "-I", WORKER) as worker,
        process(root, CLI, "serve", "events.py") as server,
    ):
        origin = (await server.stdout.readline()).decode().strip().rstrip("/")
        assert urlsplit(origin).hostname == "127.0.0.1", origin
        await expect("partition")
        allowed = scope.read_bytes()
        (job,) = json.loads(allowed)
        future = Future(Queue(scope.parent / "jobs.sqlite3"), job)
        params = StdioServerParameters(
            command=str(CLI), args=["mcp", "events.py"], cwd=root
        )
        notifications = asyncio.Queue()

        async def receive(value, total, message):
            notifications.put_nowait((value, total, message))

        async with (
            httpx.AsyncClient(base_url=origin, trust_env=False, timeout=10) as http,
            stdio_client(params) as streams,
            ClientSession(*streams) as client,
            process(root, CLI, "tasks", "logs", job, "--follow") as logs,
        ):
            await client.initialize()
            denied = await client.call_tool(
                "watch", {"job": "unknown"}, progress_callback=receive
            )
            assert denied.isError and notifications.empty()
            url = "/events?job=" + job
            denied = await http.get(url)
            assert denied.status_code in (401, 403)
            headers = {"Authorization": "synthetic-observer"}
            async with (
                http.stream("GET", url, headers=headers) as response,
                asyncio.TaskGroup() as group,
            ):
                assert response.status_code == 200
                assert response.headers["content-type"].startswith("text/event-stream")
                events = response.aiter_lines()
                output = cli_lines(logs.stdout)
                watched = group.create_task(
                    client.call_tool("watch", {"job": job}, progress_callback=receive)
                )
                updates = asyncio.Queue()
                group.create_task(observe(future, updates))
                for percent in (27, 63):
                    target = percent / 100
                    offset = await progress(events, target)
                    assert await progress(output, target) == offset
                    assert await notifications.get() == (target, 1, None)
                    await expect("27%" if percent == 27 else "63")
                    assert await updates.get() == (target, offset)
                    assert future.status() == "running"
                    assert worker.returncode is None and not watched.done()
                    print("Live Python, CLI, TUI, SSE and MCP", percent, "percent")
                    if percent == 27:
                        worker.stdin.write(b"\n")
                        await worker.stdin.drain()

                # Revoke while idle. Local owner CLI continues to observe.
                scope.unlink()
                await expect("No entries on this page.")
                result = await watched
                assert result.isError and notifications.empty()
                public(str(result))
                try:
                    async for line in events:
                        if line:
                            assert (
                                json.loads(public(line.removeprefix("data: ")))["kind"]
                                == "heartbeat"
                            )
                except httpx.RemoteProtocolError:
                    # A stream that already sent 200 cannot change its status.
                    pass
                else:
                    raise AssertionError("Revoked stream reported clean completion")
                worker.stdin.write(b"\n")
                await worker.stdin.drain()
                assert await worker.wait() == 0
                assert await updates.get() == (1, offset + 1)
            denied = await http.get(url, headers=headers)
            assert denied.status_code == 403
            public(denied.text)
            rejected = await client.call_tool(
                "watch", {"job": job}, progress_callback=receive
            )
            assert rejected.isError and notifications.empty()
            cursor = {"job": job, "offset": offset}
            hidden = await client.call_tool("history", cursor)
            assert hidden.isError
            public(str(hidden))
            assert await progress(output, 1) > offset
            assert await logs.wait() == 0
            assert future.status() == "done"
            scope.write_bytes(allowed)
            for invalid in (-1, 999):
                bad = await http.get(url + f"&offset={invalid}", headers=headers)
                assert bad.status_code == 400, public(bad.text)
                assert "offset" in public(bad.text)
                invalid_page = await client.call_tool(
                    "history", {"job": job, "offset": invalid}
                )
                assert invalid_page.isError
                assert "Use zero or an offset from this job." in public(
                    invalid_page.content[0].text
                )
            resumed = await http.get(url + "&offset=" + str(offset), headers=headers)
            resumed.raise_for_status()
            tail = [
                json.loads(public(line.removeprefix("data: ")))
                for line in resumed.text.splitlines()
                if line
            ]
            assert [(e["kind"], e["fraction"]) for e in tail] == [
                ("progress", 1),
                ("done", None),
            ]
            page = await client.call_tool("history", cursor)
            public(str(page))
            assert not page.isError and page.structuredContent == {"result": tail}
            replay = await client.call_tool(
                "watch", {"job": job}, progress_callback=receive
            )
            assert replay.structuredContent == {"result": "done"}
            assert [notifications.get_nowait() for _ in range(3)] == [
                (value, 1, None) for value in (0.27, 0.63, 1)
            ]
            assert notifications.empty()
            await expect("100%")
            print(
                "Revoked observers stopped. Authorized SSE and MCP history resumed at",
                offset,
            )


async def main(source):
    terminal = runpy.run_path(str(TERMINAL))["Terminal"]()
    files = {
        name: (source / "examples/dashboard" / name).read_text()
        for name in ("board.py", "events.py", "live.py", "pyproject.toml")
    }
    async with asyncio.timeout(45):
        with terminal.launch("live.py", files=files):
            await asyncio.to_thread(terminal.expect, "No entries on this page.")
            await exercise(terminal, terminal.project)
            terminal.send("q")


if __name__ == "__main__":
    asyncio.run(main(Path(sys.argv[1])))
