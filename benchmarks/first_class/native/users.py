from typing import Annotated

import hug

app = hug.Group()
users = hug.Group()


@users.cli("list")
def list_users(role: Annotated[str, hug.Option("-r")] = "") -> list[str]:
    roles = {"sun": "editor", "moon": "reader"}
    return [name for name in roles if not role or roles[name] == role]


app.include(users, name="users")

if __name__ == "__main__":
    raise SystemExit(app.main())
