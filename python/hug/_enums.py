"""Adapt string enum members to the native Literal choice plan."""

from enum import Enum
from inspect import Parameter


def options(
    annotation: type[Enum], param: Parameter, overridden: bool
) -> tuple[list[str], Parameter, dict[str, Enum]]:
    members = {}
    for member in annotation:  # Canonical members only, in declaration order.
        value = member.value
        if type(value) is not str:
            raise ValueError(f"{param.name}: use an Enum with string values")
        members[value] = member
    if not members:
        raise ValueError(f"{param.name}: declare at least one Enum member")

    # CLI registrations provide wire values. The worker checks these against
    # the same choices as a Literal default. Python defaults must be members.
    if not overridden and param.default is not Parameter.empty:
        if type(param.default) is not annotation:
            raise ValueError(
                f"{param.name}: use a member of {annotation.__name__} as the default"
            )
        param = param.replace(default=param.default.value)
    return list(members), param, members


def restore(enum_fields: dict[str, dict[str, Enum]], kwargs: dict) -> None:
    """Restore already validated values, leaving omitted defaults to Python."""
    for name, members in enum_fields.items():
        if name in kwargs:
            kwargs[name] = members[kwargs[name]]
