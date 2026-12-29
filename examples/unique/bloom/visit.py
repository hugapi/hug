"""Plan a watering window without scheduling a notification."""

from datetime import date, datetime, time, timedelta

import hug


def care_visit(day: date, at: time = time(9, 30), until: datetime | None = None):
    start = datetime.combine(day, at)
    if until is not None and until <= start:
        return hug.Response({"error": "End the visit after it starts."}, status=400)
    plan = {"Start": start.isoformat(timespec="milliseconds")}
    if until is not None:
        plan["End"] = until.isoformat(timespec="milliseconds")
        plan["Minutes available"] = (until - start) // timedelta(minutes=1)
    return plan


routes = hug.Group()
routes.post("/api/visit")(care_visit)

if __name__ == "__main__":
    import uvicorn

    from hug.surface.web import application

    uvicorn.run(
        application(routes, "visit-site", host="127.0.0.1:8735"),
        host="127.0.0.1",
        port=8735,
    )
