"""Explicit origin allowlists. No implicit credential sharing."""


def _header_names(names):
    import re

    from ._response import _TOKEN

    if isinstance(names, str):
        names = (names,)
    result = set()
    for name in names:
        if not isinstance(name, str) or name == "*" or not re.fullmatch(_TOKEN, name):
            raise ValueError("Use exact HTTP header names for CORS.")
        result.add(name.lower())
    return frozenset(result)


class CORSMiddleware:
    allow_credentials = False

    allow_headers = frozenset(("content-type", "authorization", "x-api-key"))
    expose_headers = frozenset()

    def __init__(
        self,
        api,
        *,
        allow_origins,
        max_age=600,
        allow_credentials=False,
        allow_headers=None,
        expose_headers=(),
    ):
        if allow_headers is not None:
            self.allow_headers = _header_names(allow_headers)
        self.expose_headers = _header_names(expose_headers)
        self.api = api
        self.origins = frozenset(
            [allow_origins] if isinstance(allow_origins, str) else allow_origins
        )
        if "*" in self.origins:
            raise ValueError("Use exact CORS origins.")
        if (
            any(
                not origin.isascii() or not origin.isprintable()
                for origin in self.origins
            )
            or type(max_age) is not int
            or max_age < 0
        ):
            raise ValueError("Invalid CORS policy.")
        if type(allow_credentials) is not bool:
            raise TypeError("Set allow_credentials to True or False.")
        if allow_credentials and self.origins.intersection({"null", ""}):
            raise ValueError("Credentialed CORS requires explicit, non-null origins.")
        self.allow_credentials = allow_credentials
        self.max_age = max_age

    def process_response(self, request, response):
        origin = request.get_header("origin")
        if origin in self.origins:
            response.headers["access-control-allow-origin"] = origin
            if self.allow_credentials:
                response.headers["access-control-allow-credentials"] = "true"
            if self.expose_headers:
                response.headers["access-control-expose-headers"] = ", ".join(
                    sorted(self.expose_headers)
                )
            response.headers["vary"] = "Origin"
            if getattr(request, "_legacy", None) is None or request.method == "OPTIONS":
                response.headers["access-control-max-age"] = str(self.max_age)


def allowed(app, origin):
    return any(
        isinstance(hook.source, CORSMiddleware) and origin in hook.source.origins
        for hook in vars(app).get("__hug_middleware__", ())
    )


class LogMiddleware:
    """Log method, status and size. Omit targets, bodies and credentials."""

    def __init__(self, logger=None, exclude_methods=()):
        import logging

        self.logger = logger if logger is not None else logging.getLogger("hug")
        self.exclude_methods = {method.upper() for method in exclude_methods}

    def process_response(self, request, response):
        if request.method not in self.exclude_methods:
            self.logger.info(
                "Hug %s %d %d bytes",
                request.method,
                response.status_code,
                len(response.content),
            )


class SessionMiddleware:
    """Server-side sessions with an application-owned expiry and capacity policy."""

    def __init__(
        self,
        store,
        context_name="session",
        cookie_name="sid",
        *,
        cookie_secure=True,
        cookie_max_age=None,
    ):
        import re

        if (
            not re.fullmatch("[A-Za-z0-9_-]{1,64}", cookie_name)
            or not context_name
            or context_name == "user"
        ):
            raise ValueError("Use a distinct session and cookie name.")
        if cookie_max_age is not None and (
            type(cookie_max_age) is not int or cookie_max_age <= 0
        ):
            raise ValueError("Expected a positive cookie lifetime.")
        self.store = store
        self.key = context_name
        self.cookie = cookie_name
        self.secure = cookie_secure
        self.age = cookie_max_age

    def process_request(self, request):
        import re
        from copy import deepcopy

        cookies = [
            v
            for item in request.get_header("cookie", "").split(";")
            for k, _, v in [item.strip().partition("=")]
            if k == self.cookie
        ]
        if len(cookies) > 1:
            raise PermissionError
        sid = cookies[0] if cookies else None
        if (
            not sid
            or not re.fullmatch("[a-f0-9]{64}", sid)
            or not self.store.exists(sid)
        ):
            sid = None
        original = deepcopy(self.store.get(sid)) if sid else {}
        request.env[self] = (sid, original)
        request.context[self.key] = deepcopy(original)

    def process_response(self, request, response):
        import secrets

        if not 200 <= response.status_code < 400:
            return
        sid, original = request.env[self]
        data = request.context[self.key]
        if sid is not None:
            if hasattr(self.store, "commit_session"):
                self.store.commit_session(sid, original, data)
                return
            if not self.store.exists(sid):
                return
            self.store.set(sid, data)
            return
        if not data:
            return
        sid = secrets.token_hex(32)
        self.store.set(sid, data)
        cookie = f"{self.cookie}={sid}; Path=/; HttpOnly; SameSite=Lax"
        if self.secure:
            cookie += "; Secure"
        if self.age:
            cookie += f"; Max-Age={self.age}"
        response.headers["Set-Cookie"] = cookie
