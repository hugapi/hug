"""Focused ports of the two archived database and Marshmallow probes."""

from contextlib import contextmanager
from datetime import timedelta

from marshmallow import fields, validate
from sqlalchemy import create_engine, text

import hug

routes = hug.Group()


@contextmanager
def connection(request):
    """Keep each demonstration database private to a single request."""
    engine = create_engine("sqlite://")
    try:
        with engine.begin() as db:
            yield db
    finally:
        engine.dispose()


@routes.get("/hello", provide={"_db": connection})
def hello(*, _db) -> str:
    _db.execute(text("create table words (id integer primary key, word text)"))
    for word in ("hello", "world", ":)"):
        _db.execute(text("insert into words(word) values (:word)"), {"word": word})
    return " ".join(
        row[0] for row in _db.execute(text("select word from words order by id"))
    )


@routes.get("/dateadd")
def dateadd(
    value: fields.DateTime(),
    addend: fields.Int(validate=validate.Range(min=1)),
    unit: fields.Str(validate=validate.OneOf(["minutes", "days"])) = "days",
) -> dict[str, str]:
    """Preserve the supplied wall time without inventing a timezone."""
    return {"result": (value + timedelta(**{unit: addend})).isoformat()}
