"""One lazy asyncio loop per worker generation, shared by blocking callbacks."""

from _thread import allocate_lock
from contextvars import Context, ContextVar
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
    calls = None

    def cancel(self):
        # Both the state check and the cancellation run on the event loop.
        if not self.cleaning:
            self.task.cancel()


def _on_callback_thread(state, function, args, kwargs):
    """Run a mixed graph's sync step on its original native callback thread."""
    import asyncio
    from concurrent.futures import CancelledError, Future

    result = Future()

    def call():
        try:
            if not state.cleaning and _native.cancelled():
                raise CancelledError
            value = function(*args, **kwargs)
            if not state.cleaning and _native.cancelled():
                if iscoroutine(value):
                    value.close()
                raise CancelledError
        except StopIteration:
            # An asyncio Future cannot carry StopIteration as an exception.
            result.set_exception(RuntimeError("Blocking step raised StopIteration"))
        except BaseException as exc:  # noqa: BLE001 - deliver failures to the waiting task
            result.set_exception(exc)
        else:
            result.set_result(value)

    state.calls.put(call)
    return asyncio.wrap_future(result)


async def run_blocking(function, /, *args, **kwargs):
    """Keep leases alive until blocking work finishes, even after cancellation."""
    import asyncio

    state = _request_task.get()
    task = asyncio.current_task()
    if state is not None and state.task is task and state.calls is not None:
        work = _on_callback_thread(state, function, args, kwargs)
    else:
        work = asyncio.create_task(asyncio.to_thread(function, *args, **kwargs))
    try:
        return await asyncio.shield(work)
    except asyncio.CancelledError:
        # An in-flight blocking step still owns earlier resources. Never
        # unwind an async resource while that step could be using it.
        while not work.done():
            try:
                await asyncio.shield(work)
            except asyncio.CancelledError:
                continue
            except Exception:  # noqa: BLE001 - preserve cancellation
                break
        if not work.cancelled():
            if work.exception() is None and iscoroutine(work.result()):
                work.result().close()
        elif not task.cancelling():
            # asyncio translates concurrent.futures.CancelledError from an
            # executor into task cancellation. Restore a stopped invocation
            # only when the enclosing asyncio task was not itself cancelled.
            from .extensions import check_cancelled

            check_cancelled()
        raise


class AsyncBridge:
    def __init__(self):
        self._lock = allocate_lock()
        self._loop = None
        self._thread = None
        self._stopping = False
        self._background = {}
        self._reserved = 0
        self._draining = False

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.drain_background()
        if self._loop is not None:
            self._loop.call_soon_threadsafe(self._stop)
            self._thread.join()

    def schedule_background(self, callback):
        # Reserve before posting to the loop. Even a stalled loop cannot
        # accumulate an unbounded queue of pending callbacks.
        with self._lock:
            if self._draining or self._reserved >= 16:
                return False
            if self._loop is None:
                self._loop = self._start()
            self._loop.call_soon_threadsafe(
                self._begin_background, callback, context=Context()
            )
            self._reserved += 1
            return True

    def _begin_background(self, callback):
        import asyncio
        import sys

        deadline = asyncio.timeout(5)

        async def run():
            try:
                async with deadline:
                    # Detached work has no request authority or resource lease.
                    from ._effects import _bind, _bounds

                    with _bind(_bounds, frozenset()):
                        await callback()
            except asyncio.CancelledError:
                raise
            except BaseException:  # noqa: BLE001 - never log application details
                print("Hug background callback failed or timed out.", file=sys.stderr)

        task = self._loop.create_task(run())
        self._background[task] = deadline
        task.add_done_callback(self._finished_background)

    def _finished_background(self, task):
        del self._background[task]
        with self._lock:
            self._reserved -= 1

    def drain_background(self):
        with self._lock:
            self._draining = True
            if not self._reserved:
                return

        async def drain():
            import asyncio

            # All accepted starts were posted before this coroutine.
            if self._background:
                _, pending = await asyncio.wait(self._background, timeout=0.25)
                for task in pending:
                    # Cancel once. Neither a later timeout nor shutdown
                    # should interrupt an already running finally block.
                    deadline = self._background[task]
                    if not deadline.expired():
                        deadline.reschedule(None)
                        if not task.cancelling():
                            task.cancel()
                if pending:
                    await asyncio.gather(*pending, return_exceptions=True)

        self.submit(drain()).result()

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

    def __call__(self, value, *, mixed=False):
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
        if mixed:
            from queue import Empty, SimpleQueue

            state.calls = SimpleQueue()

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

        if mixed:
            # The callback thread would otherwise block waiting for the
            # coroutine. Reuse it to preserve thread-affine sync resources.
            future.add_done_callback(lambda _: state.calls.put(None))
            cancelled = False
            while True:
                try:
                    call = state.calls.get(timeout=0.05)
                except Empty:
                    if not cancelled and state.task is not None and _native.cancelled():
                        self._loop.call_soon_threadsafe(state.cancel)
                        cancelled = True
                    continue
                if call is None:
                    return future.result()
                call()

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
