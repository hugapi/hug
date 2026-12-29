"""Synchronous identity requirements. Verification belongs to the application."""

import base64
import hmac
import inspect


def verify(user, password):
    def check(name, secret):
        if hmac.compare_digest(name.encode(), user.encode()) and hmac.compare_digest(
            secret.encode(), password.encode()
        ):
            return name
        return False

    return check


def _auth(scheme, verify_user):
    def require(request, **kwargs):
        if request is None:
            raise PermissionError
        value = request.get_header(
            "X-Api-Key" if scheme == "api_key" else "Authorization"
        )
        if not value:
            raise PermissionError
        args = (value,)
        if scheme in ("basic", "bearer"):
            kind, _, token = value.partition(" ")
            if kind.lower() != scheme or not token or " " in token:
                raise PermissionError
            if scheme == "basic":
                try:
                    name, password = (
                        base64.b64decode(token, validate=True).decode().split(":", 1)
                    )
                except ValueError:
                    raise PermissionError from None
                args = (name, password)
            else:
                args = (token,)
        user = verify_user(*args)
        if inspect.isawaitable(user):
            if inspect.iscoroutine(user):
                user.close()
            raise TypeError("Use a synchronous credential verifier.")
        if not user:
            raise PermissionError
        request.context["user"] = user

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
