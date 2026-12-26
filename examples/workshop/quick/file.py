from dataclasses import dataclass
from datetime import UTC, datetime

import hug


@dataclass
class Finish:
    recorded: datetime


pieces = hug.store.sqlite("pieces.sqlite3").collection("pieces", Finish)


def finish():
    pieces.add(Finish(datetime.now(UTC)))


def recent(cursor=None, limit=5):
    return pieces.recent(cursor, limit).map(
        lambda item: {
            "finished": item.recorded.astimezone().strftime("%b %d · %H:%M:%S %Z")
        }
    )


@hug.page("/")
def bench():
    done = hug.form(finish, button="Record one finished piece")
    return hug.column(
        hug.heading("Workbench"),
        done,
        hug.table(recent, columns=["finished"], page_size=5, refresh_on=done.success),
    )
