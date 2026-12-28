"""Conservative checks for literals that would be copied into a local script."""

import functools
import re
import types

from ._signatures import _sensitive

_CREDENTIAL = re.compile(
    r"""(?ix)
    \b(?:bearer|authorization:\s*basic)\s+[a-z0-9+/_.=-]+
    | [a-z][a-z0-9+.-]{0,31}://[^/\s:@]+:[^/\s@]+@
    | -----BEGIN\x20(?:[A-Z]+\x20)?PRIVATE\x20KEY-----
    | (?:password|passphrase|passcode|passwd|credential|secret|token|api[-_ ]?key|
         authorization|cookie|private[-_ ]?key|\bpwd|\bpin|\botp)["']?\s*[:=]
    """
)


class SensitiveInput(ValueError):
    def __init__(self):
        super().__init__("Remove sensitive inputs before recording an operation.")


def sensitive_name(name):
    normalized = name.lower().replace("-", "_")
    return _sensitive(normalized) or normalized in {
        "authorization",
        "proxy_authorization",
        "cookie",
        "set_cookie",
        "private_key",
        "privatekey",
        "access_key",
        "accesskey",
    }


def check_literal(item):
    if type(item) is bytes:
        item = item.decode("latin1")
    if type(item) is str and _CREDENTIAL.search(item):
        raise SensitiveInput()


def check_parameters(target, arity):
    """Check Python parameter names without resolving annotations or defaults."""
    if not arity:
        return
    if type(target) is functools.partial:
        check_parameters(target.func, arity + len(target.args))
        return
    if issubclass(type(target), type):
        for name in ("__new__", "__init__"):
            for base in type.__dict__["__mro__"].__get__(target):
                namespace = type.__dict__["__dict__"].__get__(base)
                if name in namespace:
                    method = namespace[name]
                    if type(method) is staticmethod:
                        method = method.__func__
                    _check_function(method, 1, arity)
                    break
    elif type(target) is types.MethodType:
        _check_function(target.__func__, 1, arity)
    elif type(target) is types.FunctionType:
        _check_function(target, 0, arity)
    else:
        for base in type.__dict__["__mro__"].__get__(type(target)):
            method = type.__dict__["__dict__"].__get__(base).get("__call__")
            if method is not None:
                _check_function(method, 1, arity)
                break


def _check_function(function, offset, arity):
    if type(function) is not types.FunctionType:
        return
    code = function.__code__
    end = offset + arity
    names = code.co_varnames[offset : min(code.co_argcount, end)]
    if end > code.co_argcount and code.co_flags & 0x04:  # CO_VARARGS
        names += (code.co_varnames[code.co_argcount + code.co_kwonlyargcount],)
    if any(name.startswith("_") or sensitive_name(name) for name in names):
        raise SensitiveInput()
