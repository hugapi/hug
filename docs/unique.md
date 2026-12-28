# Reserve a name when saving

```python
from dataclasses import dataclass
from typing import Annotated

import hug


@dataclass
class Activity:
    name: Annotated[str, hug.Unique()]
```

By default, Reading and reading can coexist. To reserve both spellings with
one write, use a reusable type for the field and matching form inputs.

```python
ActivityName = Annotated[str, hug.Unique(case_sensitive=False)]


@dataclass
class Activity:
    name: ActivityName
```

With the experimental wheel and Flutter installed, copy the
[fictional journal](../examples/unique_journal/file.py) into a disposable folder
and run `hug web file.py` or `hug ui file.py`. Enter Reading, then reading.
The second submission should leave the input intact. Change it to Sketch
and submit again. To rename, use the entry and revision shown in Recent.

## What is guaranteed

- Ordinary Python construction and editing remain unchanged. Inspection
  resolves direct declarations and supported local aliases without reading
  storage. A form showing a text box has made no reservation.
- A normal SQLite collection reserves each field separately across its
  rows. Do not mix households in one local collection and expect per-user
  uniqueness. Synchronized groups scope each key to the authorized household,
  collection and field. Every group member can read and change those records.
- Exact mode compares code points. Folded mode uses NFC, Unicode case folding
  and NFC again, retaining the supplied spelling. Spaces matter and empty text
  counts. Multiple nulls are allowed. Use a nullable alias such as
  `ActivityName | None`. The folded schema includes the Unicode version.
- An update checks the revision before excluding its own row. A successful
  rename frees the old name. Archive retains it. There is no hard delete
  in this experiment. A name is never used to reconnect a relationship.
- Local writes hold the SQLite write lock while checking and committing.
  This version scans the collection for each write with an active key.
  Use it for small collections. Raw SQL outside hug bypasses this check.
  Direct duplicate writes raise `hug.InputError` with a field name and safe
  message. A single matching record argument can receive a dotted correction.
  Where two arguments use the same model, catch the error in the writer
  and address the correct public field explicitly.
- `sync.model` inherits text keys from its collections. Keep model-level
  `unique={Membership: [("person", "activity")]}` for reference pairs.
  Declaring two independent unique fields would forbid sharing either value.

## Existing local data

First declare the rule on one existing text field and bind the same SQLite
collection using the revised dataclass. Review the plan before applying it.

```python
plan = activities.plan_migration(unique="name")
print(plan.fields, plan.records)
```

If duplicates exist, resolve them deliberately using the original schema.
The error identifies the field without naming another record. In a separate
approved step, choose a fresh private backup path.

```python
activities.migrate(unique="name", backup="before-name-rule.sqlite3")
```

Migration scans again under the write lock and preserves IDs and revisions.
Changing the comparison mode, changing Unicode version for a folded key,
or introducing a synchronized schema change needs a separate migration.
These transitions are refused. Studio inspection cannot migrate a database.

## Disconnected changes

The [synchronization authority](portable-persistence.md) checks membership
before comparing values. SQLite and the DynamoDB adapter commit the decision,
receipt and rows together, rechecking on contention. An offline draft may
be rejected locally against a cached peer or remain pending until the server
decides. In private operation history, a duplicate has state `failed` and
`duplicate` names the field. A stale revision has state `conflict`.

For a lost reply, retry synchronization with the same durable outbox. A
confirmed operation keeps its ID. For a failed creation, review the retained
draft, choose a new name and create a new operation. After confirmation,
explicitly re-create any rejected dependents with the new ID. Never relink
by matching text. Do not publish raw operation history.

See the [provider tests](../tests/test_unique.py), [installed Chromium
exercise](../flutter/test_unique_live.py) and
[HOPE 332](https://github.com/hugapi/HOPE/blob/5604e05c2b6c2daac9c13272efc9348bb518d591/all/HOPE-332--First-Class-Invariants.md#unique-text-at-commit).
