"""BenefitPredict demonstration with invented plans and providers."""

from dataclasses import dataclass

from hug_graphql import field, group


@dataclass
class Plan:
    name: str
    _network: str


@dataclass
class Provider:
    name: str


def member(request):
    if request.authorization != "demo":
        raise PermissionError
    return "sample"


benefits = group("benefit_")


@benefits.query(provide={"_actor": member})
def plans(_actor) -> list[Plan]:
    return [Plan("Meadow", "green"), Plan("Lake", "blue")]


@field(Plan, provide={"_actor": member})
def providers(plan: Plan, _actor) -> list[Provider]:
    return [Provider({"green": "Oak Clinic", "blue": "Pier Practice"}[plan._network])]
