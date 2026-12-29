"""Exercise the real SDK with no credentials or network."""

import importlib.util
import tempfile
import unittest
from pathlib import Path

from hug_tasks import Queue, task
from hug_tasks.sqs import Wakeups


@unittest.skipUnless(importlib.util.find_spec("boto3"), "requires hug-tasks[sqs]")
class Messages(unittest.TestCase):
    def test_duplicate(self):
        import boto3
        from botocore import UNSIGNED
        from botocore.config import Config
        from botocore.stub import Stubber

        client = boto3.client(
            "sqs", region_name="us-east-1", config=Config(signature_version=UNSIGNED)
        )
        url = "https://sqs.us-east-1.amazonaws.com/123456789012/local"
        calls = []

        @task()
        def work():
            calls.append(1)

        with tempfile.TemporaryDirectory() as directory, Stubber(client) as stub:
            queue = Queue(Path(directory) / "jobs")
            future = queue.submit(work)
            adapter = Wakeups(queue, client=client, url=url)
            stub.add_response(
                "send_message", {}, {"QueueUrl": url, "MessageBody": future.id}
            )
            adapter.notify(future)
            for receipt in ("first", "second"):
                stub.add_response(
                    "receive_message",
                    {"Messages": [{"Body": future.id, "ReceiptHandle": receipt}]},
                    {"QueueUrl": url, "MaxNumberOfMessages": 1},
                )
                stub.add_response(
                    "delete_message", {}, {"QueueUrl": url, "ReceiptHandle": receipt}
                )
                self.assertEqual(adapter.receive(), "done")
            stub.assert_no_pending_responses()
            self.assertEqual(calls, [1])
