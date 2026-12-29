"""Explicit origin allowlists. No implicit credential sharing."""


class CORSMiddleware:
    def __init__(self, api, *, allow_origins, max_age=600):
        self.api = api
        self.origins = frozenset(allow_origins)
        if (
            any(
                not origin.isascii() or not origin.isprintable()
                for origin in self.origins
            )
            or type(max_age) is not int
            or max_age < 0
        ):
            raise ValueError("Invalid CORS policy.")
        self.max_age = max_age

    def process_response(self, request, response):
        origin = request.get_header("origin")
        if origin in self.origins:
            response.headers["access-control-allow-origin"] = origin
            response.headers["vary"] = "Origin"
            response.headers["access-control-max-age"] = str(self.max_age)


def allowed(app, origin):
    return any(
        isinstance(hook, CORSMiddleware) and origin in hook.origins
        for hook in vars(app).get("__hug_middleware__", ())
    )
