"""Monitor real system load on hosts supporting getloadavg."""

import os

import hug

routes = hug.Group()


@routes.get("/api/sample")
def sample():
    return {"value": round(os.getloadavg()[0], 2), "cpus": os.cpu_count()}


if __name__ == "__main__":
    import uvicorn

    from hug.surface.web import application

    uvicorn.run(
        application(routes, "site", host="127.0.0.1:8732"), host="127.0.0.1", port=8732
    )
