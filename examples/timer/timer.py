import hug


@hug.ui("/timer")
@hug.cli()
@hug.get("/seconds")
def seconds(minutes: int, extra: int = 0) -> int:
    """Convert minutes and leftover seconds to seconds."""
    return minutes * 60 + extra
