from typing import Annotated

from fastapi import Depends, FastAPI, Header, HTTPException

app = FastAPI()
entries = {"sun": "apricot", "moon": "blueberry"}


def identify(authorization: Annotated[str | None, Header()] = None):
    actors = {"Bearer day": "sun", "Bearer night": "moon"}
    if authorization not in actors:
        raise HTTPException(403)
    return actors[authorization]


@app.get("/journal")
def journal(actor: Annotated[str, Depends(identify)]) -> str:
    return entries[actor]
