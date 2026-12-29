# Frozen black-box outcomes

Frozen before implementation at base e3e45b55. Use fictional local inputs.
Keep failures visible. A rejected input must succeed after correction.

1. Hello HTTP returns a named greeting, missing required name fails.
2. Shipping CLI calculates weight times rate, rejects negative weight.
3. Nested HTTP CRUD scopes an item to its parent, returns 201 with Location,
   reads and replaces it, deletes with 204, then returns 404.
4. File conversion CLI converts CSV to JSON, missing file fails cleanly.
5. Journal HTTP denies missing and invalid credentials, each of two valid
   actors sees only their own entry.
6. SQLite inventory HTTP persists a stock update across requests and rejects
   negative stock without mutation.
7. Nested CLI users list filters by a short or long option, help succeeds,
   invalid option fails.
8. HTTP exporter streams ordered NDJSON records, invalid count fails.
9. Third-party adapter CLI converts a Unicode domain using idna, invalid label fails.
10. Shared HTTP and CLI double a bounded integer, reject out-of-range values
    and agree with direct Python for valid values.
