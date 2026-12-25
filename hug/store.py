"""hug/store.py.

A collection of native stores which can be used with, among others, the session middleware.

Copyright (C) 2016 Timothy Edmund Crosley

Permission is hereby granted, free of charge, to any person obtaining a copy of this software and associated
documentation files (the "Software"), to deal in the Software without restriction, including without limitation
the rights to use, copy, modify, merge, publish, distribute, sublicense, and/or sell copies of the Software, and
to permit persons to whom the Software is furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all copies or
substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED
TO THE WARRANTIES OF MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL
THE AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER LIABILITY, WHETHER IN AN ACTION OF
CONTRACT, TORT OR OTHERWISE, ARISING FROM, OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR
OTHER DEALINGS IN THE SOFTWARE.

"""

from copy import deepcopy
import json
import sqlite3
from threading import RLock

from hug.exceptions import StoreKeyNotFound


def _merge(current, original, updated):
    """Preserve concurrent changes to other top-level session keys."""
    for key in original.keys() - updated.keys():
        current.pop(key, None)
    for key, value in updated.items():
        if key not in original or original[key] != value:
            current[key] = value
    return current


class InMemoryStore:
    """Thread-safe process-local store. Values are copied on read and write."""

    def __init__(self):
        self._data = {}
        self._lock = RLock()

    def get(self, key):
        with self._lock:
            try:
                return deepcopy(self._data[key])
            except KeyError:
                raise StoreKeyNotFound(key)

    def exists(self, key):
        with self._lock:
            return key in self._data

    def set(self, key, data):
        with self._lock:
            self._data[key] = deepcopy(data)

    def delete(self, key):
        with self._lock:
            self._data.pop(key, None)

    def commit_session(self, key, original, updated):
        with self._lock:
            self.set(key, _merge(self.get(key), original, updated))


class SQLiteStore:
    """JSON session storage in a local SQLite database. Call close() on shutdown."""

    def __init__(self, path):
        self._lock = RLock()
        self._db = sqlite3.connect(path, check_same_thread=False)
        self._db.execute(
            "CREATE TABLE IF NOT EXISTS hug_sessions (sid TEXT PRIMARY KEY, data TEXT NOT NULL)"
        )

    def close(self):
        with self._lock:
            self._db.close()

    def get(self, key):
        with self._lock:
            row = self._db.execute("SELECT data FROM hug_sessions WHERE sid=?", (key,)).fetchone()
        if row is None:
            raise StoreKeyNotFound(key)
        return json.loads(row[0])

    def exists(self, key):
        with self._lock:
            return (
                self._db.execute("SELECT 1 FROM hug_sessions WHERE sid=?", (key,)).fetchone()
                is not None
            )

    def _write(self, key, data):
        self._db.execute(
            "INSERT OR REPLACE INTO hug_sessions VALUES (?, ?)", (key, json.dumps(data))
        )

    def set(self, key, data):
        with self._lock, self._db:
            self._write(key, data)

    def delete(self, key):
        with self._lock, self._db:
            self._db.execute("DELETE FROM hug_sessions WHERE sid=?", (key,))

    def commit_session(self, key, original, updated):
        with self._lock, self._db:
            self._db.execute("BEGIN IMMEDIATE")
            self._write(key, _merge(self.get(key), original, updated))


class RedisStore:
    """JSON sessions using a caller-provided redis-py client."""

    def __init__(self, client, prefix="hug:session:"):
        self.client = client
        self.prefix = prefix

    def get(self, key):
        data = self.client.get(self.prefix + key)
        if data is None:
            raise StoreKeyNotFound(key)
        return json.loads(data)

    def exists(self, key):
        return bool(self.client.exists(self.prefix + key))

    def set(self, key, data):
        self.client.set(self.prefix + key, json.dumps(data))

    def delete(self, key):
        self.client.delete(self.prefix + key)

    def commit_session(self, key, original, updated):
        name = self.prefix + key

        def save(pipe):
            current = pipe.get(name)
            if current is None:
                raise StoreKeyNotFound(key)
            data = _merge(json.loads(current), original, updated)
            pipe.multi()
            pipe.set(name, json.dumps(data), keepttl=True)

        self.client.transaction(save, name)


class MongoStore:
    """JSON sessions using a dedicated PyMongo collection."""

    def __init__(self, collection):
        self.collection = collection

    def get(self, key):
        row = self.collection.find_one({"_id": key})
        if row is None:
            raise StoreKeyNotFound(key)
        return json.loads(row["data"])

    def exists(self, key):
        return self.collection.find_one({"_id": key}, {"_id": 1}) is not None

    def set(self, key, data):
        self.collection.update_one({"_id": key}, {"$set": {"data": json.dumps(data)}}, upsert=True)

    def delete(self, key):
        self.collection.delete_one({"_id": key})

    def commit_session(self, key, original, updated):
        for _ in range(10):
            row = self.collection.find_one({"_id": key})
            if row is None:
                raise StoreKeyNotFound(key)
            data = _merge(json.loads(row["data"]), original, updated)
            result = self.collection.update_one(
                {"_id": key, "data": row["data"]}, {"$set": {"data": json.dumps(data)}}
            )
            if result.matched_count:
                return
        raise RuntimeError("Too many concurrent session changes")
