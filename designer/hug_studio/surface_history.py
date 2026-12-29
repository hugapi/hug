"""Local saved style revisions. Never put project source or drafts in history."""

import hashlib
import os
import secrets
import sqlite3
from contextlib import closing, contextmanager
from pathlib import Path

LIMIT = 20


class History:
    def __init__(self, source, snapshot):
        # Do not transfer history to a different project reusing this path.
        info = source.stat()
        key = hashlib.sha256(os.fsencode(source.resolve()))
        key.update(f":{info.st_dev}:{info.st_ino}".encode())
        self.path = Path.home() / ".hug-studio-history" / (key.hexdigest() + ".sqlite")
        self.base = hashlib.sha256(snapshot[0]).digest()
        self.revisions = [snapshot[1]]
        self.position = 0
        self.generation = None
        self.warning = ""
        self.local = os.environ.get("HUG_STUDIO_HISTORY") != "off"
        if not self.local:
            self.warning = (
                "Saved history is available only until you close this editor."
            )
            return
        try:
            if self.path.exists() or self.path.is_symlink():
                with self.database(readonly=True) as db:
                    row = self.current(db)
                    if row is None:
                        return
                    self.generation, base, position = row
                    revisions = [
                        data
                        for (data,) in db.execute(
                            "SELECT style FROM revisions ORDER BY id LIMIT ?",
                            (LIMIT + 1,),
                        )
                    ]
                    if (
                        base == self.base
                        and 0 <= position < len(revisions)
                        and revisions[position] == snapshot[1]
                    ):
                        self.revisions, self.position = revisions, position
                    else:
                        self.warning = (
                            "Files changed outside Studio. Earlier history is detached."
                        )
        except sqlite3.OperationalError as error:
            if getattr(error, "sqlite_errorcode", None) in (
                sqlite3.SQLITE_BUSY,
                sqlite3.SQLITE_LOCKED,
            ):
                raise ValueError(
                    "Another Studio save is in progress. Reopen Studio."
                ) from None
            self.local = False
        except (OSError, sqlite3.Error, TypeError):
            self.local = False
        if not self.local:
            self.warning = (
                "Local history unavailable. Undo lasts until you close this editor."
            )

    @contextmanager
    def database(self, *, readonly=False):
        folder = self.path.parent
        if not readonly:
            folder.mkdir(mode=0o700, exist_ok=True)
        if folder.is_symlink() or self.path.is_symlink():
            raise OSError("Choose private storage for Studio history")
        if os.name == "posix":
            stat = folder.stat()
            if stat.st_uid != os.getuid() or stat.st_mode & 0o077:
                raise OSError("Studio history needs a private directory")
        if readonly:
            with closing(
                sqlite3.connect(self.path.as_uri() + "?mode=ro", uri=True, timeout=2)
            ) as db:
                db.execute("BEGIN")
                yield db
            return
        with closing(sqlite3.connect(self.path, timeout=2)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            db.execute(
                "CREATE TABLE IF NOT EXISTS head (generation TEXT, base BLOB, position INTEGER)"
            )
            db.execute(
                "CREATE TABLE IF NOT EXISTS revisions (id INTEGER PRIMARY KEY, style BLOB)"
            )
            yield db

    @staticmethod
    def current(db):
        return db.execute("SELECT generation, base, position FROM head").fetchone()

    def target(self, step):
        index = self.position + step
        if not 0 <= index < len(self.revisions):
            raise ValueError("Nothing to undo" if step < 0 else "Nothing to redo")
        return self.revisions[index]

    def commit(self, data, step, write):
        if step:
            revisions, position = self.revisions, self.position + step
        else:
            revisions = (self.revisions[: self.position + 1] + [data])[-(LIMIT + 1) :]
            position = len(revisions) - 1
        if self.local:
            generation = secrets.token_hex(16)
            changed = False
            try:
                # Serialize both hosts, including the last snapshot check. A
                # failed write rolls back the cursor. After an interruption,
                # a mismatched head can never override the actual style file.
                with self.database() as db:
                    row = self.current(db)
                    if (row[0] if row else None) != self.generation:
                        raise ValueError("History changed on disk. Reopen Studio.")
                    db.execute("DELETE FROM head")
                    db.execute(
                        "INSERT INTO head VALUES (?, ?, ?)",
                        (generation, self.base, position),
                    )
                    if not step:
                        db.execute("DELETE FROM revisions")
                        db.executemany(
                            "INSERT INTO revisions VALUES (?, ?)", enumerate(revisions)
                        )
                    write()
                    changed = True
            except sqlite3.Error:
                if changed:
                    raise ValueError(
                        "Style saved but history was interrupted. Reopen Studio."
                    ) from None
                raise ValueError(
                    "Cannot update local history. Check storage and reopen Studio."
                ) from None
            self.generation = generation
            self.warning = ""
        else:
            write()
        self.revisions, self.position = revisions, position
