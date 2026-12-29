from collections.abc import Iterator
from typing import Annotated

import hug


@hug.stream("/export")
def export(count: Annotated[int, hug.Range(ge=1, le=100)]) -> Iterator[int]:
    yield from range(count)
