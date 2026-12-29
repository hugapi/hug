"""All data is fictitious. The only destination is a local demo journal."""

import json
from pathlib import Path

import gateway

import hug

__all__ = ["checkout"]


def _simulate(cents):
    return f"preview-{cents}"


def _queued(receipt):
    return True


@hug.effect(
    kind="financial",
    approval=True,
    default=gateway.charge,
    simulate=_simulate,
    public=True,
)
def charge_card(cents: int) -> str: ...


@hug.effect(
    kind="communication", default=gateway.deliver, simulate=_queued, public=True
)
def send_email(receipt: str) -> bool: ...


def _audit(event):
    # Deliberately ordinary Python I/O, including during simulation and replay.
    with Path(__file__).with_name("audit.jsonl").open("a") as stream:
        print(json.dumps(event), file=stream)


def _demo_policy():
    # Fixed local identity and limit for fictitious transactions only.
    def decide(intent):
        if intent.operation == charge_card.identity and intent.inputs["cents"] > 500:
            raise PermissionError("Demo limit exceeded.")
        return intent.approve()

    return hug.effect_policy(
        actor="demo", destination="local-journal", revision="demo-v1", authorize=decide
    )


@hug.effects(charge_card, send_email, audit=_audit, policy=_demo_policy)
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
