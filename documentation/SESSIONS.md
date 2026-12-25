# Session stores

Pass the store to the existing middleware constructor. Writes finish before hug
sends the cookie. Keep the default secure cookie flag for HTTPS deployments.

```python
import hug

api = hug.API(__name__)
store = hug.store.SQLiteStore("sessions.sqlite3")
api.http.add_middleware(hug.middleware.SessionMiddleware(store, cookie_path="/"))

@hug.get("/visits")
def visits(request):
    session = request.context["session"]
    session["visits"] = session.get("visits", 0) + 1
    return session["visits"]
```

| Store | Setup |
| --- | --- |
| `hug.store.InMemoryStore()` | One process. Data disappears on restart. Reads and writes copy values. |
| `hug.store.SQLiteStore(path)` | Use a writable local database outside any static directory. Call `close()` at shutdown. |
| `hug.store.RedisStore(client)` | Supply a configured redis-py client with Redis 6 or newer. The default key prefix is `hug:session:`. |
| `hug.store.MongoStore(collection)` | Supply a dedicated PyMongo collection. |

Install and configure Redis or PyMongo separately when needed. The application
owns those connections. Persistent stores require JSON-compatible values with
string keys. Concurrent writes to distinct top-level session keys are merged.
For conflicting writes to one key, the last commit wins. Use a database's atomic
operations for counters that must never lose increments. A deleted session is
not restored by an in-flight request.

A cookie expiration does not delete server-side records. Configure storage
retention separately. Existing custom stores can keep their `exists`, `get`,
and `set` methods. They can optionally implement
`commit_session(key, original, updated)` to merge changes atomically.
