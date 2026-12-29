"""A fictional materials desk. Run with --ai for the local simulation."""

import asyncio
import json
import sys
from dataclasses import asdict, dataclass
from typing import TYPE_CHECKING, Literal

if TYPE_CHECKING:
    from hug_ai import Session


@dataclass
class Request:
    material: Literal["oak", "pine"]
    boards: int


async def interpret(note: str, session: "Session") -> Request:
    return await session.ask(
        f"Extract the requested boards from this note: {note}", Request
    )


def price(material: str, boards: int) -> int:
    """Quote a positive order in cents."""
    if not 1 <= boards <= 20:
        raise ValueError("Choose 1 to 20 boards")
    return {"oak": 800, "pine": 400}[material] * boards


def desk(request: Request, session: "Session", stock: dict, can_reserve, review):
    from hug_ai import Tool

    total = price(request.material, request.boards)

    def reserve(material: Literal["oak", "pine"], boards: int) -> int:
        """Deduct boards from today's stock and return the remaining count."""
        if not can_reserve() or not 0 < boards <= stock[material]:
            raise PermissionError
        stock[material] -= boards
        return stock[material]

    tool = Tool(
        reserve,
        allow=lambda material, boards: (
            can_reserve()
            and material == request.material
            and boards == request.boards
            and boards <= stock[material]
        ),
    )
    # Reuse the interpreted request. Pricing and permission need no model.
    perform = tool.propose(session, json.dumps(asdict(request)))
    return perform(lambda name, data: review(f"{name} {data} for {total} cents"))


async def main():
    request = Request("oak", 2)
    print("Manual quote in cents", price(request.material, request.boards))
    if "--ai" not in sys.argv:
        return
    from hug_ai import Failure, Script, Session

    answer = '{"material":"oak","boards":2}'
    session = Session(Script([answer]), "simulation", call_ceiling=0, calls=1, steps=2)
    try:
        request = await interpret("Two boards of oak", session)
        remaining = desk(
            request,
            session,
            {"oak": 5, "pine": 4},
            lambda: "--manager" in sys.argv,
            lambda summary: input(f"Simulated order. {summary}? Type yes: ") == "yes",
        )
        print("Boards left", remaining)
    except (Failure, PermissionError, ValueError):
        print("No automated confirmation. Check stock before attempting another order.")
    print(session.history)


if __name__ == "__main__":
    asyncio.run(main())
