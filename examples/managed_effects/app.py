"""All data is fictitious. The only destination is a local demo journal."""

import gateway

import hug

__all__ = ["checkout"]


def _simulate(cents):
    return f"preview-{cents}"


def _queued(receipt):
    return True


@hug.effect(kind="financial", default=gateway.charge, simulate=_simulate, public=True)
def charge_card(cents: int) -> str: ...


@hug.effect(
    kind="communication", default=gateway.deliver, simulate=_queued, public=True
)
def send_email(receipt: str) -> bool: ...


@hug.effects(charge_card, send_email)
def checkout(cents: int) -> str:
    """Charge demo cents and queue one fictitious receipt."""
    if cents <= 0:
        raise ValueError("Enter positive cents.")
    receipt = charge_card(cents)
    if not send_email(receipt):
        raise RuntimeError("Check the outbox before retrying.")
    return f"Receipt {receipt} for {cents} cents"


def _via(client, cents):
    with hug.handle({charge_card: client.charge, send_email: client.deliver}):
        return checkout(cents)
