"""Shared field-name rules for public interfaces."""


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
