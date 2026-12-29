"""Optional SQS wakeups for workers sharing the local queue database."""

import re


class Wakeups:
    def __init__(self, queue, *, client, url):
        self.queue = queue
        self.client = client
        self.url = url

    def notify(self, future):
        if not self.queue._same_store(future.queue):
            raise ValueError("Use a future from this queue")
        self.queue.get(future.id)
        self.client.send_message(QueueUrl=self.url, MessageBody=future.id)

    def receive(self):
        response = self.client.receive_message(QueueUrl=self.url, MaxNumberOfMessages=1)
        for message in response.get("Messages", []):
            job = message["Body"]
            if not re.fullmatch("[0-9a-f]{32}", job):
                raise ValueError("Invalid queue notification")
            self.queue.run_one({job})
            state = self.queue.get(job)["state"]
            if state not in ("queued", "running"):
                self.client.delete_message(
                    QueueUrl=self.url, ReceiptHandle=message["ReceiptHandle"]
                )
            return state
