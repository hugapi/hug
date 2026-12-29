"""Print a candidate page from static inspection. No source files are changed."""

import asyncio
import json
import sys

from hug_ai import Script, Session
from hug_ai.author import catalog, suggest


async def main():
    report = json.load(sys.stdin)
    print(json.dumps(catalog(report)), file=sys.stderr)
    session = Session(
        Script(['{"forms":["calculate_shipping"]}']), "simulation", call_ceiling=0
    )
    print(await suggest(session, "Show a quote form", report, ["calculate_shipping"]))


if __name__ == "__main__":
    asyncio.run(main())
