"""Shared test identity for the two isolated HTML board applications."""

import json
from pathlib import Path

# Fixtures are synthetic. Reload membership on each call so parity checks can
# revoke a member without restarting either service or sharing process state.
MEMBERS = Path(__file__).with_name("members.json")


def member(authorization: str | None) -> str:
    if not authorization:
        raise PermissionError
    name = json.loads(MEMBERS.read_text(encoding="utf-8")).get(authorization)
    if not name:
        raise PermissionError
    return name


def identify(request):
    return member(request.authorization)
