"""Session contract shared by local and optional network stores."""

from concurrent.futures import ThreadPoolExecutor
from http.cookies import SimpleCookie

import pytest

import hug
from hug.exceptions import StoreKeyNotFound
from hug.store import InMemoryStore, SQLiteStore, RedisStore, MongoStore


@pytest.fixture(params=["memory", "sqlite", "redis", "mongo"])
def backend(request, tmp_path):
    if request.param == "memory":
        yield InMemoryStore()
    elif request.param == "sqlite":
        store = SQLiteStore(str(tmp_path / "sessions.db"))
        try:
            yield store
        finally:
            store.close()
    elif request.param == "redis":
        yield RedisStore(pytest.importorskip("fakeredis").FakeRedis())
    else:
        yield MongoStore(pytest.importorskip("mongomock").MongoClient().test.sessions)


def test_session_round_trip(backend, hug_api):
    hug_api.http.add_middleware(hug.middleware.SessionMiddleware(backend))

    @hug.get("/count", api=hug_api)
    def count(request):
        data = request.context["session"]
        data["count"] = data.get("count", 0) + 1
        return data["count"]

    client = hug.test.Client(hug_api)
    response = client.get("/count", headers={"Cookie": "sid=unknown"})
    sid = SimpleCookie(response.headers_dict["set-cookie"])["sid"].value
    assert sid != "unknown"
    assert backend.get(sid) == {"count": 1}
    assert client.get("/count", headers={"Cookie": "sid=" + sid}).data == 2
    assert backend.get(sid)["count"] == 2


def test_concurrent_changes_and_invalidated_session(backend):
    backend.set("s", {"keep": 1, "old": 2})
    original = backend.get("s")
    backend.get("s").clear()
    assert backend.get("s") == original

    def save(i):
        backend.commit_session("s", original, {"keep": 1, str(i): i})

    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(save, range(8)))
    assert backend.get("s") == dict({"keep": 1}, **{str(i): i for i in range(8)})
    backend.delete("s")
    with pytest.raises(StoreKeyNotFound):
        save(9)
    assert not backend.exists("s")
