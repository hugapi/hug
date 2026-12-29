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
        self.base = hashlib.sha256(snapshot[0]).digest()
        self.revisions = [snapshot[1]]
        self.position = 0
        self.generation = None
        self.warning = ""
        self.local = os.environ.get("HUG_STUDIO_HISTORY") != "off"
        if not self.local:
            self.warning = "Undo and redo last only until you close this editor."
            return
        try:
            home = Path.home()
        except RuntimeError:
            self.unavailable()
            return
        # The device number may change on remount. Do not transfer history
        # to a replacement source at the same path.
        key = hashlib.sha256(os.fsencode(source.resolve()))
        key.update(f":{source.stat().st_ino}".encode())
        self.path = home / ".hug-studio-history" / (key.hexdigest() + ".sqlite")
        try:
            if self.path.exists():
                self.restore(snapshot[1])
        except (OSError, sqlite3.Error, TypeError) as error:
            self.unavailable(error)

    def unavailable(self, error=None):
        if getattr(error, "sqlite_errorcode", 0) & 255 in (
            sqlite3.SQLITE_BUSY,
            sqlite3.SQLITE_LOCKED,
        ):
            raise ValueError(
                "Another Studio save is in progress. Reopen Studio."
            ) from None
        self.local = False
        self.warning = (
            "Local history unavailable. Undo lasts until you close this editor."
        )

    def restore(self, style):
        with self.database(create=False) as db:
            # A refused first save may have rolled back both CREATE statements.
            if not db.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='head'"
            ).fetchone():
                return
            row = self.current(db)
            if row is None:
                return
            self.generation, base, position = row
            revisions = [
                data
                for (data,) in db.execute(
                    "SELECT style FROM revisions ORDER BY id LIMIT ?", (LIMIT + 1,)
                )
            ]
        if (
            base == self.base
            and 0 <= position < len(revisions)
            and revisions[position] == style
        ):
            self.revisions, self.position = revisions, position
        else:
            self.warning = "Files changed outside Studio. Earlier history is detached."

    @contextmanager
    def database(self, *, create=True):
        folder = self.path.parent
        if create:
            folder.mkdir(mode=0o700, exist_ok=True)
        if folder.is_symlink() or self.path.is_symlink():
            raise OSError("Choose private storage for Studio history")
        if os.name == "posix":
            stat = folder.stat()
            if stat.st_uid != os.getuid() or stat.st_mode & 0o077:
                raise OSError("Studio history needs a private directory")
        # Opening existing databases with write permission lets SQLite
        # recover a hot journal. Only an approved save can create a database.
        uri = self.path.as_uri() + ("?mode=rwc" if create else "?mode=rw")
        with closing(sqlite3.connect(uri, uri=True, timeout=2)) as db, db:
            db.execute("PRAGMA trusted_schema=OFF")
            if create:
                db.execute("PRAGMA secure_delete=ON")
                db.execute("BEGIN IMMEDIATE")
                db.execute(
                    "CREATE TABLE IF NOT EXISTS head (generation TEXT, base BLOB, position INTEGER)"
                )
                db.execute(
                    "CREATE TABLE IF NOT EXISTS revisions (id INTEGER PRIMARY KEY, style BLOB)"
                )
            else:
                db.execute("BEGIN")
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
            writing = changed = False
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
                    writing = True
                    write()
                    changed = True
            except (OSError, sqlite3.Error) as error:
                if changed:
                    raise ValueError(
                        "Style saved but history was interrupted. Reopen Studio."
                    ) from None
                if writing:
                    # Never retry a workspace write after an uncertain outcome.
                    raise
                self.unavailable(error)
            else:
                self.generation = generation
                self.warning = ""
        if not self.local:
            write()
        self.revisions, self.position = revisions, position
