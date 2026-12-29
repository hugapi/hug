import json
from typing import Annotated

from fastapi import FastAPI, Query
from fastapi.responses import StreamingResponse

app = FastAPI()


@app.get("/export")
def export(count: Annotated[int, Query(ge=1, le=100)]):
    lines = (json.dumps(i) + "\n" for i in range(count))
    return StreamingResponse(lines, media_type="application/x-ndjson")
