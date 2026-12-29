import json
from typing import Annotated

import typer

app = typer.Typer()
users = typer.Typer()
app.add_typer(users, name="users")


@users.command("list")
def list_users(role: Annotated[str, typer.Option("--role", "-r")] = ""):
    roles = {"sun": "editor", "moon": "reader"}
    print(json.dumps([name for name in roles if not role or roles[name] == role]))


if __name__ == "__main__":
    app()
