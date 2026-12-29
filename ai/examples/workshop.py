"""A fictional materials desk. Run with --ai for the local simulation."""

import asyncio
import sys
from dataclasses import dataclass
from typing import Literal

from hug_ai import Failure, Script, Session, Tool


@dataclass
class Request:
    material: Literal["oak", "pine"]
    boards: int


async def interpret(note: str, session: Session) -> Request:
    return await session.ask(
        f"Extract the requested boards from this note: {note}", Request
    )


def price(material: str, boards: int) -> int:
    """Quote a positive order in cents."""
    if not 1 <= boards <= 20:
        raise ValueError("Choose 1 to 20 boards")
    return {"oak": 800, "pine": 400}[material] * boards


async def desk(request: Request, session: Session, stock: dict, can_reserve, review):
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
    # Pass only the accepted request. No actor, inventory, notes or history.
    args = await session.ask(
        f"Prepare {tool.describe()['description']} for {request.boards} {request.material} boards",
        tool.inputs,
    )
    perform = tool.propose(session, args.model_dump_json())
    return perform(lambda name, data: review(f"{name} {data} for {total} cents"))


async def main():
    request = Request("oak", 2)
    print("Manual quote in cents", price(request.material, request.boards))
    if "--ai" not in sys.argv:
        return
    answer = '{"material":"oak","boards":2}'
    session = Session(Script([answer], [answer]), "simulation", call_ceiling=0)
    try:
        request = await interpret("Two boards of oak", session)
        remaining = await desk(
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
