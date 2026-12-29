"""Synchronous identity requirements. Verification belongs to the application."""

import base64
import hmac
import inspect
import weakref


def verify(user, password):
    def check(name, secret):
        if hmac.compare_digest(name.encode(), user.encode()) and hmac.compare_digest(
            secret.encode(), password.encode()
        ):
            return name
        return False

    return check


class _Challenge(PermissionError):
    """Only failures produced by the credential check get an HTTP challenge."""

    def __init__(self, scheme, reason):
        self.scheme = scheme
        self.reason = reason

    def response(self):
        label = {
            "basic": "Basic HTTP Authentication",
            "api_key": "API Key Header Authentication",
            "token": "Token verification",
            "bearer": "Bearer",
        }[self.scheme]
        if self.reason == "missing":
            title, description = (
                "Authentication Required",
                f"Please provide valid {label} credentials",
            )
        elif self.reason == "invalid":
            title, description = (
                "Invalid Authentication",
                f"Provided {label} credentials were invalid",
            )
        else:
            title, description = "Authentication Error", self.reason
        scheme = "Basic" if title == "Authentication Error" else self.scheme
        return {"errors": {title: description}}, f'{scheme} realm="simple"'


def _credentials(scheme, request):
    """Check header syntax without running application verification."""
    value = request.get_header("X-Api-Key" if scheme == "api_key" else "Authorization")
    if not value:
        raise _Challenge(scheme, "missing")
    args = (value,)
    if scheme in ("basic", "bearer"):
        kind, separator, token = value.partition(" ")
        if scheme == "basic" and not separator:
            raise _Challenge(scheme, "Authentication header is improperly formed")
        if kind.lower() != scheme or not token or " " in token:
            raise _Challenge(scheme, "invalid")
        if scheme == "basic":
            try:
                name, password = (
                    base64.b64decode(token, validate=True).decode().split(":", 1)
                )
            except ValueError:
                raise _Challenge(
                    scheme,
                    "Unable to determine user and password with provided encoding",
                ) from None
            args = (name, password)
        else:
            args = (token,)
    return args


def _first_scheme(fn):
    """Only a leading built-in requirement can challenge without app code."""
    from types import FunctionType

    checks = getattr(fn, "__hug_checks__", ())
    if checks and type(checks[0]) is FunctionType:
        first = checks[0]
        # A wrapper can copy the marker without preserving the requirement.
        marker = getattr(first, "__hug_auth__", None)
        if (
            isinstance(marker, tuple)
            and len(marker) == 2
            and type(marker[0]) is weakref.ReferenceType
            and marker[0]() is first
        ):
            return marker[1]
    return None


def _auth(scheme, verify_user):
    try:
        parameters = inspect.signature(verify_user).parameters
    except (TypeError, ValueError):
        parameters = {}
    context_parameter = parameters.get("context")
    if context_parameter is not None and context_parameter.kind not in (
        inspect.Parameter.KEYWORD_ONLY,
        inspect.Parameter.POSITIONAL_OR_KEYWORD,
    ):
        raise TypeError("Declare verifier context as a keyword parameter.")

    def require(request, **kwargs):
        if request is None:
            raise PermissionError
        args = _credentials(scheme, request)
        if context_parameter is not None and (
            context_parameter.kind is inspect.Parameter.KEYWORD_ONLY
            or list(parameters).index("context") >= len(args)
        ):
            user = verify_user(*args, context=kwargs.get("context"))
        else:
            user = verify_user(*args)
        if inspect.isawaitable(user):
            if inspect.iscoroutine(user):
                user.close()
            raise TypeError("Use a synchronous credential verifier.")
        if not user:
            raise _Challenge(scheme, "invalid")
        request.context["user"] = user

    require.__hug_auth__ = (weakref.ref(require), scheme)
    require.scheme = scheme
    return require


def basic(verify_user):
    return _auth("basic", verify_user)


def bearer(verify_user):
    return _auth("bearer", verify_user)


def token(verify_user):
    return _auth("token", verify_user)


def api_key(verify_user):
    return _auth("api_key", verify_user)
