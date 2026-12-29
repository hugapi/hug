"""A model fills a read tool's inputs. No global tool registry."""

import asyncio

from hug_ai import Script, Session, Tool


def estimate(hours: int, rate: int = 30) -> int:
    """Estimate workshop rental in whole dollars."""
    if not 1 <= hours <= 8 or rate != 30:
        raise ValueError("Choose one to eight hours at the posted rate")
    return hours * rate


async def quote(question: str, session: Session) -> int:
    tool = Tool(estimate, allow=lambda hours, rate: 1 <= hours <= 8 and rate == 30)
    inputs = await session.ask(
        f"{tool.describe()['description']} {question}", tool.inputs
    )
    perform = tool.propose(session, inputs.model_dump_json())
    # This read has no effects and is explicitly approved for this request.
    return perform(lambda name, data: name == "estimate")


if __name__ == "__main__":
    session = Session(Script(['{"hours":3}']), "simulation", call_ceiling=0)
    print(asyncio.run(quote("How much for three hours?", session)))
