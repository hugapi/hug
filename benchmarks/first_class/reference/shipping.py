from typing import Annotated

import typer


def shipping(weight: Annotated[float, typer.Argument(min=0)], rate: float = 1.25):
    print(weight * rate)


if __name__ == "__main__":
    typer.run(shipping)
