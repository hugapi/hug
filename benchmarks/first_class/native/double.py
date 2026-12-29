from typing import Annotated

import hug


@hug.get("/double")
@hug.cli()
def double(value: Annotated[int, hug.Range(ge=0, le=10)]) -> int:
    return value * 2
