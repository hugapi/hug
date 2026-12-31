"""Explicit command streams. Only the authorized operation owns file access."""

import io
import os
import stat
import sys
from collections.abc import Iterable
from contextlib import ExitStack, contextmanager
from dataclasses import dataclass
from pathlib import Path
from tempfile import mkstemp
from typing import Annotated, BinaryIO, Protocol, TextIO, TypeVar

from .console import CommandError, Exit, _diagnostic


@dataclass(frozen=True, slots=True)
class _Mode:
    mode: str


_T_contra = TypeVar("_T_contra", str, bytes, contravariant=True)


class _Writer(Protocol[_T_contra]):
    def write(self, data: _T_contra, /) -> int: ...
    def writelines(self, lines: Iterable[_T_contra], /) -> None: ...
    def flush(self) -> None: ...


TextInput = Annotated[TextIO, _Mode("r")]
BinaryInput = Annotated[BinaryIO, _Mode("rb")]
TextOutput = Annotated[_Writer[str], _Mode("w")]
BinaryOutput = Annotated[_Writer[bytes], _Mode("wb")]
TextAppend = Annotated[_Writer[str], _Mode("a")]
TextExclusive = Annotated[_Writer[str], _Mode("x")]


class _BorrowedInput:
    """A handler's with-block must not close the process's standard input."""

    def __init__(self, stream):
        self._stream = stream

    def __getattr__(self, name):
        return getattr(self._stream, name)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        pass

    def close(self):
        pass

    def __iter__(self):
        return self

    def __next__(self):
        return next(self._stream)


def _standard(stream, mode):
    if "b" in mode:
        stream = getattr(stream, "buffer", None)
    if stream is None:
        raise CommandError("Standard stream unavailable. Supply a file path.")
    return stream


def _open_error(key, path, error, *, public, reading=False):
    message = f"Could not open file for {key}."
    if public:
        # Never expose exception text, a resolved path or an OS-supplied filename.
        cause = "unknown error"
        if (
            isinstance(error, OSError)
            and type(error.errno) is int
            and 0 < error.errno < 4096
        ):
            cause = os.strerror(error.errno)
        message += f" {path} ({cause})."
        if reading:
            message = f"Invalid value for '{key}': {message}"
    if reading:
        return message + " Supply a readable file or -."
    return message + " Check the destination."


class _Output:
    """Open on first write unless the caller explicitly requests an earlier open."""

    def __init__(self, path, mode, key, public):
        self._public = public
        self._path = path
        self._mode = mode
        self._key = key
        self._stream = None
        self.closed = False

    @property
    def name(self) -> str:
        """The supplied CLI spelling, including '-' for standard output."""
        return self._path

    def writable(self) -> bool:
        """Report the stream mode without probing or creating its destination."""
        if self.closed:
            raise ValueError("I/O operation on closed command output.")
        return True

    def __repr__(self):
        if self._stream is None:
            return "<unopened file>"
        return repr(self._stream)

    def write(self, data):
        if self.closed:
            raise ValueError("Write to closed command output.")
        if not isinstance(data, bytes if "b" in self._mode else str):
            raise TypeError("Wrong data type for command output.")
        self._open()
        return self._stream.write(data)

    def _open(self):
        if self._stream is None:
            if self._path == "-":
                self._stream = _standard(sys.stdout, self._mode)
            else:
                try:
                    self._stream = open(  # noqa: SIM115 - closed by the command ExitStack
                        self._path,
                        self._mode,
                        encoding=None if "b" in self._mode else "utf-8",
                    )
                except (OSError, ValueError) as error:
                    raise CommandError(
                        _open_error(self._key, self._path, error, public=self._public)
                    ) from None

    def writelines(self, lines):
        for line in lines:
            self.write(line)

    def flush(self):
        if self._stream is not None:
            self._stream.flush()

    def close(self):
        if not self.closed:
            self.closed = True
            if self._path == "-":
                self.flush()
            elif self._stream is not None:
                self._stream.close()


class _Files(dict):
    """Per-invocation stream plan. Publish only after dispatch succeeds."""

    def __init__(self):
        super().__init__()
        self.atomic = set()
        self.eager = set()
        self.public_paths = set()
        self.checks = {}
        self.prompted = {}
        self.pending = []
        self.cleanup = ExitStack()
        self.success_exit = None

    @contextmanager
    def dispatch(self):
        with self.cleanup:
            try:
                yield
            except Exit as exc:
                # Only the handler's own successful early exit can commit.
                # An exception from setup or cleanup must never publish.
                if exc is self.success_exit:
                    self.publish()
                raise

    def stage(self, key, path, stack):
        from ._commands import _check_option, _prompt, _Rejected, _Usage

        while True:
            # Close and discard an unsuccessful attempt before reading again.
            # Only an accepted stream joins the command's publication list.
            with ExitStack() as cleanup, ExitStack() as opened:
                stream, temporary, target = self._stage(key, path, cleanup)
                opened.enter_context(stream)
                try:
                    if key in self.checks:
                        option, label = self.checks[key]
                        _check_option(option, key, stream, label)
                except _Rejected as error:
                    if key not in self.prompted:
                        raise
                    print(f"Error: {_diagnostic(error)}", file=sys.stderr)
                else:
                    stack.enter_context(opened.pop_all())
                    self.cleanup.enter_context(cleanup.pop_all())
                    self.pending.append((temporary, target))
                    return stream
            path = _prompt(option, self.prompted[key], "str", (), None)
            if path == "-":
                raise _Usage(f"{label}: atomic replacement requires a file path.")

    def _stage(self, key, path, cleanup):
        # Pin the destination before the handler can change working directory.
        # Preserve a trailing slash or dot as a directory request.
        if not path or os.path.basename(path) in ("", ".", ".."):
            raise CommandError(f"Use a regular file for {key}.")
        target = Path(path).absolute()
        if any(destination == target for _, destination in self.pending):
            raise CommandError("Use distinct atomic destinations.")

        temporary = None

        def create(_path, _flags):
            nonlocal temporary
            fd, name = mkstemp(dir=target.parent, prefix=".hug-")
            temporary = Path(name)
            cleanup.callback(temporary.unlink, missing_ok=True)
            return fd

        try:
            try:
                info = target.lstat()
            except FileNotFoundError:
                pass
            else:
                if not stat.S_ISREG(info.st_mode):
                    raise CommandError(f"Use a regular file for {key}.")
            mode = self[key]
            stream = open(  # noqa: SIM115 - owned by the command ExitStack
                path, mode, encoding=None if "b" in mode else "utf-8", opener=create
            )
            return stream, temporary, target
        except (OSError, ValueError):
            raise CommandError(
                f"Could not stage output for {key}. Check the destination."
            ) from None

    def publish(self):
        for temporary, target in self.pending:
            try:
                os.replace(temporary, target)
            except OSError:
                raise CommandError(
                    "Could not replace an output file. Check the destination."
                ) from None


@contextmanager
def _streams(files, values):
    from ._commands import _Usage

    with ExitStack() as stack:
        for key, mode in files.items():
            path = values[key]
            if key in files.atomic:
                values[key] = files.stage(key, path, stack)
            elif isinstance(path, io.IOBase):
                if mode.startswith("r"):
                    if not path.readable():
                        raise _Usage(f"{key}: supply a readable stream.")
                    values[key] = _BorrowedInput(path)
                elif not path.writable():
                    raise _Usage(f"{key}: supply a writable stream.")
            elif not mode.startswith("r"):
                output = _Output(path, mode, key, key in files.public_paths)
                stack.callback(output.close)
                values[key] = output
            elif path == "-":
                values[key] = _BorrowedInput(_standard(sys.stdin, mode))
            else:
                try:
                    values[key] = stack.enter_context(
                        open(path, mode, encoding=None if "b" in mode else "utf-8")
                    )
                except (OSError, ValueError) as error:
                    raise _Usage(
                        _open_error(
                            key,
                            path,
                            error,
                            public=key in files.public_paths,
                            reading=True,
                        )
                    ) from None
        # A new append destination is an effect. Wait for input files and
        # borrowed streams to be checked before creating it.
        for key, output in values.items():
            if key in files.eager and isinstance(output, _Output):
                try:
                    output._open()
                except CommandError as error:
                    raise _Usage(str(error)) from None
        yield


def bind_files(handler, files):
    """Run inside providers. The command adapter awaits async operations."""

    def invoke(**values):
        with _streams(files, values):
            try:
                return handler(**values)
            except Exit as exc:
                if exc.code == 0:
                    files.success_exit = exc
                raise

    return invoke
