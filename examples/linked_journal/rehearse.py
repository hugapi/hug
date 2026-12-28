"""Rehearse two offline workshop members. Only disposable data and simulated identities."""

import argparse
import runpy
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory

from hug import sync


def exercise(home, provider, order, definitions):
    Activity, Person, Event, model = (
        definitions[k] for k in ("Activity", "Person", "Event", "model")
    )
    server = provider.collection("journal", model)
    server.set_members("studio", ["ari", "sky"])

    def client(subject):
        return sync.replica(
            home / f"{subject}.db",
            "journal",
            model,
            household="studio",
            subject=subject,
        )

    expected = {}
    for subject in order:
        local = client(subject)
        project = local.collection(Activity).add(Activity("Glazing"))
        person = local.collection(Person).add(Person(subject))
        entry = local.collection(Event).add(Event(project, person, datetime.now(UTC)))
        expected[subject] = (project, person, entry)
        assert client(subject).collection(Event).get(entry).record.activity == project
    assert expected["ari"][0] != expected["sky"][0]

    def lost(message):
        server.connect(order[0])(message)
        raise TimeoutError("Lost the first creation reply")

    try:
        client(order[0]).sync(lost)
    except TimeoutError:
        pass
    for subject in reversed(order):
        client(subject).sync(server.connect(subject))
    for subject in order:
        cache = client(subject)
        cache.sync(server.connect(subject))
        assert len(cache.collection(Event).snapshots().items) == 2
        assert len(cache.collection(Activity).snapshots().items) == 2
        assert all(op["state"] == "confirmed" for op in cache.operations().values())
    key = expected["ari"][0]
    client("ari").collection(Activity).update(key, 1, title="Blue glaze")
    client("ari").sync(server.connect("ari"))
    stale = client("sky").collection(Activity).update(key, 1, title="Old draft")
    receipts = client("sky").sync(server.connect("sky"))
    assert receipts[stale]["state"] == "conflict"
    for subject in order:
        cache = client(subject)
        for user, (project, person, entry) in expected.items():
            event = cache.collection(Event).get(entry)
            assert (event.record.activity, event.record.person, event.revision) == (
                project,
                person,
                1,
            )
            activity = cache.collection(Activity).get(project)
            assert activity.record.title == (
                "Blue glaze" if user == "ari" else "Glazing"
            )
            assert cache.collection(Person).get(person).record.name == user
    return server, client, expected


def emulated():
    import boto3

    sdk = boto3.client(
        "dynamodb",
        region_name="us-east-1",
        aws_access_key_id="testing",
        aws_secret_access_key="testing",
    )
    sdk.create_table(
        TableName="workshop",
        BillingMode="PAY_PER_REQUEST",
        KeySchema=[{"AttributeName": "scope", "KeyType": "HASH"}],
        AttributeDefinitions=[{"AttributeName": "scope", "AttributeType": "S"}],
    )
    return sync.dynamodb(sdk, "workshop")


if __name__ == "__main__":
    from contextlib import chdir, nullcontext

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--emulate-aws", action="store_true")
    args = parser.parse_args()
    if args.emulate_aws:
        from moto import mock_aws
    source = Path(__file__).resolve().with_name("file.py")
    for order in (("ari", "sky"), ("sky", "ari")):
        with (
            TemporaryDirectory() as folder,
            chdir(folder),
            mock_aws() if args.emulate_aws else nullcontext(),
        ):
            provider = emulated() if args.emulate_aws else sync.sqlite("server.db")
            exercise(Path(folder), provider, order, runpy.run_path(str(source)))
            print(
                " → ".join(order),
                "· two linked events, one rename, stale correction refused",
            )
