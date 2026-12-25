"""Run generated copied groups against a matching installed Hug wheel.

From the checkout with Cargo's default target directory:

    cargo build --locked -p hug-author --example repeated_tables
    export HUG_REPEATED_TABLES_FIXTURE="$PWD/target/debug/examples/repeated_tables"
    python -IB -m unittest discover -s tests -p test_generated_repeated_tables.py -v
"""

import json
import os
import re
import subprocess
import tempfile
import unittest
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from test_generated_actor import AUTH
from test_page_cases import link, section
from test_runtime import request, server

GENERATOR = os.environ.get("HUG_REPEATED_TABLES_FIXTURE")
FIRST = "recent_1"
SECOND = "recent_2"

TASKS = """from pathlib import Path
from typing import Literal

import hug

items = {name: [f"{name} task {i}" for i in range(5)] for name in ("Ada", "Lin")}


def record(event):
    with Path("calls").open("a") as log:
        print(event, file=log)


def save(text: str, *, _actor: str):
    record(f"{_actor} save {text}")
    items[_actor].insert(0, text)


def recent(cursor: str | None = None, limit: int = 1, *, _actor: str, category: Literal["All", "Older"] = "All"):
    start = int(cursor or "0")
    record(f"{_actor} read {start} {limit}")
    rows = items[_actor][2:] if category == "Older" else items[_actor]
    end = start + limit
    return hug.Page(
        [{"text": text, "_owner": "private-marker"} for text in rows[start:end]],
        next_cursor=str(end) if end < len(rows) else None,
    )
"""


@unittest.skipUnless(
    GENERATOR, "Set HUG_REPEATED_TABLES_FIXTURE to the repeated_tables executable"
)
class GeneratedRepeatedTables(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        files = {"auth.py": AUTH, "tasks.py": TASKS}
        result = subprocess.run(
            [Path(GENERATOR).resolve(), "--filtered"],
            cwd=self.root,
            input=json.dumps(files),
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(list(self.root.iterdir()), [])
        proposal = json.loads(result.stdout)
        self.assertEqual(set(proposal), {"app.py"})
        for name, source in (files | proposal).items():
            (self.root / name).write_text(source, encoding="utf-8")
        self.host = self.enterContext(server(self.root, "app.py", dev=True))
        status, cookie, self.page = request(self.host, Authorization="test a")
        self.assertEqual(status, 200, self.page)
        self.headers = {"Authorization": "test a", "Cookie": cookie.split(";")[0]}
        self.assertEqual(self.calls(), ["Ada read 0 1", "Ada read 0 2"])
        self.assertNotIn("private-marker", self.page)
        self.assertNotIn('name="_actor"', self.page)

    def calls(self):
        return (self.root / "calls").read_text().splitlines()

    def test_each_success_refreshes_only_its_own_copy(self):
        events = self.calls()
        for key, table, other, limit in [
            ("first", FIRST, SECOND, 1),
            ("second", SECOND, FIRST, 2),
        ]:
            body = section(self.page, "form", key)
            fields = dict(
                re.findall(r'<input type="hidden" name="([^"]+)" value="([^"]*)"', body)
            )
            self.assertEqual(fields["_hug_form"], key)
            self.assertIn(
                f'data-refresh-on="{key}"', section(self.page, "section", table)
            )
            fields["text"] = f"New {key}"
            headers = self.headers | {"X-Hug-Form": key}
            self.assertEqual(request(self.host, fields, **headers)[0], 303)
            events.append(f"Ada save New {key}")
            self.assertEqual(self.calls(), events)
            status, _, html = request(self.host, **headers)
            self.assertEqual(status, 200)
            self.assertIn("Saved.", section(html, "form", key))
            self.assertIn(f"New {key}", section(html, "section", table))
            self.assertNotIn(f'data-hug-table="{other}"', html)
            events.append(f"Ada read 0 {limit}")
            self.assertEqual(self.calls(), events)
        # Both copies read the same account's records, while each limit is local.
        page = request(self.host, **self.headers)[2]
        self.assertIn("New second", section(page, "section", FIRST))
        self.assertNotIn("New first", section(page, "section", FIRST))
        self.assertIn("New first", section(page, "section", SECOND))

    def test_page_links_change_one_cursor_and_keep_the_other(self):
        first = link(self.page, FIRST, "older")
        status, _, page = request(self.host, path=first, **self.headers)
        self.assertEqual(status, 200)
        self.assertIn("Ada task 1", section(page, "section", FIRST))
        self.assertIn("Ada task 0", section(page, "section", SECOND))
        both = link(page, SECOND, "older")
        self.assertEqual(
            parse_qs(urlsplit(both).query),
            {f"cursor.{FIRST}": ["1"], f"cursor.{SECOND}": ["2"]},
        )
        before = self.calls()
        headers = self.headers | {"X-Hug-Table": SECOND}
        status, _, page = request(self.host, path=both, **headers)
        self.assertEqual(status, 200)
        self.assertNotIn(f'data-hug-table="{FIRST}"', page)
        self.assertIn("Ada task 2", page)
        self.assertIn("Ada task 3", page)
        self.assertNotIn("Ada task 1", page)
        self.assertEqual(link(page, SECOND, "newest"), first)
        self.assertEqual(self.calls(), before + ["Ada read 2 2"])

    def test_each_target_rechecks_identity_without_reusing_another_accounts_data(self):
        for table in (FIRST, SECOND):
            headers = self.headers | {"X-Hug-Table": table, "Authorization": "test b"}
            status, _, body = request(self.host, **headers)
            self.assertEqual(status, 200)
            self.assertIn("Lin task 0", body)
            self.assertNotIn("Ada", body)
            self.assertNotIn("private-marker", body)
        self.assertEqual(self.calls()[-2:], ["Lin read 0 1", "Lin read 0 2"])
        (self.root / "revoked-Lin").touch()
        before = self.calls()
        for table in (FIRST, SECOND):
            headers = self.headers | {"X-Hug-Table": table, "Authorization": "test b"}
            self.assertEqual(request(self.host, **headers)[0], 403)
        self.assertEqual(self.calls(), before)

    def test_generated_filters_scope_choices_and_revoke_access(self):
        for key in (FIRST, SECOND):
            self.assertIn(
                f'name="filter.{key}.category"', section(self.page, "section", key)
            )
        path = f"/?filter.{FIRST}.category=Older&cursor.{FIRST}=1&filter.{SECOND}.category=All"
        status, _, page = request(self.host, path=path, **self.headers)
        self.assertEqual(status, 200)
        self.assertIn("Ada task 3", section(page, "section", FIRST))
        self.assertIn("Ada task 0", section(page, "section", SECOND))
        before = self.calls()
        self.assertEqual(
            request(self.host, path=path.replace("Older", "Hidden"), **self.headers)[0],
            400,
        )
        (self.root / "revoked-Ada").touch()
        self.assertEqual(request(self.host, path=path, **self.headers)[0], 403)
        self.assertEqual(self.calls(), before)
