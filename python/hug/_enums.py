"""Share a string enum's exact value mapping across inputs, outputs and storage."""

from enum import Enum, EnumType
from inspect import Parameter, getattr_static


class Choices:
    """Read only the declared members. Never call Enum(value), getters or _missing_."""

    def __init__(self, annotation: type[Enum], name: str):
        if type(annotation) is not EnumType:
            raise ValueError(f"{name}: use a plain Enum with string values")
        self.members = {}
        self.values = {}
        for member_name, member in annotation.__members__.items():
            if member_name.startswith("_"):
                raise ValueError(f"{name}: use only public Enum choices")
            value = getattr_static(member, "_value_", None)
            if type(value) is not str:
                raise ValueError(f"{name}: use an Enum with string values")
            if self.members.setdefault(value, member) is not member:
                raise ValueError(f"{name}: ambiguous Enum values")
            self.values[id(member)] = value
        if not self.members:
            raise ValueError(f"{name}: declare at least one Enum member")

    def encode(self, member):
        try:
            return self.values[id(member)]
        except KeyError:
            raise ValueError("Expected a declared Enum member.") from None

    def decode(self, value):
        if type(value) is not str or value not in self.members:
            raise ValueError("Expected a declared Enum value.")
        return self.members[value]


def options(
    annotation: type[Enum], param: Parameter, overridden: bool
) -> tuple[list[str], Parameter, dict[str, Enum]]:
    choices = Choices(annotation, param.name)

    # CLI registrations provide wire values. The worker checks these against
    # the same choices as a Literal default. Python defaults must be members.
    if not overridden and param.default is not Parameter.empty:
        if type(param.default) is not annotation:
            raise ValueError(
                f"{param.name}: use a member of {annotation.__name__} as the default"
            )
        param = param.replace(default=choices.encode(param.default))
    return list(choices.members), param, choices.members
