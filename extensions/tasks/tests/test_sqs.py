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

    def test_loopback_redelivery(self):
        """Reject the first delete request after a committed non-repeatable job."""
        import json
        import threading
        from http.server import BaseHTTPRequestHandler, HTTPServer

        import boto3
        from botocore import UNSIGNED
        from botocore.config import Config
        from botocore.exceptions import ClientError

        requests = []
        pending = []

        class LocalQueue(BaseHTTPRequestHandler):
            def log_message(self, *_):
                pass

            def do_POST(self):
                operation = self.headers["X-Amz-Target"].split(".")[-1]
                data = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                requests.append((operation, data))
                response = {}
                status = 200
                if operation == "SendMessage":
                    pending.append(data["MessageBody"])
                elif operation == "ReceiveMessage":
                    if pending:
                        response = {
                            "Messages": [
                                {
                                    "Body": pending[0],
                                    "ReceiptHandle": str(len(requests)),
                                }
                            ]
                        }
                elif operation == "DeleteMessage":
                    if data["ReceiptHandle"] == "2":
                        status = 503
                        response = {
                            "__type": "ServiceUnavailable",
                            "message": "try later",
                        }
                    else:
                        pending.pop()
                else:
                    self.send_error(400)
                    return
                body = json.dumps(response).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/x-amz-json-1.0")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        server = self.enterContext(HTTPServer(("127.0.0.1", 0), LocalQueue))
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(thread.join, 5)
        self.addCleanup(server.shutdown)
        origin = f"http://127.0.0.1:{server.server_port}"
        client = boto3.client(
            "sqs",
            region_name="us-east-1",
            endpoint_url=origin,
            config=Config(
                signature_version=UNSIGNED,
                proxies={},
                retries={"total_max_attempts": 1},
                connect_timeout=2,
                read_timeout=2,
            ),
        )
        self.addCleanup(client.close)
        directory = Path(self.enterContext(tempfile.TemporaryDirectory()))
        queue = Queue(directory / "jobs")

        @task()
        def publish(value: str):
            with (directory / "published").open("x") as output:
                output.write(value)
            return "private receipt"

        future = queue.submit(publish, "private content")
        worker = Queue(directory / "jobs")
        worker.register(publish)
        url = origin + "/123456789012/jobs"
        Wakeups(queue, client=client, url=url).notify(future)
        consumer = Wakeups(worker, client=client, url=url)
        with self.assertRaises(ClientError):
            consumer.receive()
        self.assertEqual(future.result(1), "private receipt")
        self.assertEqual(consumer.receive(), "done")
        self.assertIsNone(consumer.receive())
        self.assertEqual(queue.get(future.id)["attempt"], 1)
        self.assertEqual((directory / "published").read_text(), "private content")
        self.assertNotIn("private", str(requests))
        self.assertEqual(requests[0][1], {"MessageBody": future.id, "QueueUrl": url})
        self.assertEqual(
            [r[0] for r in requests],
            [
                "SendMessage",
                "ReceiveMessage",
                "DeleteMessage",
                "ReceiveMessage",
                "DeleteMessage",
                "ReceiveMessage",
            ],
        )
