"""One lazy asyncio loop per worker generation, shared by blocking callbacks."""

from _thread import allocate_lock
from contextvars import ContextVar
from inspect import CORO_CREATED, getcoroutinestate, isawaitable, iscoroutine

from . import _native

# Cancellation must reach an active handler, but it must not cut through
# an async context manager already releasing a transaction or connection.
_request_task = ContextVar("hug_request_task", default=None)


def begin_cleanup():
    import asyncio

    state = _request_task.get()
    if state is not None and state.task is asyncio.current_task():
        state.cleaning = True


class _Cancellation:
    task = None
    cleaning = False

    def cancel(self):
        # Both the state check and the cancellation run on the event loop.
        if not self.cleaning:
            self.task.cancel()


class AsyncBridge:
    def __init__(self):
        self._lock = allocate_lock()
        self._loop = None
        self._thread = None
        self._stopping = False

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        if self._loop is not None:
            self._loop.call_soon_threadsafe(self._stop)
            self._thread.join()

    def _stop(self):
        self._stopping = True
        self._loop.stop()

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
                    while not self._stopping:
                        try:
                            loop.run_forever()
                            break
                        except (SystemExit, KeyboardInterrupt):
                            # asyncio records these on the task and also raises
                            # them out of the loop. Resume on this dedicated
                            # thread to deliver the exception to the caller and
                            # keep sibling requests and lifespans running.
                            continue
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

        # A sync wrapper can outlive the request. The cancellation
        # flag belongs to this callback thread. Check before handing an
        # unstarted coroutine to the loop, where it could write before awaiting.
        if (
            _native.cancelled()
            and iscoroutine(value)
            and getcoroutinestate(value) == CORO_CREATED
        ):
            from concurrent.futures import CancelledError

            value.close()
            raise CancelledError

        import asyncio

        state = _Cancellation()

        async def invoke():
            state.task = asyncio.current_task()
            token = _request_task.set(state)
            try:
                return await value
            finally:
                _request_task.reset(token)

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
                if state.task is not None and _native.cancelled():
                    # Cancelling the proxy future would let the caller release
                    # its providers before the coroutine's finally blocks ran.
                    # Request cancellation once and wait for actual completion.
                    self._loop.call_soon_threadsafe(state.cancel)
                    return future.result()
