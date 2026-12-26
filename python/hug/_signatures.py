"""Trusted runtime inspection only. Static tools never call these helpers."""

import inspect
import sys
from functools import partial

if sys.version_info >= (3, 14):
    from annotationlib import Format


def shape(fn) -> inspect.Signature:
    """Inspect call structure without requiring annotation names to resolve.

    CPython can execute deferred annotation code even for STRING format.
    Use this only after the user has selected trusted runtime inspection.
    """
    if sys.version_info >= (3, 14):
        return inspect.signature(fn, annotation_format=Format.STRING)
    return inspect.signature(fn)


def _public_strings(fn, strings):
    # Match inspect.signature(eval_str=True) for ordinary Python functions.
    # Explicit __signature__ objects already describe the intended interface.
    source = inspect.unwrap(fn, stop=lambda f: hasattr(f, "__signature__"))
    if getattr(source, "__signature__", None) is not None:
        return {}
    if isinstance(source, partial):
        return _public_strings(source.func, strings)
    if not inspect.isroutine(source):
        source = source.__init__ if inspect.isclass(source) else source.__call__

    def public():
        pass

    public.__annotations__ = strings
    return inspect.get_annotations(
        public, globals=getattr(source, "__globals__", {}), eval_str=True
    )


def signature(fn) -> inspect.Signature:
    """Keep private parameters for binding while ignoring their annotations."""
    if sys.version_info >= (3, 14):
        # Preserve actual types (including local aliases) when available.
        # Unresolved private names may become ForwardRefs, which we discard.
        sig = inspect.signature(fn, annotation_format=Format.FORWARDREF)
    else:
        sig = inspect.signature(fn)

    replacements = {}
    strings = {}
    for name, param in sig.parameters.items():
        if name.startswith("_"):
            replacements[name] = inspect.Parameter.empty
        elif isinstance(param.annotation, str):
            strings[name] = param.annotation
    if isinstance(sig.return_annotation, str):
        strings["return"] = sig.return_annotation
    if strings:
        replacements.update(_public_strings(fn, strings))
    if not replacements:
        return sig
    return sig.replace(
        parameters=[
            p.replace(annotation=replacements[name]) if name in replacements else p
            for name, p in sig.parameters.items()
        ],
        return_annotation=replacements.get("return", sig.return_annotation),
    )


def _hide_default(name):
    return _sensitive(name) or "key" in name.lower().replace(".", "_").split("_")


def _sensitive(name):
    lower = name.lower().replace(".", "_")
    return any(
        word in lower
        for word in (
            "password",
            "token",
            "secret",
            "credential",
            "api_key",
            "apikey",
            "passphrase",
            "passcode",
            "passwd",
        )
    ) or any(word in lower.split("_") for word in ("pin", "otp", "pwd"))
