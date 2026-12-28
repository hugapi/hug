# A journal with linked records

Two potters each create an activity called Glazing while offline. Each records
an event before either reconnects. After synchronization Ari renames one
activity Blue glaze. Only Ari’s event should show the new title.

Use the [example](../examples/linked_journal/file.py) with the development
wheel in a disposable folder. The installed responsive beta predates this API.

## Start with local SQLite

From the repository root, copy the fictional example to an empty directory.

```bash
trial=$(mktemp -d)
cp examples/linked_journal/*.py "$trial/"
cd "$trial"
hug design file.py
```

Follow Event → activity → Activity. Close studio and run `hug ui file.py`.
Add an activity and a person. Choose both in Record and save a note. Rename
the activity using the activity ID and revision in the table. Close the app
and run `hug web file.py`. The same event now shows the new title.
Both read the local workshop.sqlite3 in this folder.

```python
ActivityID = Annotated[int, hug.Reference(activities, label="title", archived="archived")]
```

The picker shows a label and ID. Event stores the ID. The reader resolves
each page with two batch lookups inside a transaction. Archive prevents new
links while existing history remains readable. Embed a value instead when
its original content belongs to the event. Local SQLite supports embedded
records. The linked synchronization experiment accepts flat public fields.

## Rehearse synchronization separately

From the same scratch folder run either command. Each uses temporary databases.
The second requires the optional test package `moto[dynamodb]`.

```bash
python -IB rehearse.py
python -IB rehearse.py --emulate-aws
```

To inspect a persistent pair of simulated clients, run the following once in
the fresh scratch folder. This creates separate authority.db, ari.db and sky.db
files. It does not upload or copy workshop.sqlite3.

```bash
python -IB - <<'PY'
import runpy
from pathlib import Path
from hug import sync

exercise = runpy.run_path("rehearse.py")["exercise"]
exercise(Path.cwd(), sync.sqlite("authority.db"), ("ari", "sky"), runpy.run_path("file.py"))
PY
hug ui replica_app.py
```

Close and try `hug web replica_app.py`. A new capture stays pending in Ari’s
local SQLite outbox across restarts. Synchronization requires an explicit
call. The sample uses simulated identities and contains no sign-in service.

## What changes when sharing

```python
model = sync.model(activities, people, events)
server = sync.sqlite("authority.db").collection("journal", model)
cache = sync.replica("ari.db", "journal", model, household="studio", subject="ari")
key = cache.collection(Activity).add(Activity("Firing"))
```

The collection declarations supply the schema. Include every referenced
collection from the same store. Owner and update hooks are unsupported.
In the rehearsal a trusted administrator sets membership. After authenticating
the user, the trusted side binds the subject with `server.connect(subject)`.
The client calls `cache.sync(send)`. The same model works with
`sync.dynamodb(client, table)`. See the [authority boundaries and limits](portable-persistence.md).
Every authorized household member can read and change all fields in this group.
An offline cache holds the last synchronized data and local changes. Revocation
blocks future server access, including replay, without erasing local copies.

A linked add returns a randomly generated positive integer up to 2⁵³ − 1.
An operation token identifies each attempt across retries. Each link also
pins the original creation token, so an ID collision cannot attach a dependent
event to another activity. The server checks membership, revision, links,
invariants and uniqueness within the household update. A failed parent and
its failed dependent stay in private operation history for recovery. Inspect
`cache.operations()` locally. It includes drafts and must not be logged.

An activity can have many events. For a one-to-one extension, declare
`unique={Detail: [("parent",)]}` on a model containing Detail. Null links
can repeat. For a membership association use a separate record with
`unique={Membership: [("person", "activity")]}`. Repeated journal events
are intentional, so the example leaves their pairs unrestricted.

## Verification and limits

Core 458583c0, renderer 9643b3fb and studio b235a5d8 were exercised in
isolated installations. Linux and Chromium studio followed the reference
without reading SQLite. Both standalone clients reopened the simulated
synchronized cache and exposed distinct IDs. Chromium at 390 pixels made two
picker lookups, one capture and one refresh. Reopening showed the pending
note with no second write. The [live test](../flutter/test_linked_live.py)
and [provider tests](../tests/test_linked_journal.py) use disposable data.
Static group and uniqueness discovery was extended separately in 6ac442be.
Revision eedfbc9c follows a single unambiguous sibling model from a supplied
source snapshot. A conflicting package or ambiguous group leaves the model
unresolved. This check neither imports Python nor opens the replica.

In a separate studio 27797881 trial, both hosts reviewed and undid a picker
label edit. Selecting the second duplicate label saved one event linked to
ID 2. Linux and Chromium reopened both confirmed links and a pending event
with its original token. The pending capture left the authority unchanged.

The bounded experiment has no hard deletion or automatic migration. Existing
local integer links can use the [reviewed SQLite migration](../tests/test_store_links.py)
where supported. A changed synchronized schema requires migration and is
refused. Custom primary keys, synchronized embedded records, dependent draft
repair, secure device storage and migration with pending work remain open.
No hosted AWS, real credentials, Android or iPhone devices were exercised.
