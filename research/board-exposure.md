# Can a field rename change who sees it?

The [board](../examples/board/board.py) stores a post with a private
`_email`. The table selects two fields explicitly. A reviewer looking
only at the table could miss an expanded JSON result.

In separate disposable directories, save one synthetic post per version.
The second copy changes only the dataclass field name to `email`. Keep
databases separate because the stored schema changes. Use a fresh browser
for the table check. The submitting form deliberately retains its own email
after a save.

| Observation | Stock board | Renamed field |
| --- | --- | --- |
| SQLite record | Address in `_email` | Address in `email` |
| `hug run recent_posts` | Creation time and message | Adds address |
| `hug serve recent_posts`, POST `/recent-posts` with `{}` | Same public fields as command | Adds address |
| `hug dev board.py`, GET `/` and refresh with `X-Hug-Table: recent_posts` | Creation time and message | Still only creation time and message |

The standalone API above requires an explicit launch. Serving the authored
board alone registers only the page. To check the source before any launch,
save `hug inspect recent_posts --json` on each version and compare with
`hug diff --strict before.json after.json`. The added public `email` now
requires review. The reader returns `hug.Page[Post]` directly from storage.

For the separate registration check, add
`hug.post("/history")(recent_posts)` to each disposable copy and capture
`hug inspect --runtime board.py --json` in trusted environments. Comparing
these snapshots reports a new `items.email` on POST `/history` and unknown
output for the HTML page. No snapshot establishes the caller's permissions.

The [installed test](../tests/test_board_exposure.py) also requests the
private column on the stock board. Both full and partial reads fail without
returning rows. This is an invalid application declaration. The same check flags a
misspelled public column on this directly declared reader before any row
is read. An actual [permission denial](../tests/test_resource_partial.py) is a separate case.

```sh
python -IB -m unittest discover -s tests -p test_board_exposure.py
cargo test -p hug-source --test declared_columns
```

On Linux x86-64 with CPython 3.12, the six installed cases passed with
development wheel SHA-256
`1ddd431e4f1a7166d89139c086225e8f1642d416e8fd8c0963d140f6283e7c3b`.
Both source tests passed, including imported, wrapped and shadowed reader
cases where this comparison is deliberately skipped.
