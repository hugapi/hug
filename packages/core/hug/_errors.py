"""Opt-in corrections for a caller. Never stringify arbitrary exceptions."""


class Busy(Exception):
    """Decline this call before making changes when capacity is exhausted.

    Raise Busy() without a message. Never use it for an unknown outcome
    or after a write. Hug never retries the operation.
    """


class InputError(ValueError):
    """Reject a public field with a message safe to show the caller.

    Raise before making changes, for example
    ``raise hug.InputError("weight", "Enter a positive weight.")``.
    Never include secrets, raw input or internal exception details.
    """

    def __init__(self, field: str, message: str):
        super().__init__(field, message)
        self.field = field
        self.message = message


class NotConfirmed(PermissionError):
    """The function asks for a person's agreement, and the call has none.

    An interface asks with this message. It calls with confirmed=True only after
    a person said yes. The function did not run.
    """


def _safe_message(message):
    return (
        type(message) is str
        and 0 < len(message) <= 512
        and message.isprintable()
        and bool(message.strip())
    )


def public_correction(error: ValueError) -> tuple[str, str] | None:
    """Return only an explicitly addressed, single-line correction."""
    if type(error) is not InputError or len(error.args) != 2:
        return None
    field, message = error.args
    if type(field) is str and _safe_message(message):
        return field, message
    return None


class _Corrections(InputError):
    """Independent wire conversion failures from a single invocation."""

    def __init__(self, first, *others):
        # Cleanup hooks see the same leading correction as on a single failure.
        super().__init__(first.field, first.message)
        self.errors = (first, *others)

    def __reduce__(self):
        # args describes the first correction for cleanup hooks. Rebuild
        # from all original corrections when copying across a boundary.
        return type(self), self.errors, self.__dict__


def public_corrections(error: ValueError) -> list[tuple[str, str]] | None:
    errors = error.errors if type(error) is _Corrections else (error,)
    if not 1 <= len(errors) <= 512:
        return None
    messages = {}
    for item in errors:
        correction = public_correction(item)
        if correction is None or correction[0] in messages:
            return None
        messages[correction[0]] = correction[1]
    return list(messages.items())


class _ModelCorrections(InputError):
    """Sanitized paths and categories reported by a trusted model adapter."""

    def __init__(self, issues):
        super().__init__(issues[0][0], issues[0][-1])
        self.issues = issues

    def __reduce__(self):
        return type(self), (self.issues,)


def native_corrections(error):
    """Keep ordinary InputError subject to the exact-field checks in Rust."""
    if type(error) is _ModelCorrections:
        if 1 <= len(error.issues) <= 64 and all(
            _safe_message(path) and _safe_message(message)
            for _, path, _, message in error.issues
        ):
            return error.issues
        return None
    ordinary = public_corrections(error)
    if ordinary:
        return [(field, field, "input_error", message) for field, message in ordinary]
    return None
