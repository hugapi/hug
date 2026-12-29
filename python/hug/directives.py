"""Values supplied by an invocation, never public fields."""

from time import perf_counter as python_timer


def directive():
    def declare(fn):
        fn.directive = True
        return fn

    return declare


@directive()
def api_version(default=None, api_version=None, **kwargs):
    return api_version


@directive()
def user(default=None, request=None, **kwargs):
    return request.context.get("user", default) if request else default


@directive()
def context(default=None, context=None, **kwargs):
    return context


@directive()
def cors(support="*", **kwargs):
    return support


@directive()
def session(default=None, request=None, **kwargs):
    if request is None or "session" not in request.context:
        raise PermissionError("Configure SessionMiddleware before using a session.")
    return request.context["session"]


@directive()
def request(default=None, request=None, **kwargs):
    """The current HTTP request, when available."""
    return request if request is not None else default


@directive()
class Timer:
    """Elapsed monotonic seconds, optionally rounded to the requested precision."""

    def __init__(self, round_to=None, **kwargs):
        self.start = python_timer()
        self.round_to = round_to

    def __float__(self):
        elapsed = python_timer() - self.start
        return round(elapsed, self.round_to) if self.round_to else elapsed

    def __int__(self):
        return round(float(self))

    def __str__(self):
        return str(float(self))


@directive()
class _Status:
    """Compatibility for an implicit response.status on plain JSON handlers."""

    __slots__ = ("_code",)

    def __init__(self):
        self._code = 200

    @property
    def status(self):
        from http import HTTPStatus

        return f"{self._code} {HTTPStatus(self._code).phrase}"

    @status.setter
    def status(self, value):
        from http import HTTPStatus

        if type(value) is str:
            code = HTTPStatus(int(value.split(" ", 1)[0]))
            if value != f"{code.value} {code.phrase}":
                raise ValueError("Expected a standard HTTP status.")
        elif type(value) in (int, HTTPStatus):
            code = HTTPStatus(value)
        else:
            raise TypeError("Use a standard HTTP status.")
        if code != 200 and code < 400:
            raise ValueError(
                "Return a Response for successful status changes or redirects."
            )
        self._code = code.value
