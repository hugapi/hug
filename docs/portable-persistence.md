# Portable persistence and synchronization

[HOPE 334](https://github.com/hugapi/HOPE/blob/5604e05c2b6c2daac9c13272efc9348bb518d591/all/HOPE-334--Portable-Persistence-and-Synchronization.md)
defines the shared studio and framework contract. This experiment is for
fictional data only. It has no production identity or mobile deployment.

## Try the same journal twice

With the development wheel installed, run from the checkout. The second
command requires the optional test dependency `moto[dynamodb]` (tested
with 5.2.7). Both commands use temporary directories and fake identities.

```bash
python -IB examples/shared_journal/rehearse.py
python -IB examples/shared_journal/rehearse.py --emulate-aws
```

Both print one confirmed entry at revision 1 even after losing the first
reply. After the first user corrects it, the second user's stale edit
stays in conflict. Both clients see entry 1 at revision 2.

Start with the local app (`examples/shared_journal/file.py`). Copy it
to an empty directory and run `hug ui file.py`. Local `add` returns an
integer ID. To experiment with disconnection, bind the same record to a
new dedicated local replica. The writer and correction calls stay the same.

```python
from hug import sync

activities = sync.replica(
    "ari.sqlite3", "activities", Activity, household="workshop", subject="ari"
)
```

Here `add` and `update` return local operation tokens. Use
`activities.operations()[token]["state"]` to distinguish pending,
confirmed, conflict and failed. Keep that queue private. It contains
original draft values. A cache read via `snapshots(limit=10).items`
shows confirmed records from the most recent pull. Only the newest
1–100 records can be selected this way. The local database retains the
complete bounded snapshot. There is no cursor or automatic polling.

The trusted server chooses one provider. Only its administrator calls
`set_members`. Each member can read and edit every shared field. Use a
dedicated flat projection without private fields or references. There
is no per-field permission or arbitrary transition hook.

```python
authority = sync.sqlite("authority.sqlite3").collection("activities", Activity)
authority.set_members("workshop", ["ari", "sky"])
# Local rehearsal with a simulated identity
activities.sync(authority.connect("ari"))
```

For the AWS adapter replace the provider with
`sync.dynamodb(client, "workshop")` using a low-level server-side client
and an existing table with string partition key `scope`. The emulator
uses on-demand billing mode. No table is created by the adapter.
The authority reads one document consistently and checks its generation
on [conditional replacement](https://docs.aws.amazon.com/amazondynamodb/latest/APIReference/API_PutItem.html).
Membership, records, revisions and receipts share that condition.
Changing provider does not copy existing data.

For a future hosted deployment, `sync.gateway(authority, issuer=...,
client_id=..., scope=...)` is a Lambda handler for an HTTP API v2 POST.
It relies on a trusted [API Gateway JWT authorizer](https://docs.aws.amazon.com/apigateway/latest/developerguide/http-api-jwt-authorizer.html)
verifying Cognito access tokens. Require the audience, issuer and scope
at the gateway and restrict invocation to that integration. Never accept
arbitrary Lambda events as authentication. Verified subjects come from
the gateway. The subject in a replica request is only a consistency check.
Use one issuer and dataset per backend and separate private storage per
account. No client should hold AWS credentials. HTTPS transport, login,
token renewal and deployment have not been exercised.

## Limits and recovery

- Each authority document, including receipts and membership, is limited
  to 256 KiB of serialized JSON. Operations are limited to 64 KiB.
  Contention retries stop after six attempts. The service reads and
  replaces a whole document. This trades scalability for one atomic
  decision. No partitioning, receipt expiration or compaction yet.
- Replay uses a durable token scoped by collection, household and subject.
  Reusing it for other content fails. Pending operations dispatch in
  capture order and each reply commits locally before proceeding. A
  timeout leaves the unknown operation pending. A failed final refresh
  can be retried without resending acknowledged work. A conflict needs
  an explicit new correction from a fresh revision. An invalid record
  returns failed. Infrastructure or capacity errors can block the queue.
- The event's aware time comes from the writer. The authority assigns
  recording time once. Synchronization time comes from the receiving
  client. Only revisions decide whether an edit is stale.
- SQLite files are plaintext. Revocation blocks further service access
  but cannot erase a disconnected cache. No remote wipe, device key
  storage, account switching or background transfer is implemented.
  Never reuse replica files for another service. Schema drift is refused.
  Do not switch authorities, restore over active writers or migrate
  existing databases with this trial. No import or cutover tool exists.

## Recover a local upgrade with work still queued

Run `python -IB -m unittest discover -s tests -p test_sync_migration.py`
from a checkout with Hug installed. The test uses disposable SQLite files.
One operation reached the authority but its acknowledgement was lost.
Another has never been sent. Both must still appear as pending.

The rehearsal interrupts a local collection upgrade after backfilling
the records in the same database as the outbox. It forces uncommitted pages
to disk before stopping the process. An ordinary read opens SQLite
read-only. If SQLite reports that the interrupted transaction needs rollback,
Hug opens the existing database for recovery, then reads it read-only.
Keep the database and journal together and make sure SQLite can write
during recovery. No application operation is retried by opening the file.

The rehearsal compares the recovered
file with the pre-upgrade backup, restores to a fresh path and verifies
account separation and the original operation tokens. Only the restored
copy reconnects. After revocation the queue must still be intact. Once
membership is restored, replay confirms both writes at revision one.
An old client cannot write to the upgraded collection.

The replicated record format stays fixed. A mismatched replica refuses
synchronization before dispatch. Keep the matching code and backup until
a separate migration has been reviewed. This exercise covers one
quiescent device and one unchanged authority.

## Installed studio evidence

The [studio authoring ledger](https://github.com/hugapi/hug/blob/codex/hug-3-designer/designer/VISUAL_AUTHORING.md)
tracks the editor separately. The studio team tested build `53c5fca0`
with framework wheel digest prefix `36bccb50` and renderer `0713853b`.
Linux Flutter under KWin and Flutter web in Chromium inspected the fictional
journal, selected its writer and displayed all four synthetic states without
opening a provider or reading records. The inspector withheld names of
storage resources and left access policy unknown.

Both hosts also created a local SQLite journal from a blank sketch, with
cancellation and source review. After standalone restart the one record
retained its identity, revision and contents. Chromium verified one write
and one refresh. These editor checks did not exchange records with AWS.

## Joint acceptance checklist

- [x] Reopen local SQLite and offline drafts across Python processes.
- [x] Exercise the same append, correction and snapshot operations
  against SQLite and emulated DynamoDB. Simulate two distinct gateway
  subjects, another household, missing claims and revocation during commit.
- [x] Check one write then one read, lost create and correction replies,
  refresh-only retry, stale edits, failed validation, concurrent local
  capture, schema drift and rollback of a rejected cache replacement.
- [x] Describe direct, unambiguous public operations statically in Rust
  without serializing paths, identities, table names or argument values.
- [x] Verify both installed studio hosts against these descriptions,
  synthetic states and reviewed changes. Unknown calls stay unknown.
- [x] Run the [HOPE 335 linked journal](linked-journal.md) against both
  providers in both reconnect orders. Verify lost replies, distinct records
  with identical labels, stale changes, archive, rejected parent, uniqueness,
  missing targets and denial on receipt replay.
- [x] Inspect the linked models in both studio hosts without loading data.
  Reopen the synchronized SQLite replica independently on Linux and Chromium.
- [ ] Offer explicit dependent draft repair and repeat with authenticated
  clients, including revocation while disconnected.
- [x] Exercise [Unique](unique.md) in exact and folded modes. Check the
  direct SQLite race and migration recheck, contention on both authorities,
  independent households, rejected parent and child, replay and draft retention.
- [x] Recover an interrupted additive SQLite upgrade alongside pending work.
- [ ] Prove a change of replica schema or authority with pending work,
  including a single-writer cutover and verified restore.
- [ ] Separately authorize and verify hosted AWS, Cognito login, HTTPS,
  restricted invocation, limits and costs. No live provisioning in this trial.
- [ ] Test real Android and iOS offline capture and authenticated reconnection,
  local protection and account isolation. Add subscriptions and reminders
  only with explicit consent, deduplication and revocation behavior.
