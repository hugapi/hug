"""The same black-box checks run against both installed stacks."""

import json
import sqlite3
from contextlib import closing


def check(condition, detail):
    if not condition:
        raise AssertionError(detail)


def hello(app):
    with app.serve() as api:
        api.reject("/hello", "name")
        api.get("/hello?name=Sun", "Hello, Sun!")
        api.get("/hello?name=Moon", "Hello, Moon!")


def shipping(app):
    app.cli("--", "-1", error="weight")
    app.cli("0", expected=0)
    app.cli("3", expected=3.75)
    app.cli("2.5", "--rate", "4", expected=10)


def crud(app):
    collection = "/shelves/1/items"
    item = collection + "/7"
    other = "/shelves/2/items/7"
    with app.serve() as api:
        response, data = api.request(
            collection, "POST", {"item": 7, "title": "seed"}, status=201
        )
        check(response.getheader("Location") == item, "wrong Location")
        check(json.loads(data) == "seed", data)
        api.get(item, "seed")
        api.request(other, status=404)
        api.request(other, "PUT", {"title": "oak"}, status=404)
        api.request(other, "DELETE", status=404)
        api.get(item, "seed")
        _, data = api.request(item, "PUT", {"title": "tree"})
        check(json.loads(data) == "tree", data)
        api.get(item, "tree")
        response, data = api.request(item, "DELETE", status=204)
        check(not data and not response.getheader("Content-Length"), "nonempty 204")
        api.request(item, status=404)


def convert(app):
    app.cli("missing.csv", error="file")
    (app.cwd / "fruit.csv").write_text('name,price\n"pear, red",2\nfig,3\n')
    app.cli(
        "fruit.csv",
        expected=[{"name": "pear, red", "price": "2"}, {"name": "fig", "price": "3"}],
    )


def journal(app):
    with app.serve() as api:
        for auth in (None, "Bearer wrong"):
            _, body = api.request("/journal", auth=auth, status=403)
            check(
                b"apricot" not in body and b"blueberry" not in body,
                "denial leaked entry",
            )
            api.get("/journal", "apricot", auth="Bearer day")
            api.get("/journal", "blueberry", auth="Bearer night")


def inventory(app):
    with app.serve() as api:
        api.get("/stock", 0)
        for stock in (7, 12):
            _, data = api.request("/stock", "POST", {"stock": stock})
            check(json.loads(data) == stock, data)
            api.get("/stock", stock)
            api.reject("/stock", "stock", {"stock": -1})
            api.get("/stock", stock)
        api.request("/stock", "POST", {"stock": 3})
        api.get("/stock", 3)
    with closing(
        sqlite3.connect((app.cwd / "stock.db").as_uri() + "?mode=ro", uri=True)
    ) as db:
        check(db.execute("SELECT stock FROM inventory").fetchall() == [(3,)], "SQLite")
    with app.serve() as api:
        api.get("/stock", 3)


def users(app):
    app.cli("users", "list", "--help", help_terms=["--role", "-r"])
    app.cli("users", "list", "--unknown", error="unknown")
    app.cli("users", "list", expected=["sun", "moon"])
    for flag in ("-r", "--role"):
        app.cli("users", "list", flag, "reader", expected=["moon"])
        app.cli("users", "list", flag, "editor", expected=["sun"])


def export(app):
    with app.serve() as api:
        api.reject("/export?count=-1", "count")
        for count in (3, 21):
            api.connection.request("GET", f"/export?count={count}")
            response = api.connection.getresponse()
            check(response.status == 200, response.status)
            check(
                response.headers.get_content_type() == "application/x-ndjson",
                "NDJSON type",
            )
            check(response.chunked, "expected HTTP/1.1 chunked stream")
            for i in range(count):
                line = response.readline()
                check(line.endswith(b"\n") and json.loads(line) == i, line)
            check(not response.read(), "extra stream data")


def domain(app):
    app.cli("bad..example", error="label")
    app.cli("bücher.example", text="xn--bcher-kva.example")
    app.cli("café.example", text="xn--caf-dma.example")


def double(app, limit=10):
    with app.serve() as api:
        for bad, good in ((-1, 0), (limit + 1, limit), (limit + 2, 4)):
            api.reject(f"/double?value={bad}", "value")
            app.cli("--", str(bad), error="value")
            direct = app.python("-c", f"from app import double; print(double({good}))")
            check(json.loads(direct) == 2 * good, direct)
            api.get(f"/double?value={good}", 2 * good)
            app.cli(str(good), expected=2 * good)


CASES = (
    hello,
    shipping,
    crud,
    convert,
    journal,
    inventory,
    users,
    export,
    domain,
    double,
)
