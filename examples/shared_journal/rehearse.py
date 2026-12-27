"""Run this fictional journal in a disposable directory with two local clients."""

from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory

from hug import sync


def _run(provider, root, activity):
    authority = provider.collection("activities", activity)
    authority.set_members("workshop", ["ari", "sky"])

    def client(subject):
        return sync.replica(
            root / (subject + ".sqlite3"),
            "activities",
            activity,
            household="workshop",
            subject=subject,
        )

    # Test identities only. Production callers cannot choose their own subject.
    ari = authority.connect("ari")
    sky = authority.connect("sky")
    token = client("ari").add(activity("Throw clay", datetime.now(UTC)))
    first = client("ari")
    second = client("sky")
    print("Offline after reopening", first.operations()[token]["state"])

    def lost_response(command):
        ari(command)
        raise TimeoutError("Simulated lost acknowledgement")

    try:
        first.sync(lost_response)
    except TimeoutError:
        print("Reply lost", first.operations()[token]["state"])
    (row,) = first.sync(ari).items
    print("Retried", first.operations()[token]["state"], row.id, row.revision)
    (older,) = second.sync(sky).items
    first.update(row.id, row.revision, title="Turn clay")
    first.sync(ari)
    stale = second.update(older.id, older.revision, title="Trim clay")
    (latest,) = second.sync(sky).items
    print("Second correction", second.operations()[stale]["state"], latest.record.title)
    print("Same entry on both clients", latest.id, latest.revision, latest.record.title)


if __name__ == "__main__":
    import argparse
    import runpy

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--emulate-aws", action="store_true")
    args = parser.parse_args()
    model = runpy.run_path(str(Path(__file__).with_name("file.py")))["Activity"]
    with TemporaryDirectory() as folder:
        home = Path(folder)
        if args.emulate_aws:
            import boto3
            from moto import mock_aws

            with mock_aws():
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
                    AttributeDefinitions=[
                        {"AttributeName": "scope", "AttributeType": "S"}
                    ],
                )
                _run(sync.dynamodb(sdk, "workshop"), home, model)
        else:
            _run(sync.sqlite(home / "authority.sqlite3"), home, model)
