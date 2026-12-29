import hug


@hug.get("/hello")
async def hello(name: str) -> str:
    return f"Hello, {name}!"
