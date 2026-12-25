"""Offline operations for the trusted local persistent issue example."""

import argparse
import os
import sqlite3
import tempfile
from contextlib import closing
from pathlib import Path

SCHEMA = """
PRAGMA application_id = 0x48554749;
PRAGMA user_version = 1;
CREATE TABLE issues(
    issue_id TEXT PRIMARY KEY NOT NULL,
    owner TEXT NOT NULL CHECK(owner IN ('ada', 'lin')),
    title TEXT NOT NULL
);
CREATE TABLE history(
    issue_id TEXT NOT NULL REFERENCES issues(issue_id),
    revision INTEGER NOT NULL CHECK(typeof(revision) = 'integer' AND revision >= 1),
    status TEXT NOT NULL CHECK(status IN ('open', 'closed')),
    changed_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY(issue_id, revision)
);
CREATE VIEW current_issues AS
    SELECT i.rowid AS created, i.issue_id, i.owner, i.title, h.status, h.revision
    FROM issues i JOIN history h USING(issue_id)
    WHERE h.revision = (SELECT MAX(revision) FROM history WHERE issue_id = i.issue_id);
CREATE TABLE revoked(
    owner TEXT PRIMARY KEY NOT NULL CHECK(owner IN ('ada', 'lin')),
    revoked_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
"""


def verify(db):
    if db.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
        raise ValueError("SQLite integrity check failed")
    schema = "SELECT type, name, tbl_name, sql FROM sqlite_schema ORDER BY type, name"
    with closing(sqlite3.connect(":memory:")) as expected:
        expected.executescript(SCHEMA)
        for query in ("PRAGMA application_id", "PRAGMA user_version", schema):
            if db.execute(query).fetchall() != expected.execute(query).fetchall():
                raise ValueError("unexpected issue schema or version")
    invalid_history = """
        SELECT 1 FROM issues LEFT JOIN history USING(issue_id)
        GROUP BY issue_id
        HAVING COUNT(revision) = 0 OR COUNT(revision) != MAX(revision)
            OR MAX(CASE WHEN revision = 1 THEN status END) != 'open'
    """
    if (
        db.execute("PRAGMA foreign_key_check").fetchone()
        or db.execute(invalid_history).fetchone()
    ):
        raise ValueError("inconsistent issue history")


def offline(path):
    if path.is_symlink() or any(
        os.path.lexists(str(path) + suffix) for suffix in ("-wal", "-shm", "-journal")
    ):
        raise ValueError("refusing link or SQLite sidecar, check the stopped store")


def check_lock(status, remaining, total):
    if status in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED):
        raise ValueError("stop all database users first")


def run(args):
    if args.operation != "init":
        offline(args.source)
        with closing(
            sqlite3.connect(args.source.absolute().as_uri() + "?mode=ro", uri=True)
        ) as source:
            source.execute("PRAGMA trusted_schema = OFF")
            verify(source)
            if args.operation != "check":
                publish(args, source)
    else:
        publish(args, None)


def publish(args, source):
    dest = args.destination
    offline(dest)
    with tempfile.TemporaryDirectory(dir=dest.parent) as directory:
        stage = Path(directory) / "new.sqlite3"
        stage.touch(mode=0o600, exist_ok=False)
        with closing(sqlite3.connect(stage)) as db, db:
            if source is None:
                db.executescript(SCHEMA)
            else:
                source.backup(db, progress=check_lock)
            verify(db)
            if args.operation == "restore":
                # Never resurrect revoked accounts. An older snapshot cannot
                # tell us who lost access since it was taken.
                denied = {"ada", "lin"}.difference(args.allow)
                for owner in sorted(denied):
                    db.execute(
                        "INSERT OR IGNORE INTO revoked(owner) VALUES (?)", (owner,)
                    )
                if not denied.issubset(
                    owner for (owner,) in db.execute("SELECT owner FROM revoked")
                ):
                    raise ValueError("account lock failed")
                verify(db)
        # Install the verified file only if the destination is still absent.
        os.link(stage, dest)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    operations = parser.add_subparsers(dest="operation", required=True)
    for name in ("init", "check", "backup", "restore"):
        command = operations.add_parser(name)
        if name != "init":
            command.add_argument("source", type=Path)
        if name != "check":
            command.add_argument("destination", type=Path)
        if name == "restore":
            command.add_argument(
                "--allow", action="append", choices=("ada", "lin"), default=[]
            )
    args = parser.parse_args()
    try:
        run(args)
    except (ValueError, sqlite3.Error, OSError) as exc:
        parser.error(str(exc))
    print(f"{args.operation} verified")


if __name__ == "__main__":
    main()
