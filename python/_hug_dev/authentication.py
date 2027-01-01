"""Synchronous identity requirements. Verification belongs to the application."""

import base64
import hmac
import inspect
import re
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
        scheme = {
            "basic": 'Basic realm="hug"',
            "bearer": "Bearer",
            "token": "Token",
            "api_key": "ApiKey",
        }[self.scheme]
        return (
            401,
            [("content-type", "application/json"), ("www-authenticate", scheme)],
            "json",
            {
                "errors": [
                    {
                        "source": "header",
                        "field": "X-Api-Key"
                        if self.scheme == "api_key"
                        else "Authorization",
                        "code": "missing_credentials"
                        if self.reason == "missing"
                        else "invalid_credentials",
                        "message": "Supply valid credentials.",
                    }
                ]
            },
        )


# A caller sends "yes" in this header once a person has agreed.
AGREED = "Hug-Confirm"


class _Unconfirmed(_Challenge):
    """The function asks for a person's agreement, and the request has none."""

    def __init__(self, text):
        super().__init__("", "unconfirmed")
        self.text = text

    def response(self):
        issue = {
            "source": "header",
            "field": AGREED,
            "code": "confirmation_required",
            "message": self.text,
        }
        fields = [("content-type", "application/json")]
        return 428, fields, "json", {"errors": [issue]}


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


def _group_checks(requires):
    from ._local_calls import hooks

    checks = hooks(requires)
    if not all(callable(check) for check in checks):
        raise TypeError("Use callable requirements.")
    return checks


def _checks(fn, binding):
    # A group can mount a route shared by another group. Keep its own
    # policy on that registration, never on the shared Python function.
    from ._local_calls import function_checks

    checks = (*getattr(binding, "group_checks", ()), *function_checks(fn))
    seen = set()
    for check in checks:
        if id(check) not in seen:
            seen.add(id(check))
            yield check


def _marked(check):
    from types import FunctionType

    if type(check) is not FunctionType:
        return False
    # A wrapper can copy the marker without preserving the requirement.
    marker = getattr(check, "__hug_auth__", None)
    return (
        isinstance(marker, tuple)
        and len(marker) == 2
        and type(marker[0]) is weakref.ReferenceType
        and marker[0]() is check
    )


def _security(entry):
    """Describe checks without running them or interpreting arbitrary callables."""
    from copy import deepcopy

    declared = dict(entry.security)
    required = {name: [] for name in declared}
    challenges = False
    for check in _checks(entry.function, entry):
        if not _marked(check):
            continue
        challenges = True
        name, schema, scopes = check.__hug_security__
        # Keep the application's name and additional metadata (such as
        # bearerFormat) when it already describes the same credential.
        if schema["type"] != "oauth2":
            for key, value in declared.items():
                if all(value.get(k) == v for k, v in schema.items()):
                    name, schema = key, value
                    break
        if name not in declared:
            declared[name] = deepcopy(schema)
        elif declared[name] != schema:
            raise ValueError(f"Conflicting security scheme {name!r}")
        requested = required.setdefault(name, [])
        requested.extend(scope for scope in scopes if scope not in requested)
    return declared, required, challenges


_SCHEMES = {
    "basic": ("Basic", {"type": "http", "scheme": "basic"}),
    "bearer": ("Bearer", {"type": "http", "scheme": "bearer"}),
    "api_key": ("ApiKey", {"type": "apiKey", "in": "header", "name": "X-Api-Key"}),
    "token": ("Token", {"type": "apiKey", "in": "header", "name": "Authorization"}),
}


class oauth2:
    """Document authorization code flow and delegate bearer verification to an app."""

    def __init__(self, verify_user, *, name, authorization_url, token_url, scopes):
        if not isinstance(name, str) or not re.fullmatch(r"[a-zA-Z0-9._-]+", name):
            raise ValueError("Use an OpenAPI component name for the OAuth2 scheme.")
        if not all(
            isinstance(url, str) and url.strip()
            for url in (authorization_url, token_url)
        ):
            raise ValueError("Declare the OAuth2 authorization and token URLs.")
        scopes = dict(scopes)
        if any(
            not isinstance(key, str)
            or not re.fullmatch(r"[!#-\[\]-~]+", key)
            or not isinstance(description, str)
            for key, description in scopes.items()
        ):
            raise ValueError("Map OAuth2 scope names to descriptions.")
        if inspect.iscoroutinefunction(verify_user) or inspect.iscoroutinefunction(
            type(verify_user).__call__
        ):
            raise TypeError("Use a synchronous credential verifier.")
        try:
            verifier = inspect.signature(verify_user)
            options = {"context": {}} if "context" in verifier.parameters else {}
            verifier.bind(object(), scopes=(), **options)
        except (TypeError, ValueError) as exc:
            raise TypeError("Declare a verifier accepting (token, *, scopes).") from exc
        self._verify = verify_user
        self._name = name
        self._flow = {
            "authorizationUrl": authorization_url,
            "tokenUrl": token_url,
            "scopes": scopes,
        }

    def require(self, *scopes):
        """Pass this operation's scopes to the verifier on every request."""
        if any(
            not isinstance(scope, str) or scope not in self._flow["scopes"]
            for scope in scopes
        ) or len(set(scopes)) != len(scopes):
            raise ValueError("Request distinct scopes declared on the OAuth2 scheme.")
        schema = {"type": "oauth2", "flows": {"authorizationCode": self._flow}}
        return _auth("bearer", self._verify, oauth=(self._name, schema, scopes))


def _auth(scheme, verify_user, *, oauth=None):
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
        options = {"scopes": oauth[2]} if oauth else {}
        if context_parameter is not None and (
            context_parameter.kind is inspect.Parameter.KEYWORD_ONLY
            or list(parameters).index("context") >= len(args)
        ):
            options["context"] = kwargs.get("context")
        user = verify_user(*args, **options)
        if (
            inspect.isawaitable(user)
            or inspect.isgenerator(user)
            or inspect.isasyncgen(user)
        ):
            if inspect.iscoroutine(user) or inspect.isgenerator(user):
                user.close()
            raise TypeError("Use a synchronous credential verifier.")
        if not user:
            raise _Challenge(scheme, "invalid")
        request.context["user"] = user
        return True

    require.__hug_auth__ = (weakref.ref(require), scheme)
    require.__hug_security__ = oauth or (*_SCHEMES[scheme], ())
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
