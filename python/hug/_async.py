"""One lazy asyncio loop per worker generation, shared by blocking callbacks."""

from _thread import allocate_lock
from inspect import isawaitable, iscoroutine

from . import _native


class AsyncBridge:
    def __init__(self):
        self._lock = allocate_lock()
        self._loop = None
        self._thread = None

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        if self._loop is not None:
            self._loop.call_soon_threadsafe(self._loop.stop)
            self._thread.join()

    def _start(self):
        import asyncio
        from concurrent.futures import Future
        from threading import Thread

        ready = Future()

        def serve():
            try:
                # Shutdown of tasks, async generators and the default executor
                # belongs on the same thread as their creation.
                with asyncio.Runner() as runner:
                    loop = runner.get_loop()
                    ready.set_result(loop)
                    loop.run_forever()
            except BaseException as exc:
                if ready.done():
                    raise
                ready.set_exception(exc)

        self._thread = Thread(target=serve, name="hug-async")
        self._thread.start()
        return ready.result()

    def submit(self, coroutine):
        import asyncio

        try:
            with self._lock:
                if self._loop is None:
                    self._loop = self._start()
            return asyncio.run_coroutine_threadsafe(coroutine, self._loop)
        except BaseException:
            coroutine.close()
            raise

    def __call__(self, value):
        # A synchronous decorator can return an awaitable even when its
        # signature looks ordinary. Avoid starting asyncio for plain results.
        if not isawaitable(value):
            return value

        import asyncio

        task = None

        async def invoke():
            nonlocal task
            task = asyncio.current_task()
            return await value

        try:
            future = self.submit(invoke())
        except BaseException:
            if iscoroutine(value):
                value.close()
            raise

        while True:
            try:
                return future.result(timeout=0.05)
            except TimeoutError:
                if future.done():
                    # The application itself may have raised TimeoutError.
                    return future.result()
                if task is not None and _native.cancelled():
                    # Cancelling the proxy future would let the caller release
                    # its providers before the coroutine's finally blocks ran.
                    # Request cancellation once and wait for actual completion.
                    self._loop.call_soon_threadsafe(task.cancel)
                    return future.result()
