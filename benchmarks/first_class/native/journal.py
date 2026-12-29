import hug

entries = {"sun": "apricot", "moon": "blueberry"}


def identify(request):
    actors = {"Bearer day": "sun", "Bearer night": "moon"}
    if request.authorization not in actors:
        raise PermissionError
    return actors[request.authorization]


@hug.get("/journal", provide={"_actor": identify})
def journal(*, _actor) -> str:
    return entries[_actor]
