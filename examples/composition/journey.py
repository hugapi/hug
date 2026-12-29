"""Reuse the same nested lookup for independent endpoints."""

import hug


def city_name(code: int) -> str:
    try:
        return {1: "Portland", 2: "Vancouver"}[code]
    except KeyError:
        raise hug.InputError("code", "Choose city 1 or 2.") from None


@hug.inject(city=city_name)
async def location(city: str, *, country: str = "US") -> str:
    return f"{city}, {country}"


@hug.inject(
    origin=hug.bind(location, prefix="from_"),
    destination=hug.bind(location, prefix="to_"),
)
def journey(origin: str, destination: str) -> str:
    return f"{origin} to {destination}"
