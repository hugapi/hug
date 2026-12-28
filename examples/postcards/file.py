"""Postage for the fictional postcard shop. See file.pyi for the contract."""

import hug


@hug.example(weight=10, international=True).named("Overseas").returns(45.0)
def quote(weight, international=False):
    return weight * (4.50 if international else 1.25)
