"""Independent HTML checks for the two protected board implementations."""

import re
from datetime import datetime, timedelta
from html import unescape
from html.parser import HTMLParser

_CURSOR = re.compile(r"/\?cursor\.recent_posts=([1-9][0-9]{0,18})")
_VOID = {"input", "meta", "link", "br"}


class _Board(HTMLParser):
    """Parse the benchmark's small, explicitly closed HTML subset, never scripts."""

    def __init__(self):
        super().__init__()
        self.stack = []
        self.roots = []
        self.counts = {}
        self.inputs = {}
        self.labels = set()
        self.hidden = {}
        self.rows = []
        self.links = {}
        self.buffer = []
        self.page_link = None
        self.reader = False
        self.document = False
        self.private_addresses = 0
        self.in_success = False
        self.saved = False
        self.invalid = False

    def count_addresses(self, text):
        if "@" in text:
            self.private_addresses += text.lower().count("@example.invalid")

    def handle_starttag(self, tag, attrs):
        parent = self.stack[-1] if self.stack else None
        if parent in ("td", "th") or self.page_link or self.in_success:
            raise ValueError
        attr = dict(attrs)
        if len(attr) != len(attrs):
            raise ValueError
        for value in attr.values():
            if value:
                self.count_addresses(value)
        if attr.get("aria-invalid") == "true":
            self.invalid = True
        if "data-success" in attr:
            if (
                tag != "div"
                or "form" not in self.stack
                or attr.get("role") != "status"
                or self.saved
            ):
                raise ValueError
            self.in_success = True
            self.buffer.clear()
        if not parent:
            self.roots.append(tag)
        if tag not in _VOID:
            self.stack.append(tag)
        if tag in ("html", "body", "form", "table", "button"):
            self.counts[tag] = self.counts.get(tag, 0) + 1
        if tag in ("html", "body", "head", "style", "script", "title"):
            self.document = True
        if tag == "form":
            if (
                attr.get("data-hug-form") != "create_post"
                or (attr.get("method") or "").lower() != "post"
                or not (
                    attr.get("action") == "/"
                    or _CURSOR.fullmatch(attr.get("action") or "")
                )
            ):
                raise ValueError
        elif tag == "label" and "form" in self.stack:
            self.labels.add(attr.get("for"))
        elif tag == "input":
            name = attr.get("name")
            if "form" not in self.stack or name in self.inputs or "disabled" in attr:
                raise ValueError
            self.inputs[name] = attr
            if attr.get("type") == "hidden":
                self.hidden[name] = attr.get("value") or ""
        elif tag == "button":
            if (
                "form" not in self.stack
                or attr.get("type") != "submit"
                or "disabled" in attr
            ):
                raise ValueError
        elif tag == "section" and "data-hug-table" in attr:
            if self.reader or attr["data-hug-table"] != "recent_posts":
                raise ValueError
            self.reader = True
        elif tag == "table":
            if not self.reader or "section" not in self.stack:
                raise ValueError
        elif tag in ("thead", "tbody"):
            if parent != "table" or (tag == "thead") != (not self.rows):
                raise ValueError
        elif tag == "tr":
            if parent not in ("thead", "tbody") or "table" not in self.stack:
                raise ValueError
            self.rows.append([])
        elif tag in ("th", "td"):
            if parent != "tr" or (tag == "th") != (len(self.rows) == 1):
                raise ValueError
            self.buffer.clear()
        elif tag == "a" and "data-page" in attr:
            key = attr["data-page"]
            if (
                key not in ("older", "newest", "refresh")
                or key in self.links
                or not self.reader
                or "section" not in self.stack
            ):
                raise ValueError
            self.links[key] = attr.get("href") or ""
            self.page_link = key
            self.buffer.clear()

    def handle_data(self, data):
        self.count_addresses(data)
        if (
            self.in_success
            or self.page_link
            or self.stack
            and self.stack[-1] in ("th", "td")
        ):
            self.buffer.append(data)
        elif (not self.stack or "table" in self.stack) and data.strip():
            raise ValueError

    def handle_endtag(self, tag):
        if not self.stack or self.stack.pop() != tag:
            raise ValueError
        if self.in_success:
            self.saved = "".join(self.buffer).strip() == "Saved."
            self.in_success = False
            if not self.saved:
                raise ValueError
        elif tag in ("th", "td"):
            self.rows[-1].append("".join(self.buffer))
        elif tag == "a" and self.page_link:
            if "".join(self.buffer).strip().lower() != self.page_link:
                raise ValueError
            self.page_link = None

    def handle_decl(self, decl):
        if self.stack or decl.lower() != "doctype html":
            raise ValueError
        self.document = True

    def handle_comment(self, data):
        self.count_addresses(unescape(data))
        if "table" in self.stack or self.in_success:
            raise ValueError

    def has_form(self):
        return (
            self.counts.get("form") == self.counts.get("button") == 1
            and set(self.inputs) == {"_hug_form", "_hug_csrf", "email", "text"}
            and self.hidden.get("_hug_form") == "create_post"
            and self.hidden.get("_hug_csrf", "").strip()
            and all(
                self.inputs[name].get("type") == name
                and self.inputs[name].get("id")
                and self.inputs[name]["id"] in self.labels
                for name in ("email", "text")
            )
            and self.inputs["email"]["id"] != self.inputs["text"]["id"]
        )

    def full(self):
        return (
            self.roots == ["html"] and self.counts.get("body") == 1 and self.has_form()
        )

    def public_table(self):
        return (
            self.counts.get("table") == 1
            and self.rows
            and self.rows[0] == ["Created", "Text"]
        )


def _parse(body):
    page = _Board()
    try:
        page.feed(body.decode("utf-8"))
        page.close()
    except (ValueError, AssertionError):
        return None
    return None if page.stack else page


def form_fields(body: bytes) -> dict[str, str]:
    """Return the two hidden inputs of a complete, unambiguous composer."""
    page = _parse(body)
    return page.hidden if page and page.has_form() else {}


def older(body: bytes) -> str | None:
    """Return only an exact local continuation, never a redirect destination."""
    page = _parse(body)
    href = page.links.get("older", "") if page else ""
    return href if _CURSOR.fullmatch(href) else None


def verify(
    status: int,
    mime: str,
    body: bytes,
    expected: dict,
    *,
    fragment: bool = False,
    path: str | None = None,
) -> str:
    """Compare one read against board.pages() without returning response data."""
    if status != 200:
        return f"http_{status}"
    if mime.partition(";")[0].strip().lower() != "text/html":
        return "wrong_content_type"
    page = _parse(body)
    if page is None:
        return "invalid_html"
    if page.private_addresses:
        return "email_exposed"
    if fragment:
        if page.roots != ["section"] or page.document or "form" in page.counts:
            return "wrong_fragment"
    elif not page.full():
        return "wrong_document"
    if not page.public_table():
        return "wrong_columns"
    if len(page.rows) != len(expected["items"]) + 1:
        return "wrong_count"
    for cells, row in zip(page.rows[1:], expected["items"], strict=True):
        if (
            len(cells) != 2
            or cells[1] != row["text"]
            or cells[0] not in (row["created"], row["created"].replace("+00:00", "Z"))
        ):
            return "wrong_row"
    refresh = page.links.get("refresh", "")
    if path is not None and path != refresh:
        return "wrong_cursor"
    if refresh == "/":
        if "newest" in page.links:
            return "wrong_cursor"
    elif not _CURSOR.fullmatch(refresh) or page.links.get("newest") != "/":
        return "wrong_cursor"
    cursor = expected["next_cursor"]
    if page.links.get("older") != (
        f"/?cursor.recent_posts={cursor}" if cursor is not None else None
    ):
        return "wrong_cursor"
    return "ok"


def verify_feedback(
    body: bytes,
    fields: dict[str, str],
    email: str,
    size: int,
    seed: list[dict],
    message: str,
) -> str:
    """Check a writer's confirmation and a complete, concurrently changing first page."""
    page = _parse(body)
    if not page or not page.full() or page.hidden != fields:
        return "wrong_form"
    if page.private_addresses != 1 or page.inputs["email"].get("value") != email:
        return "wrong_writer"
    text = page.inputs["text"]
    if (
        not page.saved
        or page.invalid
        or "autofocus" not in text
        or text.get("value") != ""
    ):
        return "wrong_feedback"
    if not page.public_table():
        return "wrong_columns"
    if len(page.rows) != size + 1:
        return "wrong_count"
    if (
        page.links.get("refresh") != "/"
        or "newest" in page.links
        or not _CURSOR.fullmatch(page.links.get("older", ""))
    ):
        return "wrong_cursor"
    # A redirect follows the commit. IDs descend consecutively from the
    # newest insertion. While a seed row is still visible, the writer's
    # message cannot have been displaced from the first page.
    oldest = int(page.links["older"].rsplit("=", 1)[1])
    seen = set()
    for index, row in enumerate(reversed(page.rows[1:]), start=oldest):
        if len(row) != 2 or not row[1] or row[1] in seen:
            return "wrong_row"
        seen.add(row[1])
        if index <= len(seed):
            expected = seed[index - 1]
            if row[1] != expected["text"] or row[0] not in (
                expected["created"],
                expected["created"].replace("+00:00", "Z"),
            ):
                return "wrong_row"
        elif not re.fullmatch(r"Parcel <[ws][0-9]+> & depot · 📦", row[1]):
            return "wrong_row"
        try:
            if datetime.fromisoformat(row[0]).utcoffset() != timedelta():
                return "wrong_row"
        except ValueError:
            return "wrong_row"
    if oldest <= len(seed) + 1 and message not in seen:
        return "stale_page"
    return "ok"
