"""Values supplied by an invocation, never public fields."""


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
