"""Private Flutter preview. Run only on trusted local applications using beta Python."""

import argparse
import base64
import hmac
import inspect
import json
import mimetypes
import os
import re
import secrets
import subprocess
import sys
import threading
import time
from collections import deque
from contextlib import ExitStack, suppress
from contextvars import ContextVar
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import get_origin

import hug
from hug import rendering
from hug.rendering import ProjectionError, bindings

COMPONENT_VERSION = 2
ROOT = Path(__file__).resolve().parent
if __name__ == "__main__" and __package__ == "hug":
    import hug_flutter

    ROOT = Path(hug_flutter.__file__).resolve().parent
    COMPONENT_VERSION = getattr(hug_flutter, "COMPONENT_VERSION", None)
LIMIT = 65536
EXAMPLE_AUTHOR_VERSION = 1
_json_fields = ContextVar("json_fields", default=None)
UNKNOWN = "Could not confirm the result. Check the outcome before trying again."


class Unsupported(ValueError):
    """Public guidance chosen by the renderer."""


class ChooseModule(Exception):
    """The project needs explicit selection before any Python import."""


def title(name):
    return name.replace("_", " ").title()


def _unique(pairs):
    values = dict(pairs)
    if len(values) != len(pairs):
        raise ValueError("Duplicate input.")
    return values


def _row_inputs(children, row):
    """Encode only the declared public scalar inputs. Rust binds each row."""
    if type(row) is not dict or not row.keys() <= children.keys():
        raise ValueError
    inputs = {}
    for name, value in row.items():
        if value is None and children[name]["nullable"]:
            inputs["_hug_null." + name] = "true"
        elif type(value) is bool:
            inputs[name] = "true" if value else "false"
        elif type(value) is str:
            inputs[name] = value
        else:
            raise ValueError
    return inputs


def _still_png(data):
    """Accept a bounded single PNG. Leave pixel decoding to Flutter."""
    import zlib

    if not data or len(data) > 1024 * 1024 or not data.startswith(b"\x89PNG\r\n\x1a\n"):
        return None
    offset = 8
    pixels = 0
    content = False
    for _ in range(4096):
        if offset + 12 > len(data):
            return None
        size = int.from_bytes(data[offset : offset + 4], "big")
        tag = data[offset + 4 : offset + 8]
        end = offset + 8 + size
        if end + 4 > len(data) or zlib.crc32(data[offset + 4 : end]) != int.from_bytes(
            data[end : end + 4], "big"
        ):
            return None
        if offset == 8:
            if tag != b"IHDR" or size != 13:
                return None
            width = int.from_bytes(data[16:20], "big")
            height = int.from_bytes(data[20:24], "big")
            pixels = width * height
            if not pixels or pixels > 4194304 or max(width, height) > 8192:
                return None
        elif tag in (b"IHDR", b"acTL", b"fcTL", b"fdAT"):
            return None
        elif tag == b"IDAT":
            content = True
        elif tag == b"IEND":
            return pixels if content and not size and end + 4 == len(data) else None
        offset = end + 4
    return None


class _TableNode(dict):
    """Retain exact column names for local comparison, outside the JSON payload."""

    def __init__(self, columns, data):
        super().__init__(data)
        self.names = list(columns)


class Session:
    """Only selected placements are addressable. Python callables stay in the worker."""

    def __init__(
        self,
        *,
        images=None,
        shared=False,
        preview_images=False,
        preview_tables=False,
        widget_host=None,
    ):
        self.windows = None
        self.widget_host = widget_host
        self.preview_tables = preview_tables
        self.preview_images = preview_images
        self.images = images
        self.shared = shared
        self.channels = {}
        self.changed = {}
        self.image_reads = 0
        self.image_bytes = 0
        self.image_pixels = 0
        self.request_limit = LIMIT
        self.navigation = None
        self.link = None
        self.destinations = ()
        self.appearance = {}
        self.focus = None
        self.protected = None
        self.current_page = None
        self.view = None
        self.links = {}
        self.history = deque(maxlen=100)
        self.reply_pipe = None
        self.account = None
        self.access = None
        self.guard = None
        self.references = {}
        self.forms = {}
        self.record_columns = {}
        self.tables = {}
        self.cursors = {}
        self.lock = threading.Lock()

    def form(
        self, key, plan, settings, clear=(), focus=None, *, selected_text=(), file=None
    ):
        prepared, name, doc, fields = plan
        if text := getattr(fields, "result_help", None):
            settings = {"result_hint": text, **settings}
        controls = self._controls(key, fields, settings, selected_text, file)
        self.forms[key] = (
            prepared,
            {c["name"]: c for c in controls},
            selected_text,
        )
        return {
            "kind": "form",
            "id": key,
            "title": settings.get("title", title(name)),
            **{
                k: settings[k]
                for k in ("result_label", "result_hint", "wrap_result")
                if k in settings
            },
            "description": doc.split("\n\n")[0],
            "fields": controls,
            "button": settings.get("button") or title(name),
            "clear_on_success": clear,
            "focus_on_success": focus,
        }

    def _controls(
        self, key, fields, settings, selected_text=(), file=None, *, row=False
    ):
        controls = []
        references = getattr(fields, "references", {})
        durations = getattr(fields, "durations", {})
        available = getattr(fields, "available", {})
        requirements = getattr(fields, "requirements", {})
        groups = getattr(fields, "groups", {})
        for field, kind, choices, default, _, nullable, required in fields:
            rule_hint = None
            upload = {}
            if kind == "records":
                if row or getattr(choices, "references", {}):
                    raise Unsupported(
                        "Use a flat record of scalar inputs for each row."
                    )
                upload = {
                    "item_fields": self._controls(key, choices, {}, row=True),
                    "max_items": rendering.MAX_ROWS,
                }
                choices = []
            if kind == "file":
                if row:
                    raise Unsupported("Select file inputs outside repeated records.")
                size, mime = choices
                if file != (field, int(size), mime):
                    raise Unsupported("Review the named file input and its size limit.")
                upload = {"max_bytes": int(size), "accept": mime or None}
                choices = []
                # Keep the usual scalar budget plus the bounded base64 payload.
                self.request_limit += 4 * ((int(size) + 2) // 3)
            if kind in ("integers", "floats", "booleans"):
                rule_hint = {
                    "integers": "Enter one integer per item.",
                    "floats": "Enter one number per item.",
                    "booleans": "Enter true or false for each item.",
                }[kind]
                # Use the existing repeated text editor. The original native
                # field plan parses each item before calling the handler.
                kind = "strings"
            if kind in ("range_int", "range_float", "length_str"):
                from hug.rendering import control

                kind, choices, rule_hint = control(kind, choices)
            options = settings.get("fields", {}).get(field, {})
            rows = options.get("rows")
            if rows is not None and (choices or kind not in ("str", "nonempty")):
                raise Unsupported(f"{field}: use rows only with a plain text field.")
            if kind in ("textarea", "nonempty_textarea"):
                rows, choices = int(choices[0]), []
                kind = "str" if kind == "textarea" else "nonempty"
            if kind not in (
                "str",
                "int",
                "float",
                "bool",
                "nonempty",
                "email",
                "date",
                "time",
                "datetime",
                "strings",
                "records",
                "file",
            ):
                raise Unsupported(
                    "Choose a scalar, Literal, repeated scalar or supported dataclass."
                )
            if kind == "bool" and required:
                kind, choices = "str", ["true", "false"]
            hint = options.get("hint", getattr(fields, "descriptions", {}).get(field))
            if rule_hint:
                hint = f"{rule_hint} {hint}" if hint else rule_hint
            if field in selected_text:
                note = "Python type unknown. Passes text exactly as entered."
                hint = f"{note} {hint}" if hint else note
            if field in references:
                reference = references[field]
                if reference.owner is not None and self.guard is None:
                    raise Unsupported(
                        "Use an actor-protected page for owner-scoped records."
                    )
                self.references[key, field] = reference
            controls.append(
                {
                    **upload,
                    **(
                        {"duration_unit": durations[field]}
                        if field in durations
                        else {}
                    ),
                    **(
                        {"available_if": available[field]} if field in available else {}
                    ),
                    **(
                        {"requirement": requirements[field]}
                        if field in requirements
                        else {}
                    ),
                    **({"reference": True} if field in references else {}),
                    "name": field,
                    **({"group": title(groups[field])} if field in groups else {}),
                    "label": options.get(
                        "label", " · ".join(map(title, field.split(".")))
                    ),
                    **({"max_items": rendering.MAX_ITEMS} if kind == "strings" else {}),
                    "hint": hint,
                    "rows": rows,
                    "required": required,
                    "nullable": nullable,
                    "kind": "choice" if choices else kind,
                    "choices": choices,
                    "default": default,
                }
            )
        if "order" in settings:
            controls.sort(key=lambda field: settings["order"].index(field["name"]))
        return controls

    def _image(self, path, alt):
        # Only authored nodes can request bytes. Never send the mount, URL
        # or an open-ended lookup capability to the client.
        item = {"kind": "image", "alt": alt}
        if self.images is None or not path.lower().endswith(".png"):
            raise Unsupported("Use a local .png under a declared hug.assets mount.")
        try:
            self.images.check(path)
        except ValueError:
            raise Unsupported(
                "Use a local .png under a declared hug.assets mount."
            ) from None
        if (
            self.image_reads >= 24
            or self.image_bytes >= 4194304
            or self.image_pixels >= 8388608
        ):
            return item
        self.image_reads += 1
        data = self.images.read(path)
        if data:
            self.image_bytes += len(data)
            if self.image_bytes <= 4194304 and (pixels := _still_png(data)):
                self.image_pixels += pixels
                if self.image_pixels <= 8388608:
                    item["png"] = base64.b64encode(data).decode("ascii")
        return item

    def component(self, node):
        kind = node[0]
        if kind in ("column", "row"):
            return {
                "kind": kind,
                "children": [self.component(child) for child in node[1]],
            }
        if kind == "image":
            return self._image(node[1], node[2])
        if kind == "heading":
            return {"kind": kind, "text": node[1], "level": node[2]}
        if kind == "text":
            return {"kind": kind, "text": node[1]}
        if kind in ("link", "page_link"):
            if self.link is None or (kind == "page_link" and node[4]):
                return {"kind": "link", "text": node[1]}
            return self.link(node[1], node[2])
        if kind == "form":
            _, key, plan, button, clear, focus, _, destructive, _ = node
            form = self.form(key, plan, {"button": button}, clear, focus)
            if destructive:
                form.update(
                    destructive=True,
                    confirmation="This action may permanently remove data. Continue?",
                )
            return form
        if kind == "table":
            (
                _,
                key,
                read,
                columns,
                limit,
                every,
                refresh,
                invalidate,
                filters,
                *edits,
            ) = node
            if columns:
                edit = edits[0] if edits else None
                defaults = {name: default for name, _, default in filters}
                self.tables[key] = read, columns, limit, edit, defaults
                return _TableNode(
                    columns,
                    {
                        "kind": kind,
                        "id": key,
                        "title": title(key),
                        "columns": list(map(title, columns)),
                        "refresh": refresh,
                        **({"invalidate": invalidate} if invalidate else {}),
                        **({"check_changes": True} if key in self.channels else {}),
                        "every": every,
                        "filters": [
                            {
                                "name": name,
                                "label": title(name),
                                "choices": choices,
                                "default": default,
                            }
                            for name, choices, default in filters
                        ],
                        **({"edit": edit} if edit else {}),
                    },
                )
            raise Unsupported(
                "Flutter tables need explicit public columns. "
                "Use hug dev for a semantic HTML page."
            )
        raise Unsupported("Choose a supported hug page component for Flutter.")

    def _authorize(self, message, *, full=False):
        from hug.rendering import PageAccount

        route, binding, aw = self.protected
        if message == {"action": "open"}:
            return {"sign_in": route}
        if (
            set(message) != {"action", "authorization"}
            or message["action"] != "sign_in"
            or self.account is not None
        ):
            return {"denied": True}
        value = message["authorization"]
        if (
            type(value) is not str
            or not (0 < len(value) <= 8192)
            or not value.strip()
            or not value.isascii()
            or not value.isprintable()
        ):
            return {"denied": True}

        if full:
            # Only an identified member may learn that the app has no free
            # places. Do not build a page or displace an existing session.
            from hug.rendering import identify

            try:
                identify(binding.provide["_actor"], value)
            except (PermissionError, RuntimeError):
                return {"denied": True}
            return {"denied": True, "full": True}

        account = PageAccount(binding.provide["_actor"], value, aw)
        try:
            result = self._open_protected(account, binding)
        except Exception:  # noqa: BLE001 - keep provider errors private
            account.close()
            self._clear_protected()
            return {"denied": True}
        self.account = account
        self.access = secrets.token_hex(32)
        return {**result, "access": self.access}

    def _clear_protected(self):
        self.links.clear()
        self.forms.clear()
        self.references.clear()
        self.tables.clear()
        self.cursors.clear()
        self.guard = self.root = None

    def _protected_link(self, text, path):
        item = {"kind": "link", "text": text}
        matches = [
            entry
            for entry in self.destinations
            if entry.kind == "page" and entry.name == path
        ]
        if len(matches) != 1 or "{" in path:
            return item
        target = matches[0]
        if (
            target is self.current_page
            or target.template
            or not self.guard.account.accepts(target)
        ):
            return item
        params = rendering.shape(target.function).parameters
        if set(params) != {"_actor"} or params["_actor"].kind not in (
            inspect.Parameter.KEYWORD_ONLY,
            inspect.Parameter.POSITIONAL_OR_KEYWORD,
        ):
            return item
        try:
            rendering.check_route(path, "page", None)
        except rendering.PlanError:
            return item
        # A destination can impose its own checks in the page factory.
        # Link labels are authored content, but never disclose the route.
        handle = secrets.token_hex(16)
        self.links[handle] = target
        item["path"] = handle
        return item

    def _open_protected(self, account, binding, *, handle=None):
        # The history contains registration pointers only. Never reactivate a
        # previous set of controls, opaque cursors, peer notices or input values.
        initial = self.account is None

        def check_client():
            if self.reply_pipe is not None and self.reply_pipe.poll(0):
                raise PermissionError

        def open_page(*, _actor):
            # A slow provider may finish after the user closed the window.
            check_client()
            return binding.function(_actor=_actor)

        check_client()
        if not account.accepts(binding):
            raise PermissionError
        guard = account.open(open_page, {})
        check_client()
        channels = guard.peer_channels()
        if channels and not initial:
            # Change waits belong to a dedicated web session. Never redirect
            # one to a new audience or silently suppress requested notices.
            guard.check(layout=False)
            return {"error": "Open this page separately with --sign-in."}
        build = rendering.describe(
            binding.function,
            account.await_result,
            rendering.handler,
            desktop=True,
            session=guard,
            widget_host=self.widget_host,
            destinations=self.destinations,
            row_edits=True,
        )
        self._clear_protected()
        if not initial:
            if handle is None:
                self.history.pop()
            else:
                self.history.append(self.current_page)
        self.current_page = binding
        self.guard = guard
        self.channels = channels if self.shared else {}
        self.link = None if channels else self._protected_link
        self.root = self.component(build(_actor=guard.actor))
        _style(self.root, self.appearance, binding.function.__name__)
        if initial:
            _initial(self.root, self.focus)
        guard.check(layout=False)
        check_client()
        result = {"root": self.root}
        if not initial or self.links:
            self.view = secrets.token_hex(16)
            result["navigation"] = {
                "protected": True,
                "route": handle or secrets.token_hex(16),
                "view": self.view,
                "back": bool(self.history),
                "menu": [],
                "theme": {},
            }
        return result

    def _protected_dispatch(self, message):
        if self.view is not None:
            if message.pop("view", None) != self.view:
                return {"error": "The active page changed. Reopen the app."}
            action = message.get("action")
            if action in ("navigate", "back"):
                target = None
                if message == {"action": "back"} and self.history:
                    target = self.history[-1]
                elif action == "navigate" and set(message) == {"action", "path"}:
                    path = message["path"]
                    if type(path) is str:
                        target = self.links.get(path)
                if target is None:
                    return {"error": "Choose an available link on this page."}
                try:
                    self.guard.check()
                    return self._open_protected(
                        self.account, target, handle=message.get("path")
                    )
                except Exception:  # noqa: BLE001 - fail closed and hide page details
                    self.account.close()
                    return {"denied": True}
        if message.get("action") not in ("read", "lookup", "submit"):
            return {"denied": True}
        return self._dispatch(message)

    def respond(self, message):
        if self.windows is not None:
            try:
                return self.windows.respond(message)
            except Exception:  # noqa: BLE001 - application errors stay private
                return {"error": UNKNOWN}
        with self.lock:
            try:
                if self.navigation is not None:
                    return self.navigation.respond(message)
                if self.protected is not None:
                    if self.account is None or "access" not in message:
                        return self._authorize(message)
                    message = dict(message)
                    token = message.pop("access")
                    if (
                        type(token) is not str
                        or not token.isascii()
                        or not hmac.compare_digest(self.access, token)
                    ):
                        return {"denied": True}
                    if self.account.expired_or_closed:
                        return {"denied": True}
                    reply = self._protected_dispatch(message)
                else:
                    reply = self._dispatch(message)
            except Exception as exc:  # noqa: BLE001 - application errors stay private
                # Page readers and reference searches run outside the prepared
                # form adapter. Keep operator guidance out of the reply.
                if type(exc) is ValueError:
                    rendering.report_store_issue(exc)
                reply = {"error": UNKNOWN}
            if self.account is not None and self.account.expired_or_closed:
                self._clear_protected()
                self.history.clear()
                self.current_page = self.view = None
                return {"denied": True, "error": UNKNOWN}
            return reply

    def _dispatch(self, message):
        if message == {"action": "open"}:
            return {"root": self.root}
        key = message["id"]
        if message["action"] == "lookup":
            if message.keys() - {"action", "id", "field", "query", "page"}:
                raise ValueError
            field, query = message["field"], message["query"]
            reference = self.references[key, field]
            scope = ("lookup", key, field, query)
            cursor = self.cursors[scope, message["page"]] if "page" in message else None

            def search():
                return reference.search(
                    query, cursor=cursor, actor=self.guard.actor if self.guard else None
                )

            page = self.guard.read(search) if self.guard else search()
            reply = {"items": page.items}
            if page.next_cursor is not None:
                if len(self.cursors) >= 64:
                    del self.cursors[next(iter(self.cursors))]
                handle = secrets.token_hex(16)
                self.cursors[scope, handle] = page.next_cursor
                reply["next"] = handle
            return reply
        if message["action"] == "read" and message.keys() <= {
            "action",
            "id",
            "page",
            "filters",
        }:
            read, columns, limit, edit, defaults = self.tables[key]
            selected = message.get("filters", {})
            if type(selected) is not dict or not selected.keys() <= defaults.keys():
                raise ValueError
            # Bind paging to the effective choices in declaration order.
            # The prepared reader checks every value before invoking Python.
            selected = defaults | selected
            scope = (key, tuple(selected.values()))
            # Keep application cursors private. A page reference belongs to
            # this placement and session. Unknown or expired pages fail closed.
            cursor = None
            if "page" in message:
                ref = (scope, message["page"])
                cursor = self.cursors.pop(ref)
                self.cursors[ref] = cursor
            try:
                page = read(cursor, limit, selected)
            except PermissionError:
                if key in self.channels:
                    self.account.close()
                raise
            # Selection uses the exact displayed snapshot. Never turn a missing
            # value or a nested structure into an editable string.
            if edit:
                controls = self.forms[edit["id"]][1]
                for name, index in edit["fields"].items():
                    choices = controls[name]["choices"]
                    for row in page["items"]:
                        value = row[columns[index]]
                        if type(value) not in (int, str, float) or (
                            choices and value not in choices
                        ):
                            raise ValueError
            reply = {
                "rows": [
                    [str(row[column]) for column in columns] for row in page["items"]
                ]
            }
            if (following := page.get("next_cursor")) is not None:
                if not isinstance(following, str) or len(following.encode()) > 4096:
                    raise ValueError
                # A paused client can always return to the first page.
                if len(self.cursors) >= 64:
                    del self.cursors[next(iter(self.cursors))]
                handle = secrets.token_hex(16)
                self.cursors[scope, handle] = following
                reply["next"] = handle
            return reply
        if message["action"] != "submit" or set(message) != {"action", "id", "values"}:
            raise ValueError
        prepared, controls, selected_text = self.forms[key]
        values = message["values"]
        if type(values) is not dict or not values.keys() <= controls.keys():
            raise ValueError
        inputs = {}
        for field, value in values.items():
            if field in selected_text and type(value) is not str:
                raise ValueError
            if value is None and controls[field]["nullable"]:
                inputs["_hug_null." + field] = "true"
            elif controls[field]["kind"] == "file":
                limit = controls[field]["max_bytes"]
                try:
                    if type(value) is not dict or set(value) != {"base64"}:
                        raise ValueError
                    encoded = value["base64"]
                    if type(encoded) is not str or len(encoded) > 4 * (
                        (limit + 2) // 3
                    ):
                        raise ValueError
                    contents = base64.b64decode(encoded, validate=True)
                    if len(contents) > limit:
                        raise ValueError
                    inputs[field] = contents
                except ValueError:
                    return {
                        "errors": {field: f"Choose a file of at most {limit} bytes."},
                        "error": "Check your submission.",
                    }
            elif controls[field]["kind"] == "records":
                item = controls[field]
                if type(value) is not list or len(value) > item["max_items"]:
                    raise ValueError
                children = {c["name"]: c for c in item["item_fields"]}
                inputs[field] = [_row_inputs(children, row) for row in value]
            elif controls[field]["kind"] == "strings":
                if type(value) is not list:
                    raise ValueError
                # Rust checks the item count and every element before calling
                # Python. Preserve order, duplicates, newlines and empty items.
                inputs[field] = value
            elif type(value) is bool:
                inputs[field] = "true" if value else "false"
            elif type(value) is str:
                inputs[field] = value
            else:
                raise ValueError
        # No attachments on shared, guarded or statically projected records.
        images, records = [], {}
        with ExitStack() as stack:
            if (
                not self.shared
                and self.protected is None
                and key not in self.record_columns
            ):
                if self.preview_images:
                    from hug.rendering import capture_images

                    images = stack.enter_context(capture_images())
                if self.preview_tables:
                    from hug.rendering import capture_table

                    records = stack.enter_context(capture_table())
            # The native adapter deliberately collapses exceptions to "failed".
            # Keep only a hint for this submission, never the exception or input.
            token = _json_fields.set(())
            try:
                reply = prepared.submit(inputs)
                json_fields = _json_fields.get()
            finally:
                _json_fields.reset(token)
        if reply["status"] == "invalid":
            return {
                "errors": reply.get("errors", {}),
                "error": "Check your submission.",
            }
        if reply["status"] != "ok":
            if reply["status"] == "denied":
                return {
                    "error": "Permission denied. Check earlier operations before trying again."
                }
            if (
                reply["status"] == "failed"
                and any(name in inputs for name in json_fields)
                and not self.shared
                and self.protected is None
            ):
                # Empty strings can share identity, even with unrelated data.
                # Offer a conditional hint only for one unambiguous field.
                if len(json_fields) == 1:
                    field = json_fields[0]
                    control = controls[field]
                    if (
                        inputs[field] == ""
                        and control["kind"] == "str"
                        and control["required"]
                        and not control["nullable"]
                    ):
                        return {
                            "errors": {
                                field: "This field was blank. If it should contain "
                                "JSON, enter a complete value."
                            },
                            "error": UNKNOWN,
                        }
                return {
                    "error": "Check that any JSON you supplied is complete and valid. "
                    + UNKNOWN
                }
            return {"error": UNKNOWN}
        value = reply["value"]
        if key in self.record_columns:
            columns, timestamps = self.record_columns[key]
            return {
                "result": "1 entry" if len(value) == 1 else f"{len(value)} entries",
                "records": {
                    "columns": list(map(title, columns)),
                    "rows": [
                        [_cell(row[c], c in timestamps) for c in columns]
                        for row in value
                    ],
                },
            }
        # Presentation only. The function still returns its full text or data.
        if records and "caption" in records:
            value = records.pop("caption")
        return {
            **({"images": images} if images else {}),
            **({"records": records} if records else {}),
            "result": "Saved."
            if value is None
            else value
            if isinstance(value, str)
            else json.dumps(value, ensure_ascii=False, indent=2),
        }


def select(
    target,
    *,
    reviewed=None,
    surface=None,
    explicit=False,
    page=False,
    project=None,
    script=False,
):
    """Use project discovery before importing even a named function."""
    if (
        target != "."
        and "." in target
        and not target.endswith(".py")
        and ":" not in target
    ):
        raise Unsupported(
            "Review this library with hug design or select a local function as FILE.py:FUNCTION."
        )
    import ast

    from hug.rendering import catalog, hide_default, module_name, verify

    if (
        surface
        and target.endswith(".py")
        and reviewed is None
        and not project
        and not page
        and Path(target).is_file()
    ):
        from hug.rendering import file_plan

        try:
            plan = file_plan(target, surface, explicit, forced=script)
        except SyntaxError as exc:
            raise Unsupported(
                f"Check line {exc.lineno} with hug inspect before opening this file."
            ) from None
        if plan.script:
            return plan.path, [plan.script.name], None, {"surface_plan": plan}
    elif script:
        raise Unsupported(
            "Use --script with a single file and no page or sign-in options."
        )
    if reviewed is not None:
        try:
            module = module_name(target)
        except ValueError:
            raise Unsupported("Choose a reviewed project-relative file.") from None
        if not reviewed or catalog(module).get("module_review") != reviewed:
            raise Unsupported("The selected module changed. Review it again.")
    elif target == ".":
        root = catalog("", picker=True)
        if root.get("picker_required"):
            raise ChooseModule
        modules = root["modules"]
        sources = [item["name"] for item in modules if item["kind"] == "source"]
        if root.get("project_root") == "multiple" and (
            len(modules) > 1 or len(sources) != len(modules)
        ):
            raise ChooseModule
        # A private or ambiguous sibling never authorizes an implicit import.
        if root.get("project_root") != "single" or len(sources) != 1:
            raise Unsupported("Choose a local Python file, for example hug ui file.py.")
        target = sources[0] + ".py"
    if reviewed is None and (target.startswith("-") or Path(target).name != target):
        raise Unsupported("Choose a local function.")

    cli = Path(sys.executable).with_name("hug")
    whole = target.endswith(".py")
    inspect = [cli, "inspect", target, "--json"]
    # A project selection receipt doesn't cover mutable companion files.
    if reviewed is None:
        inspect.append("--form-examples")
    check = subprocess.run(inspect, capture_output=True, check=False)
    if check.returncode:
        if b"Unexpected argument --form-examples" in check.stderr:
            raise Unsupported(
                "Reinstall matching hug and hug-flutter wheels to load examples."
            )
        raise Unsupported("Check this target with hug inspect before opening it.")
    if b"Examples unavailable" in check.stderr or b"Examples exceed" in check.stderr:
        print(
            "Some examples are unavailable. Run hug inspect FUNCTION --examples.",
            file=sys.stderr,
        )
    data = json.loads(check.stdout)
    items = data["functions"] if whole else [data]
    filename = target if whole else data["target"].split(":")[0]
    path = Path(filename)
    plan = None
    if (
        whole
        and surface
        and reviewed is None
        and not page
        and path.is_file()
        and not path.is_symlink()
    ):
        from hug.rendering import scan, select_surface

        try:
            if project:
                source = project.sources[filename]
                plan = project.plans[filename][surface]
            else:
                source = scan(path.resolve())
                plan = select_surface(source, surface, explicit)
        except ValueError as exc:
            raise Unsupported(str(exc)) from None
        if not plan.entries:
            raise Unsupported(
                f"No {surface} entries. Check __all__ or register @hug.{surface}()."
            )
    if (
        (reviewed is None and path.name != filename)
        or (reviewed is not None and path.resolve() != Path.cwd() / path)
        or path.suffix != ".py"
        or not path.stem.isidentifier()
        or path.stem.startswith("_")
        or path.is_symlink()
        or (not items and not plan)
    ):
        raise Unsupported("Use a local Python file containing public functions.")
    path = path.resolve(strict=True)

    # Public function lists omit private registrations and pages excluded
    # from __all__. Only the module review can rule out an authored service.
    review = catalog(module if reviewed is not None else path.stem)
    if reviewed is not None and review.get("module_review") != reviewed:
        raise Unsupported("The selected module changed. Review it again.")

    def refusal(fallback):
        if whole or not data["public"]:
            return Unsupported(fallback)
        name = data["name"]
        origin = f"{path.stem}.{name}"
        warnings = data["warnings"]
        # Match only this function. Catalog warnings can concern unrelated tools.
        if f"{origin} has a different stub signature. Using source only." in review.get(
            "warnings", ()
        ):
            reason = (
                f"The stub signature in {path.stem}.pyi differs from the source. "
                "Match parameter names, kinds and defaults."
            )
        elif (review.get("selected") or {}).get("stub") and any(
            field["control"] is None for field in data["fields"]
        ):
            reason = (
                f"Some inputs have no control. Check {path.stem}.pyi for decorators "
                "and unsupported annotations, or annotate the function directly."
            )
        elif issue := next(
            (w for w in warnings if w.startswith("Example at line ")), None
        ):
            # hug-source emits a line number and a fixed correction, never values.
            reason = issue
        elif "Decorators may change the signature at runtime." in warnings:
            reason = (
                "Decorators may change the signature at runtime. "
                "Expose an undecorated public wrapper with typed inputs."
            )
        else:
            reason = fallback
        return Unsupported(
            f"No interactive form for {name}. {reason} "
            f"Run hug inspect {filename}:{name} --types for details."
        )

    # A named selection can have its own review even when there are no
    # automatic tools. Never promote these names into file or directory mode.
    selected_text = () if whole else tuple(data.get("selected_text", ()))
    selected_file = not whole and data["name"] in review.get(
        "selected_file_functions", ()
    )
    selected_stub = (
        not whole
        and data["name"] in review.get("selected_stub_functions", ())
        and any(f.get("type_source") == "adjacent" for f in data["fields"])
    )
    # Managed functions use the same source/registration reconciliation as
    # explicit tools. Do not confer general wrapper eligibility.
    if surface and reviewed is None and not page and not project:
        from hug.rendering import scan, select_surface

        scanned = scan(path)
        managed = scanned.managed
        if managed and (whole or data["name"] in managed):
            candidate = select_surface(scanned, surface, explicit)
            if not whole:
                candidate = candidate.narrow([data["name"]])
            if candidate.entries and all(
                e.source in managed for e in candidate.entries
            ):
                plan = candidate
                if plan.mode == "inferred" and scanned.entries:
                    raise Unsupported(
                        "Review existing registrations before opening managed forms."
                    )
                if Path("hug.layout.toml").exists():
                    raise Unsupported(
                        "Review the saved layout before opening managed forms."
                    )
                if items and (script := items[0].get("script")):
                    verify(script["requires_python"], script["dependencies"])
                return (
                    path,
                    [e.name for e in plan.entries],
                    None,
                    {"surface_plan": plan},
                )
    if plan and plan.mode == "inferred":
        if any(e.source.startswith("_") for e in source.entries):
            raise Unsupported(
                "Review private registrations before opening this module."
            )
        if not source.entries and review.get("module_capability") != "forms":
            raise refusal("Choose a reviewed form with typed inputs.")
    if plan and not any(e.kind == "page" for e in plan.entries):
        if items and (script := items[0].get("script")):
            verify(script["requires_python"], script["dependencies"])
        if (
            plan.mode == "explicit"
            or not review.get("module_review")
            or review.get("module_capability") != "forms"
        ):
            if Path("hug.layout.toml").exists():
                raise Unsupported(
                    "Review the saved layout before opening registered tools."
                )
            return path, [e.name for e in plan.entries], None, {"surface_plan": plan}
    if selected_file:
        if selected_text or not any(f.get("file") for f in data["fields"]):
            raise Unsupported("Review this file input before opening it.")
    elif selected_text:
        if (
            not review.get("selected_text_review")
            or data["name"] not in review.get("selected_text_functions", ())
            or not hasattr(rendering, "selected_signature")
        ):
            raise refusal("Check the selected function and its visible inputs.")
    elif not selected_stub and not review.get("module_review"):
        raise refusal(
            "Choose ordinary public functions or an explicit root page. Check saved layout settings."
        )
    if items and (script := items[0].get("script")):
        try:
            verify(script["requires_python"], script["dependencies"])
        except ValueError as exc:
            # verify() reports interpreter and dependency metadata only.
            raise Unsupported(f"{filename}:{script['line']} — {exc}") from None
    capability = review.get("module_capability")
    appearance = review.get("appearance", {}) if whole else {}
    if appearance and appearance.get("version") != 1:
        raise Unsupported("Update the paired renderer to open these appearance rules.")
    if whole and capability == "page":
        presentation = {"appearance": appearance}
        if reviewed and review.get("numeric_pages"):
            presentation["numeric_pages"] = review["numeric_pages"]
        return path, None, (), presentation
    named_form = selected_text or selected_file or selected_stub
    if capability != "forms" and not named_form:
        raise refusal(
            "Choose ordinary public functions or a file with an explicit root page."
        )
    layout = Path("hug.layout.toml")
    if whole and layout.exists() and "module_layout" not in review:
        raise Unsupported(
            "This core cannot describe saved layouts. Update the paired runtime."
        )
    presentation = {}
    if whole and "module_layout" in review:
        # Keep membership, visibility, order and grouping in one Rust plan.
        sections = review["module_sections"]
        presentation = {
            "paged_readers": review.get("paged_readers", {}),
            "layout": review["module_layout"],
            "sections": sections,
            "appearance": appearance,
        }
        if (visual := review.get("visual")) is not None:
            if visual.get("version") != 1:
                raise Unsupported("Update hug and hug-flutter to open this design.")
            presentation.update(scope=filename, visual=visual)
            if not sections:
                # An explicit content-only design does not require a Python import.
                return path, [], None, presentation

    # Named text forms and older catalogs lack automatic section membership.
    # Exclude private parameters and computed defaults that public inspect
    # output intentionally omits, in addition to the module review above.
    def eligible(node):
        args = node.args
        params = args.posonlyargs + args.args + args.kwonlyargs
        if (
            args.vararg
            or args.kwarg
            or any(p.arg.startswith("_") or hide_default(p.arg) for p in params)
        ):
            return False
        for default in args.defaults + args.kw_defaults:
            if default is None:
                continue
            if isinstance(default, ast.UnaryOp) and isinstance(
                default.op, (ast.UAdd, ast.USub)
            ):
                default = default.operand
            if not isinstance(default, ast.Constant) or type(default.value) not in (
                str,
                int,
                float,
                bool,
                type(None),
            ):
                return False
        body = node.body[1:] if ast.get_docstring(node) is not None else node.body
        if len(body) == 1 and isinstance(body[0], ast.Raise):
            return ast.unparse(body[0]) not in {
                "raise NotImplementedError",
                "raise NotImplementedError()",
            }
        return True

    if not named_form and "module_sections" in review:
        if not whole and review.get("visual") is not None:
            # The module's curated set does not authorize or revoke a named tool.
            allowed = set(review.get("independent", ()))
        else:
            allowed = {
                name
                for section in review["module_sections"]
                for name in section["names"]
            }
    else:
        if layout.exists():
            import tomllib

            saved = tomllib.loads(layout.read_text(encoding="utf-8"))
            module = saved.get("modules", {}).get(filename, {})
            if data["target"] in module.get("hidden", []):
                raise Unsupported("Choose a visible tool or review hug.layout.toml.")
        allowed = {
            node.name
            for node in ast.parse(path.read_bytes()).body
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
            and eligible(node)
        }
    controls = {
        "text",
        "textarea",
        "email",
        "number",
        "checkbox",
        "select",
        "date",
        "time",
        "datetime-local",
    }
    if selected_file:
        controls.add("file")
    elif not selected_text:
        controls.update(("repeatable_text", "repeatable_record"))
    names = [
        item["name"]
        for item in items
        if item["name"] in allowed
        and item["public"]
        and not item.get("authored_surfaces")
        and not item["warnings"]
        and all(
            (
                (f["control"] or "").removeprefix("nullable_") in controls
                or f["name"] in selected_text
                or (
                    item["name"] in presentation.get("paged_readers", {})
                    and f["name"] in ("cursor", "limit")
                )
            )
            and (not selected_text or "." not in f["name"])
            for f in item["fields"]
        )
    ]
    if not names:
        raise refusal(
            f"{filename} has no eligible form for this selection. Check the public "
            "parameters, local dataclass fields and literal defaults with hug inspect."
        )
    text_review = (
        (data["line"], [f["name"] for f in data["fields"]], selected_text)
        if selected_text
        else None
    )
    if "sections" in presentation:
        available = set(names)
        names = [
            n for s in presentation["sections"] for n in s["names"] if n in available
        ]
        if not names:
            raise Unsupported(
                "No supported visible tools. Review the module in hug studio."
            )
    if whole and reviewed is None and not layout.exists() and len(names) < len(items):
        # Keep working tools available. Avoid reporting private members,
        # curated omissions, or the names of unresolved controls.
        from hug.rendering import record_hint

        visible = set(names)
        if any(
            item["public"]
            and not item.get("authored_surfaces")
            and item["name"] not in visible
            for item in items
        ) and (hint := record_hint(filename)):
            print(
                f"Some forms were skipped. Run hug check --strict {filename}. {hint}",
                file=sys.stderr,
            )
    if selected_file:
        files = [field for field in data["fields"] if field.get("file")]
        if len(files) != 1:
            raise Unsupported("Choose a standalone form with exactly one file input.")
        field = files[0]
        presentation["file"] = (
            field["name"],
            field["file"]["max_bytes"],
            field["file"].get("accept") or "",
        )
    elif reviewed is None:
        # The CLI emits drafts only for eligible controls. A bare name in
        # the binding review may already have a typed adjacent declaration.
        selected = set(names)
        presentation["examples"] = {
            item["name"]: item["form_examples"]
            for item in items
            if item["name"] in selected and item.get("form_examples")
        }
    if plan:
        names = [n for n in names if any(e.name == n for e in plan.entries)]
        if not names:
            raise Unsupported(
                "No eligible local functions. Check hug inspect and __all__."
            )
        presentation["surface_plan"] = plan.narrow(names)
    return path, names, text_review, presentation


def _form_examples(form, cases):
    """Keep public inputs only, and verify that the live controls can load them."""
    fields = {f["name"]: f for f in form["fields"]}
    if not fields:
        return []

    def value(field, v):
        if v is None and field["nullable"]:
            return None
        kind = field["kind"]
        if kind == "choice":
            if type(v) is bool:
                v = str(v).lower()
            if type(v) is str and v in field["choices"]:
                return v
        if kind == "bool" and type(v) is bool:
            return v
        # Use decimal text across Dart and JavaScript, including integers
        # that cannot be represented exactly by a JavaScript number.
        if kind == "int" and type(v) is int:
            return str(v)
        if kind == "float" and (type(v) is float or type(v) is int and float(v) == v):
            return str(v)
        if (
            kind in ("str", "email", "nonempty")
            and type(v) is str
            and (
                v.isprintable()
                or field.get("rows")
                and "\r" not in v
                and "\u2029" not in v
            )
        ):
            return v
        raise ValueError

    drafts = []
    required = {name for name, field in fields.items() if field["required"]}
    for index, case in enumerate(cases, 1):
        inputs = case["inputs"]
        if not required <= inputs.keys() <= fields.keys():
            continue
        try:
            draft = {key: value(fields[key], v) for key, v in inputs.items()}
        except ValueError:
            continue
        drafts.append({"name": case.get("name") or f"Example {index}", "inputs": draft})
    return drafts


def _cell(value, generated_time):
    if value is None:
        return "—"
    if generated_time:
        # The result contract supplies ISO text. Only format generated
        # timestamps for display. Keep the stored precision and UTC offset.
        from datetime import datetime

        instant = datetime.fromisoformat(value)
        # Elapsed clocks compare instants down to the microsecond. Naive
        # wall times remain compact display text and never start a clock.
        return instant.isoformat(
            sep=" ", timespec="auto" if instant.utcoffset() is not None else "seconds"
        )
    if type(value) is bool:
        return "Yes" if value else "No"
    if isinstance(value, (list, dict)):
        return json.dumps(value, ensure_ascii=False)
    return str(value)


def _direct_list(module, fn):
    """Only a direct global list load is passive. Never execute a reader to find out."""
    import dis

    from hug.rendering import guarantees, requirements

    # A snapshot bypasses the invocation pipeline. Custom predicates must
    # neither be bypassed nor run merely because a list was discovered.
    if (
        fn.__globals__ is not vars(module)
        or hasattr(fn, "__wrapped__")
        or guarantees(fn)
        or requirements(fn)
    ):
        return None
    ops = [op for op in dis.get_instructions(fn) if op.opname not in ("RESUME", "NOP")]
    if [op.opname for op in ops] != ["LOAD_GLOBAL", "RETURN_VALUE"]:
        return None
    key = ops[0].argval
    if type(vars(module).get(key)) is not list:
        return None
    return key


def _records(
    session, module, forms, functions, presentation=None, *, await_result=None
):
    """Automatic reads require explicit opt-in or a verified passive list."""
    from dataclasses import fields, is_dataclass
    from datetime import datetime
    from typing import get_args

    from hug.rendering import compile_result, hide_default, public_hints

    def call(function, /, **kwargs):
        value = function(**kwargs)
        return await_result(value) if inspect.isawaitable(value) else value

    readers = {}
    for index, (fn, signature) in enumerate(functions):
        hint = signature.return_annotation
        declared = vars(fn).get("__hug_refresh__")
        filters = ()
        paged = declared is not None and get_origin(hint) is rendering.Page
        page_size = 10
        if paged:
            try:
                names = [
                    n for n in signature.parameters if n not in ("cursor", "limit")
                ]
                page_size = signature.parameters["limit"].default
                if (
                    "cursor" not in signature.parameters
                    or type(page_size) is not int
                    or not 1 <= page_size <= 100
                ):
                    raise ValueError
                read_page, _, actor, filters = rendering.table_reader(
                    fn, signature, names, call, local_datetime=True
                )
                if actor:
                    raise ValueError
            except (KeyError, ValueError, TypeError):
                raise Unsupported(
                    f"{fn.__name__} — use cursor=None, limit=20 and optional keyword-only Literal filters on a hug.Page reader."
                ) from None
        elif declared is not None and signature.parameters:
            try:
                filters = tuple(
                    rendering.table_filters(signature, signature.parameters)
                )
            except ValueError:
                raise Unsupported(
                    f"{fn.__name__} — use only public keyword-only string Literal filters with defaults on a refresh reader."
                ) from None
        if declared is not None and (
            (not paged and get_origin(hint) is not list)
            or len(get_args(hint)) != 1
            or not isinstance(get_args(hint)[0], type)
            or not is_dataclass(get_args(hint)[0])
            or any(hasattr(writer, "__hug_refresh__") for writer in declared)
        ):
            raise Unsupported(
                f"{fn.__name__} — use hug.refresh on a list[Record] or hug.Page[Record] reader with distinct writers."
            )
        if not paged and (get_origin(hint) is not list or len(get_args(hint)) != 1):
            continue
        (record,) = get_args(hint)
        if not isinstance(record, type) or not is_dataclass(record):
            continue
        columns = [f.name for f in fields(record) if not f.name.startswith("_")]
        if not columns:
            if paged:
                raise Unsupported("Declare public record fields for a paged history.")
            continue
        generated = {f.name for f in fields(record) if not f.init}
        timestamps = {
            name
            for name, kind in public_hints(record, "result[]", generated)
            if kind is datetime or kind == (datetime | None)
        }
        form = forms[index]
        key = form["id"]
        writers = [
            forms[i]["id"]
            for i, (_, other) in enumerate(functions)
            if any(p.annotation is record for p in other.parameters.values())
        ]
        if declared:
            writers = [
                forms[i]["id"]
                for i, (writer, _) in enumerate(functions)
                if writer in declared
            ]
        safe = (
            writers
            and (paged or not signature.parameters or filters)
            and not any(map(hide_default, columns))
        )
        if paged:
            if not safe:
                raise Unsupported(
                    f"{fn.__name__} — open the module with a visible writer and public, nonsensitive columns."
                )
            read = _paged_reader(read_page, columns, timestamps)
        elif safe and declared:
            read = _declared_reader(session.forms[key][0], columns, timestamps)
        elif safe and (source := _direct_list(module, fn)) is not None:
            read = _snapshot(
                module,
                source,
                compile_result(hint, local_datetime=True),
                columns,
                timestamps,
            )
        else:
            # No reviewed read edge. Format only an explicit submission.
            session.record_columns[key] = columns, timestamps
            continue
        defaults = {name: default for name, _, default in filters}
        readers[key] = record
        session.tables[key] = read, columns, page_size, None, defaults
        if not paged:
            del session.forms[key]
        forms[index] = {
            "id": key,
            "kind": "table",
            "automatic": True,
            "title": form["title"],
            "description": form["description"],
            "columns": list(map(title, columns)),
            "refresh": " ".join(writers),
            "filters": [
                {
                    "name": name,
                    "label": title(name),
                    "choices": choices,
                    "default": default,
                }
                for name, choices, default in filters
            ],
        }

    if presentation and "visual" in presentation:
        _prefills(forms, readers, presentation)


def _prefills(forms, readers, presentation):
    """Recheck live control types without reading a row or preparing a new action."""
    from dataclasses import fields

    from hug.rendering import public_hints

    design = presentation["visual"]["design"]
    if not design.get("prefills"):
        return
    tools = {f"{presentation['scope']}:{form['id']}": form for form in forms}
    for source, link in design["prefills"].items():
        table = tools.get(source)
        form = tools.get(link["target"])
        if not table or not form:
            raise Unsupported(
                "Restore both tools or disconnect the prefill in hug studio."
            )
        record = readers.get(table["id"])
        mapping = link["fields"]
        # Rust checks the visible projection, selection mode, reserved names
        # and field annotations. A live signature can still differ at import.
        if not record or form["kind"] != "form" or not mapping:
            raise Unsupported(
                f"{source} — prefill needs an automatic reader and a separate form."
            )
        public = {
            f.name for f in fields(record) if f.init and not f.name.startswith("_")
        }
        columns = {
            name
            for name, hint in public_hints(record, "result[]", public)
            if hint is str
        }
        inputs = {
            f["name"]
            for f in form["fields"]
            if f["kind"] == "str" and not f["nullable"] and not f.get("reference")
        }
        if not inputs.issuperset(mapping) or not columns.issuperset(mapping.values()):
            raise Unsupported(
                f"{source} — plain text fields changed. Review the prefill in hug studio."
            )
        table["prefill"] = {"target": form["id"], "fields": mapping}


def _paged_reader(read_page, columns, timestamps):
    def read(cursor, limit, filters):
        page = read_page(cursor, limit, filters)
        page["items"] = [
            {key: _cell(row[key], key in timestamps) for key in columns}
            for row in page["items"]
        ]
        return page

    return read


def _declared_reader(prepared, columns, timestamps):
    """One explicit read through the reviewed handler and public projection."""

    def read(cursor, limit, filters):
        from hug.rendering import reading

        with reading():
            reply = prepared.submit(filters)
        if reply["status"] != "ok" or len(reply["value"]) > 100:
            raise ValueError
        return {
            "items": [
                {key: _cell(row[key], key in timestamps) for key in columns}
                for row in reply["value"]
            ]
        }

    return read


def _snapshot(module, source, project, columns, timestamps):
    def read(cursor, limit, filters):
        items = vars(module).get(source)
        if type(items) is not list:
            raise ValueError
        end = len(items) if cursor is None else int(cursor)
        if end > len(items):
            raise ValueError
        start = max(0, end - limit)
        # Project only this page through the same public contract as a submission.
        rows = project(items[start:end][::-1])
        return {
            "items": [
                {key: _cell(row[key], key in timestamps) for key in columns}
                for row in rows
            ],
            "next_cursor": str(start) if start else None,
        }

    return read


def _startup_hint(exc):
    # Older protocol-compatible builds lack this optional diagnostic.
    hint = getattr(rendering, "startup_hint", None)
    return hint(exc) if hint else None


def _app_line(path, exc):
    line = ""
    frame = exc.__traceback__
    while frame:
        if frame.tb_frame.f_code.co_filename == str(path):
            line = f" at line {frame.tb_lineno}"
        frame = frame.tb_next
    return line


def _local_form(plan):
    handler, name, doc, fields = plan

    def invoke(*args, **kwargs):
        try:
            return handler(*args, **kwargs)
        except json.JSONDecodeError as exc:
            # An application may also decode unrelated data, such as a service
            # response. Only recognize a string passed directly to the decoder.
            if type(exc) is json.JSONDecodeError and _json_fields.get() is not None:
                _json_fields.set(
                    tuple(
                        field
                        for field, value in kwargs.items()
                        if type(value) is str and value is exc.doc
                    )
                )
            raise

    return rendering.desktop_form((invoke, name, doc, fields))


def _local_plan(fn, path, aw, text_review, interface="desktop"):
    location = f"{path.name}:{fn.__name__}"
    try:
        signature = (
            rendering.selected_signature(fn, path, fn.__name__, text_review)
            if text_review
            else rendering.resolved_signature(fn)
        )
        if (
            "__hug_refresh__" in vars(fn)
            and get_origin(signature.return_annotation) is rendering.Page
        ):
            # Only the table transport owns cursor and limit.
            return signature, None
        return signature, rendering.handler(
            fn, signature, "ui", None, aw, local_form=True, interface=interface
        )
    except ProjectionError as exc:
        # Permit only public paths and fixed framework advice.
        reason = str(exc)
        if not re.fullmatch(
            r"result(?:\[\]|\.[a-zA-Z]\w*)*: (?:use a plain dataclass, list, dict or scalar|"
            r"use string Literal choices|cannot resolve annotation|"
            r"annotate with the datetime class and assign the timestamp separately)",
            reason,
        ):
            reason = "Check the return type and its public field annotations."
        raise Unsupported(f"{location} — {reason}") from None
    except (TypeError, ValueError, NameError) as exc:
        advice = (
            _startup_hint(exc)
            or "check the parameter annotations, defaults and validation rules."
        )
        raise Unsupported(f"{location} — {advice}") from None


def _blocks(items):
    for item in items:
        if "id" in item:
            yield item["id"], item
        yield from _blocks(item.get("children", ()))


def _visible_block(presentation, names, location):
    """Rule out stale placements before importing even the selected module."""
    design = presentation.get("visual", {}).get("design", {})
    blocks = dict(_blocks(design.get("blocks", ())))
    identifier, separator, child = location.partition("/")
    block = blocks.get(identifier)
    if not block:
        return False
    if separator:
        # A reused display group gives each of its descendants a scoped ID.
        if block["kind"] != "reuse":
            return False
        group = blocks[block["target"]]
        return child in dict(_blocks(group.get("children", ())))
    if block["kind"] == "tool":
        return any(
            block["target"] == f"{presentation['scope']}:{name}" for name in names
        )
    return True


def _manual_form(session, form, functions, forms):
    """Recheck the live counterpart of a statically independent placement."""
    from dataclasses import is_dataclass

    from hug.rendering import hide_default

    key = form["id"]
    fields = form.get("fields")
    if (
        form["kind"] != "form"
        or not fields
        or key not in session.forms
        or key in session.tables
        or key in session.record_columns
        or key in session.channels
        or any(key in f.get("refresh", "").split() for f in forms)
        or any(f.get("prefill", {}).get("target") == key for f in forms)
    ):
        return False
    for field in fields:
        name = field["name"]
        if (
            "." in name
            or name.startswith("_")
            or hide_default(name)
            or (key, name) in session.references
            or field["kind"]
            not in {
                "str",
                "nonempty",
                "int",
                "float",
                "bool",
                "choice",
                "email",
                "date",
                "time",
                "datetime",
            }
            or any(k in field for k in ("requirement", "available_if", "reference"))
        ):
            return False
    for fn, signature in functions:
        if fn.__name__ == key:
            result = signature.return_annotation
            return (
                not is_dataclass(result)
                and get_origin(result) is not list
                and not hasattr(fn, "__hug_refresh__")
                and not any(
                    fn in vars(other).get("__hug_refresh__", ())
                    for other, _ in functions
                )
                and set(signature.parameters) == {f["name"] for f in fields}
            )
    return False


def _result_views(visual, tools):
    """Reuse only a checked presentation. Keep each reader’s own invocation and data."""
    from copy import deepcopy

    design = visual["design"]
    views = dict(design.get("results", {}))
    sources = design.get("result_sources", {})
    shapes = visual.get("results", {})
    links = design.get("prefills", {})
    prefills = set(links).union(link.get("target") for link in links.values())
    for target, source in sources.items():
        if (
            target not in tools
            or source not in tools
            or source in sources
            or target in views
            or not any(views.get(source, {}).values())
            or target in prefills
            or source in prefills
        ):
            raise Unsupported(
                "Restore both visible readers and one original view or detach the shared view in hug studio."
            )
        original = shapes.get(source, {})
        destination = shapes.get(target, {})
        columns = original.get("columns")
        fields = original.get("fields")
        if (
            not columns
            or not fields
            or columns != destination.get("columns")
            or fields != destination.get("fields")
            or columns != [field.get("name") for field in fields]
            or any(not field.get("kind") for field in fields)
        ):
            raise Unsupported(
                "Shared result fields changed. Review the reader columns and types in hug studio."
            )
        views[target] = deepcopy(views[source])
    return views


def _visual_nodes(session, forms, presentation, functions=()):
    """Place already approved controls. The design must never resolve a callable."""
    visual = presentation["visual"]
    design = visual["design"]
    tools = {f"{presentation['scope']}:{form['id']}": form for form in forms}
    for target, options in design.get("forms", {}).items():
        if target not in tools:
            continue
        tool = tools[target]
        fields = {field["name"] for field in tool.get("fields", [])}
        clear = options.get("clear_on_success", [])
        focus = options.get("focus_on_success")
        if (
            tool["kind"] != "form"
            or not fields.issuperset(clear)
            or (focus and focus not in fields)
        ):
            raise Unsupported(
                f"{target} — inputs changed. Review form options in hug studio."
            )
        tool.update(clear_on_success=clear, focus_on_success=focus)
        if "confirmation" in options:
            tool["confirmation"] = options["confirmation"]
    for target, view in _result_views(visual, tools).items():
        if target not in tools:  # Retain settings for omitted tools only on disk.
            continue
        tool = tools[target]
        key = tool["id"]
        columns = None
        if key in session.record_columns:
            columns = session.record_columns[key][0]
        elif tool.get("automatic"):
            columns = session.tables[key][1]
        if not columns or columns != visual["results"][target]["columns"]:
            raise Unsupported(
                f"{target} — result fields changed. Review the mapping in hug studio."
            )
        tool.update(field_names=columns, presentation=view)

    if not design.get("blocks"):
        return forms

    # The shared planner has checked IDs and expansion budgets. Materialize
    # fresh display nodes without resolving another tool.
    containers = ("row", "column", "stack", "grid", "group", "card", "tabs")
    blocks = dict(_blocks(design["blocks"]))

    # Bind snapshots before placing tools, regardless of their display order.
    # A snapshot has no dispatch ID, reader, event edge or independent cursor.
    snapshots = {}
    sources = design.get("result_sources", {})
    for block in blocks.values():
        if block["kind"] != "snapshot":
            continue
        target = block.get("target")
        table = tools.get(target, {})
        view = table.get("presentation", {})
        variants = [view.get(k, {}) for k in ("shared", "narrow", "wide")]
        variants.extend(view.get("targets", {}).values())
        if (
            block.get("view") not in ("table", "cards", "list", "grid")
            or table.get("kind") != "table"
            or table.get("automatic") is not True
            or not table.get("refresh")
            or table.get("prefill")
            or target in sources
            or target in sources.values()
            or target in design.get("prefills", {})
            or table["id"] not in session.tables
            or session.tables[table["id"]][1]
            != visual.get("results", {}).get(target, {}).get("columns")
            or any(
                v.get("kind", "auto") not in ("auto", "table", "cards", "list", "grid")
                for v in variants
            )
        ):
            raise Unsupported(
                "Restore a visible automatic reader with a compatible view or remove the snapshot."
            )
        snapshots[target] = table
        table["snapshot_source"] = True

    def expand(placement):
        definition = blocks.get(placement["target"])
        if not definition or definition["kind"] not in containers:
            raise Unsupported(
                "Restore the original display group or detach this placement."
            )

        def copy_child(item):
            if item["kind"] in ("tool", "reuse", "snapshot"):
                raise Unsupported("Only share groups containing display content.")
            child = dict(item, id=f"{placement['id']}/{item['id']}")
            if "children" in item:
                child["children"] = [copy_child(c) for c in item["children"]]
            return child

        result = dict(
            definition, children=[copy_child(c) for c in definition.get("children", ())]
        )
        # Override individual properties, keeping selectors for Flutter to resolve.
        if "style" in placement:
            rules = dict(definition.get("style", {}))
            for selector, properties in placement["style"].items():
                rules[selector] = rules.get(selector, {}) | properties
            result["style"] = rules
        for key in (
            "id",
            "label",
            "padding",
            "flex",
            "min_width",
            "max_width",
            "min_height",
            "max_height",
        ):
            if key in placement:
                result[key] = placement[key]
        return result

    def place(block, nested=False, in_tabs=False):
        if block["kind"] == "reuse":
            block = expand(block)
        kind = block["kind"]
        if kind == "snapshot":
            source = snapshots[block["target"]]
            return dict(
                block, visual_block=True, source=source["id"], title=source["title"]
            )
        if kind == "tool":
            control = tools.pop(block["target"], None)
            if control is None:
                return None
            if any("visible" in v for v in block.get("variants", {}).values()):
                target = block["target"]
                if (
                    in_tabs
                    or presentation["layout"] == "sidebar"
                    or target in design.get("forms", {})
                    or target in design.get("results", {})
                    or not _manual_form(session, control, functions, forms)
                ):
                    raise Unsupported(
                        "Reset target visibility in hug studio. Only independent manual forms can be hidden."
                    )
                return dict(
                    block, visual_block=True, control=control, manual_visibility=True
                )
            if (
                not nested
                and block.keys() <= {"id", "kind", "target"}
                and presentation.get("focus_block") != block["id"]
            ):
                return control
            return dict(block, visual_block=True, control=control)
        if kind in containers:
            items = [
                node
                for child in block.get("children", [])
                if (node := place(child, True, in_tabs or kind == "tabs")) is not None
            ]
            return dict(block, visual_block=True, children=items)
        if kind in ("heading", "text", "spacer"):
            if not nested and block.keys() <= {"id", "kind", "text"}:
                return block
        elif kind not in ("label", "help", "divider", "icon"):
            raise Unsupported("Update hug-flutter to render this layout block.")
        return dict(block, visual_block=True)

    children = [
        node for block in design["blocks"] if (node := place(block)) is not None
    ]
    # Unplaced tools keep the inherited order from the reviewed module sections.
    children.extend(tools.values())
    if presentation["layout"] != "sidebar":
        return children

    def controls(node):
        if node["kind"] in ("form", "table"):
            yield node
        elif "control" in node:
            yield node["control"]
        else:
            for child in node.get("children", []):
                yield from controls(child)

    # One sidebar destination per composed group. Never split a container
    # across destinations or duplicate an interactive control.
    pages = []
    pending = []
    for node in children:
        items = list(controls(node))
        if not items:
            pending.append(node)
            continue
        first = items[0]
        page = {
            k: first[k]
            for k in ("id", "title", "description", "group", "columns")
            if k in first
        }
        if "fields" in first:
            page["fields"] = [{"label": field["label"]} for field in first["fields"]]
        if node.get("label") or len(items) > 1:
            titles = [item.get("title", item["id"]) for item in items]
            page["title"] = node.get("label") or " / ".join(titles)
            page["description"] = " ".join(
                value
                for item in items
                for value in (item["id"], item.get("title"), item.get("description"))
                if value
            )
        pages.append({**page, "kind": "column", "children": [*pending, node]})
        pending = []
    if not pages:
        return [{"kind": "column", "children": pending}]
    pages[-1]["children"].extend(pending)
    return pages


def _page_path(root, address):
    path = [root]
    for part in address.split(".")[1:]:
        children = (path[-1] or {}).get("children", ())
        if int(part) >= len(children):
            raise Unsupported("The page location changed. Reopen the page.")
        path.append(children[int(part)])
    return path


def _initial(root, focus):
    """Mark the path to exactly one live placement. Do not visit other pages."""
    if not focus:
        return
    if focus.focus_node is not None:
        path = _page_path(root, focus.focus_node)
    else:

        def find(node):
            if (
                focus.focus_tool
                and node.get("kind") in ("table", "form")
                and node.get("id") == focus.focus_tool
            ):
                return [node]
            if (
                focus.focus_block
                and node.get("id") == focus.focus_block
                and (
                    node.get("visual_block")
                    or node.get("kind") in ("heading", "text", "spacer")
                )
            ):
                return [node]
            children = (
                node.get("children", ())
                if "control" not in node
                else (node["control"],)
            )
            for child in children:
                if found := find(child):
                    return [node, *found]
            return None

        path = find(root)
        if path is None:
            raise Unsupported(
                "Choose a visible tool or block from the reviewed module."
            )
    item = path[-1]
    for parent in path:
        parent["initial_path"] = True
    if focus.focus_field is not None:
        if item.get("kind") != "form" or focus.focus_field not in {
            f["name"] for f in item["fields"]
        }:
            raise Unsupported("Choose a public input from the reviewed form.")
        item["initial_field"] = focus.focus_field
    elif focus.focus_action:
        if item.get("kind") != "form":
            raise Unsupported("Choose a form action to focus.")
        item["initial_action"] = True
    elif focus.focus_result and item.get("kind") == "form":
        item["initial_result"] = True
    elif focus.focus_result and focus.focus_node is not None:
        raise Unsupported("Choose a form on the reviewed page to focus its result.")
    else:
        item["initial_target"] = True


def _style(root, appearance, page=None):
    layers = list(appearance.get("layers", ()))
    if page and (local := appearance.get("pages", {}).get(page)):
        layers.append(local)
    if layers:
        root["appearance"] = layers

    # Authored keys are page-local. Never match positions, suffixes of
    # grouped keys or an adaptive module's generated form IDs.
    if page and (placements := appearance.get("placements", {}).get(page)):
        controls = {}
        pending = [root]
        while pending:
            node = pending.pop()
            if node.get("kind") in ("form", "table"):
                key = node["id"]
                if key in placements:
                    if key in controls:
                        raise Unsupported("Give styled controls distinct page keys.")
                    controls[key] = node
            else:
                pending.extend(node.get("children", ()))
        for key, node in controls.items():
            placement = placements[key]
            if (view := placement.get("result")) is not None:
                if (
                    not isinstance(node, _TableNode)
                    or node.names != placement.get("columns")
                    or node.get("edit") is not None
                ):
                    raise Unsupported(
                        "Review this result view. It needs a read-only table with "
                        "the same public columns in the same order."
                    )
                node.update(field_names=node.names, presentation=view)
            if placement["rules"]:
                node["style"] = placement["rules"]


def _page_argument(presentation, route, raw, focus):
    parameter, _, number = raw.partition("=")
    matches = [
        item
        for item in presentation.get("numeric_pages", ())
        if item["route"] == route and item["parameter"] == parameter
    ]
    if (
        len(matches) != 1
        or not re.fullmatch(r"0|[1-9][0-9]{0,9}", number)
        or int(number) > 2147483647
    ):
        raise Unsupported(
            "Review a public page with one final integer ID from 0 to 2147483647."
        )
    page = matches[0]
    expected = None
    if focus:
        if focus.focus_node is None:
            raise Unsupported("Choose a location on the reviewed numeric page.")
        path = _page_path(page.get("focus"), focus.focus_node)
        node = path[-1]
        if not node:
            raise Unsupported("Choose a statically described location on this page.")
        control = (
            focus.focus_field is not None or focus.focus_action or focus.focus_result
        )
        if control and (
            node["kind"] != "form"
            or (
                focus.focus_field is not None
                and focus.focus_field not in node["fields"]
            )
        ):
            raise Unsupported("Choose a reviewed form or one of its public inputs.")
        expected = (
            focus.focus_node,
            [part["kind"] for part in path],
            ".".join(part["key"] for part in path if part.get("key")),
            node.get("fields"),
        )
    return page["name"], parameter, int(number), expected


def _numeric_root(session, module, binding, argument, entries, aw):
    """Bind one reviewed value to the factory, never to editable form inputs."""
    name, parameter, value, expected = argument
    fn = binding.function
    if (
        binding.provide
        or not inspect.isfunction(fn)
        or inspect.iscoroutinefunction(fn)
        or vars(module).get(name) is not fn
        or fn.__globals__ is not vars(module)
        or fn.__name__ != name
        or fn.__qualname__ != name
        or hasattr(fn, "__signature__")
        or hasattr(fn, "__wrapped__")
    ):
        raise Unsupported(
            "The registered page changed. Review its public definition again."
        )
    params = rendering.shape(fn).parameters
    slot = params.get(parameter)
    if (
        len(params) != 1
        or slot is None
        or slot.kind != inspect.Parameter.POSITIONAL_OR_KEYWORD
        or slot.default is not inspect.Parameter.empty
        or not (
            slot.annotation is int
            or (
                type(slot.annotation) is str
                and slot.annotation == "int"
                and vars(module).get("int", int) is int
            )
        )
    ):
        raise Unsupported("The page ID must be one required public integer.")
    build = rendering.describe(
        fn,
        aw,
        rendering.handler,
        desktop=True,
        destinations=entries,
        row_edits=True,
        widget_host=session.widget_host,
    )
    session.root = session.component(build(**{parameter: value}))
    if expected:
        address, kinds, key, fields = expected
        path = _page_path(session.root, address)
        item = path[-1]
        if [part["kind"] for part in path] != kinds or (
            fields is not None
            and (
                item.get("id") != key
                or [f["name"] for f in item.get("fields", ())] != fields
            )
        ):
            raise Unsupported("The live location changed. Review the page again.")
    _style(session.root, session.appearance, name)


def prepare(session, module, path, names, aw, text_review, presentation=None):
    session.appearance = (presentation or {}).get("appearance", {})
    if names is None:
        route = (presentation or {}).get("page") or "/"
        sign_in = (presentation or {}).get("sign_in", False)
        entries = tuple(bindings(module))
        pages = [b for b in entries if b.kind == "page" and b.name == route]
        argument = (presentation or {}).get("page_argument")
        if (
            len(pages) != 1
            or pages[0].template
            or ("{" in route) != (argument is not None)
        ):
            raise Unsupported("Select an existing fixed component route with --page.")
        rendering.prepare_site(module)
        session.images = rendering.desktop_images(
            vars(module).get("__hug_assets__", []),
            [entry.name for entry in entries if entry.http],
        )
        binding = pages[0]
        if argument is not None:
            return _numeric_root(session, module, binding, argument, entries, aw)
        params = rendering.shape(binding.function).parameters
        if binding.provide or sign_in:
            if (
                not sign_in
                or set(binding.provide) != {"_actor"}
                or set(params) != {"_actor"}
            ):
                raise Unsupported(
                    "Use --sign-in only with a protected page taking _actor."
                )
            session.protected = (route, binding, aw)
            session.destinations = entries
            return
        view = getattr(binding.function, "__hug_view__", None)
        if view is not None and session.widget_host in ("flutter", "tui"):
            if COMPONENT_VERSION != 2 or not hasattr(hug.ui, "windows"):
                raise Unsupported(
                    "Install matching hug[ui] wheels with component version 2."
                )
            session.terminal_options = getattr(view, "__hug_terminal__", None)
            factory = hug.ui.session if session.widget_host == "tui" else hug.ui.windows
            session.windows = factory(view, state=binding.function.__hug_state__)
            return
        if params:
            raise Unsupported(
                "Use a parameterless page or a protected page with --sign-in."
            )
        from hug.rendering import Navigation

        site = vars(module).get("__hug_site__")
        navigation = Navigation(
            lambda images=session.images: Session(
                images=images,
                widget_host=session.widget_host,
                preview_images=session.preview_images,
                preview_tables=session.preview_tables,
            ),
            entries,
            site,
            aw,
            style=lambda root, name: _style(root, session.appearance, name),
        )
        page = navigation.open(route)
        # Keep the existing single-page wire format for simple apps.
        session.navigation = (
            navigation if site or page.links or page.success_paths else page
        )
        return
    forms = []
    functions = []
    with rendering.planning():
        if selection := (presentation or {}).get("surface_plan"):
            from hug.rendering import resolve

            try:
                selected = resolve(module, selection)
            except ValueError as exc:
                raise Unsupported(str(exc)) from None
        else:
            selected = [(fn, None) for fn in rendering.adaptive_select(module, names)]
        for fn, entry in selected:
            signature, plan = _local_plan(
                fn, path, aw, text_review, getattr(session, "interface", "desktop")
            )
            functions.append((fn, signature))
            size = (presentation or {}).get("paged_readers", {}).get(fn.__name__)
            if (plan is None) != (size is not None) or (
                size is not None
                and (
                    "limit" not in signature.parameters
                    or signature.parameters["limit"].default != size
                )
            ):
                raise Unsupported(
                    "The paged reader changed. Review its signature and refresh declaration."
                )
            if plan is None:
                name = fn.__name__
                settings = json.loads(
                    rendering.presentation(
                        path,
                        name,
                        [
                            n
                            for n in signature.parameters
                            if n not in ("cursor", "limit")
                        ],
                    )
                )
                forms.append(
                    {
                        "id": name,
                        "title": settings.get("title", title(name)),
                        "description": (inspect.getdoc(fn) or "").split("\n\n")[0],
                    }
                )
                continue
            _, name, doc, fields = plan
            settings = (
                {"button": "Run"}
                if selection and selection.script
                else json.loads(
                    rendering.presentation(path, name, [f[0] for f in fields])
                )
            )
            if entry:
                name = entry.name
            form = session.form(
                name,
                (_local_form(plan), name, doc, fields),
                settings,
                selected_text=tuple(
                    field
                    for field in text_review[2]
                    if signature.parameters[field].annotation is str
                )
                if text_review
                else (),
                file=(presentation or {}).get("file"),
            )
            cases = (presentation or {}).get("examples", {}).get(name)
            if cases and (drafts := _form_examples(form, cases)):
                form["examples"] = drafts
            forms.append(form)
        _records(session, module, forms, functions, presentation, await_result=aw)
    presentation = presentation or {}
    groups = {
        name: s.get("label")
        for s in presentation.get("sections", ())
        for name in s["names"]
    }
    for form in forms:
        if group := groups.get(form["id"]):
            form["group"] = group
    if "visual" in presentation:
        forms = _visual_nodes(session, forms, presentation, functions)
    if len(forms) == 1:
        session.root = forms[0]
        _style(session.root, session.appearance)
        return
    layout = presentation.get("layout", "grid")
    session.root = {
        "kind": {"stack": "column", "sidebar": "sidebar"}.get(layout, "grid"),
        "children": forms,
    }
    _style(session.root, session.appearance)


def _client_environment():
    # Match hug-launch's desktop session boundary. The Python worker keeps
    # its configuration. Neither client needs application credentials,
    # language/plugin paths or custom browser commands.
    env = {"PATH": "/usr/bin:/bin:/run/current-system/sw/bin"}
    for name in (
        "HOME",
        "USER",
        "LANG",
        "LANGUAGE",
        "LC_ALL",
        "LC_CTYPE",
        "LC_MESSAGES",
        "LC_MONETARY",
        "LC_NUMERIC",
        "LC_TIME",
        "TZ",
        "DISPLAY",
        "WAYLAND_DISPLAY",
        "XAUTHORITY",
        "XDG_RUNTIME_DIR",
        "XDG_CURRENT_DESKTOP",
        "XDG_SESSION_TYPE",
        "DBUS_SESSION_BUS_ADDRESS",
        "AT_SPI_BUS_ADDRESS",
        "GDK_SCALE",
        "GDK_DPI_SCALE",
    ):
        if name in os.environ:
            env[name] = os.environ[name]
    for name, choices in (
        ("GDK_BACKEND", {"wayland", "x11"}),
        ("GSETTINGS_BACKEND", {"memory"}),
        ("LIBGL_ALWAYS_SOFTWARE", {"1"}),
    ):
        if os.environ.get(name) in choices:
            env[name] = os.environ[name]
    return env


def _explorer_pipe(session, child, limit):
    """Let Stop bypass a pending workspace call while keeping replies in order."""
    from concurrent.futures import ThreadPoolExecutor

    def send(reply):
        child.stdin.write(json.dumps(reply).encode() + b"\n")
        child.stdin.flush()

    def respond(message):
        send(session.respond(message))

    connected = False
    pending = None
    stop = {"action": "workspace", "request": {"op": "stop"}}
    with ThreadPoolExecutor(max_workers=1) as worker:
        try:
            while line := child.stdout.readline(limit + 1):
                if len(line) > limit:
                    raise Unsupported("Request too large.")
                if not line.startswith(b"hug:1 "):
                    continue
                connected = True
                message = json.loads(line[6:], object_pairs_hook=_unique)
                if message == stop:
                    reply = session.respond(stop)
                    if pending:
                        pending.result()
                        pending = None
                    send(reply)
                else:
                    if pending:
                        pending.result()
                    pending = worker.submit(respond, message)
        except BrokenPipeError:
            with suppress(BrokenPipeError):
                child.stdin.close()
        finally:
            if pending and not pending.done():
                session.respond(stop)
    return connected


def desktop(session):
    environment = _client_environment()
    if getattr(session, "stdlib_explorer", False) is True:
        environment["HUG_STDLIB_EXPLORER"] = "1"
    if getattr(session, "example_author", False) is True:
        environment["HUG_EXAMPLE_AUTHOR"] = "1"
    bundle = ROOT / "build/linux/x64/release/bundle"
    try:
        process = subprocess.Popen(
            [bundle / "hug_flutter"],
            cwd=bundle,
            env=environment,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
        )
    except OSError:
        raise Unsupported(
            "Cannot launch the desktop client. Check executable permissions and "
            "the matching hug-flutter installation."
        ) from None
    with process as child:
        connected = False
        try:
            if isinstance(session, Session) and session.protected is not None:
                # Linux reports hangup/error even with no requested events.
                # Observe a closed reader without writing credentials or
                # consuming another message from the request stream.
                from select import poll

                session.reply_pipe = poll()
                session.reply_pipe.register(child.stdin, 0)
            limit = getattr(session, "request_limit", LIMIT)
            explorer = getattr(session, "stdlib_explorer", False) is True
            if explorer:
                connected = _explorer_pipe(session, child, limit)
            while not explorer and (line := child.stdout.readline(limit + 1)):
                if len(line) > limit:
                    raise Unsupported("Request too large.")
                if line.startswith(b"hug:1 "):
                    connected = True
                    reply = session.respond(
                        json.loads(line[6:], object_pairs_hook=_unique)
                    )
                    try:
                        child.stdin.write(json.dumps(reply).encode() + b"\n")
                        child.stdin.flush()
                    except BrokenPipeError:
                        # Closing the window can race an already-dispatched call.
                        # Never repeat it or report a startup failure.
                        with suppress(BrokenPipeError):
                            child.stdin.close()
                        return child.wait()
            status = child.wait()
            if status and not connected:
                raise Unsupported(
                    "The desktop client closed before connecting. Check access to "
                    "your graphical session and the installed Flutter desktop libraries."
                )
            return status
        finally:
            if child.poll() is None:
                child.terminate()


class _WebAccounts:
    """A launch link opens the prompt. Each successful sign-in owns one page."""

    MAX_CLIENTS = 8
    WAIT_SECONDS = 20
    IDLE_SECONDS = 30 * 60
    MAX_SECONDS = 8 * 60 * 60  # Polling is activity, never a permanent lease.

    def __init__(self, template):
        self.template = template
        self.clients = {}
        self.closed = False
        # Preserve the launcher's serialized access to application resources.
        self.lock = threading.Lock()
        self.waiters = {}

    def _drop(self, key):
        session, _, _ = self.clients.pop(key)
        if pending := self.waiters.get(key):
            pending[1].notify()
        session.account.close()

    def _expire(self):
        now = time.monotonic()
        for key, (_, joined, last) in list(self.clients.items()):
            if now - last >= self.IDLE_SECONDS or now - joined >= self.MAX_SECONDS:
                self._drop(key)

    def expire(self):
        # Do not block accept while a slow action is in progress.
        if self.lock.acquire(blocking=False):
            try:
                self._expire()
            finally:
                self.lock.release()

    def close(self):
        with self.lock:
            self.closed = True
            for key in list(self.clients):
                self._drop(key)

    def _can_observe(self, key):
        # Check both identity and page audience without reading the table.
        self._expire()
        if key not in self.clients:
            return False
        try:
            self.clients[key][0].guard.check()
        except PermissionError:
            self._drop(key)
            return False
        # A slow authority check may cross an expiry boundary.
        self._expire()
        return key in self.clients

    def _wait_changes(self, key, message):
        session, joined, last = self.clients[key]
        ids = message.get("ids")
        if (
            set(message) != {"action", "access", "ids"}
            or type(ids) is not list
            or not 0 < len(ids) <= len(session.changed)
            or any(type(i) is not str or i not in session.changed for i in ids)
            or len(set(ids)) != len(ids)
        ):
            return {"denied": True}
        # Only a successful authorized read creates a changed bit. No wait
        # consumes it, advances last activity or reserves a second thread.
        if key in self.waiters or len(self.waiters) >= self.MAX_CLIENTS:
            return {"busy": True}
        deadline = min(
            time.monotonic() + self.WAIT_SECONDS,
            joined + self.MAX_SECONDS,
            last + self.IDLE_SECONDS,
        )
        if not self._can_observe(key):
            return {"denied": True}
        if not any(session.changed[i] for i in ids):
            signal = threading.Condition(self.lock)
            self.waiters[key] = (set(ids), signal)
            try:
                # Release the shared lock while asleep, including during
                # sign-out and shutdown. Only relevant writes signal us.
                signal.wait(max(0, deadline - time.monotonic()))
            finally:
                del self.waiters[key]
            if not self._can_observe(key):
                return {"denied": True}
        return {"changed": [i for i in ids if session.changed[i]]}

    def respond(self, message):
        with self.lock:
            if self.closed:
                return {"denied": True}
            self._expire()
            if message == {"action": "open"}:
                return self.template.respond(message)
            if not isinstance(message, dict):
                return {"denied": True}
            if message.get("action") == "sign_in":
                if len(self.clients) >= self.MAX_CLIENTS:
                    return self.template._authorize(message, full=True)
                session = Session(
                    images=self.template.images,
                    shared=True,
                    widget_host=self.template.widget_host,
                )
                session.protected = self.template.protected
                session.destinations = self.template.destinations
                session.appearance = self.template.appearance
                session.focus = self.template.focus
                result = session.respond(message)
                if session.access is not None:
                    now = time.monotonic()
                    self.clients[session.access] = session, now, now
                    result["can_sign_out"] = True
                    if session.channels:
                        result["wait_changes"] = True
                return result

            key = message.get("access")
            if not isinstance(key, str) or key not in self.clients:
                return {"denied": True}
            if message == {"action": "sign_out", "access": key}:
                self._drop(key)
                return {"signed_out": True}
            session, joined, _ = self.clients[key]
            if message.get("action") == "wait_changes":
                return self._wait_changes(key, message)
            if message.get("action") == "check_changes":
                table = message.get("id")
                if (
                    set(message) != {"action", "access", "id"}
                    or type(table) is not str
                    or table not in session.channels
                ):
                    return {"denied": True}
                if not self._can_observe(key):
                    return {"denied": True}
                return {"stale": session.changed.get(table, False)}
            if message == {"action": "check_session", "access": key}:
                # Recheck the original identity only. Do not rebuild the page,
                # refresh data, extend idle expiry or replay a pending write.
                try:
                    with session.account.authorized():
                        return {"connected": True}
                except PermissionError:
                    self._drop(key)
                    return {"denied": True}
            result = session.respond(message)
            if session.account.expired_or_closed:
                self._drop(key)
            elif result.keys() & {"rows", "items", "result", "errors"}:
                self.clients[key] = session, joined, time.monotonic()
                if "rows" in result and message["id"] in session.channels:
                    # Subscribe only after an authorized, successful read.
                    session.changed[message["id"]] = False
                if "result" in result:
                    # Success on this exact form placement is the only source.
                    # Keep at most one bit per opted-in table per live session.
                    writer = message["id"]
                    for table, links in session.channels.items():
                        if writer not in links:
                            continue
                        for peer_key, (peer, _, _) in self.clients.items():
                            if peer is session or table not in peer.changed:
                                continue
                            if (
                                peer.channels.get(table, {}).get(writer)
                                == links[writer]
                            ):
                                peer.changed[table] = True
                                pending = self.waiters.get(peer_key)
                                if pending and table in pending[0]:
                                    pending[1].notify()
            return result


def web(session, no_open):
    token = secrets.token_hex(32)
    root = ROOT / "build/web"
    assets = {
        "/" + path.relative_to(root).as_posix(): path
        for path in root.rglob("*")
        if path.is_file() and not path.is_symlink()
    }
    assets["/"] = assets["/index.html"]

    class Handler(BaseHTTPRequestHandler):
        def setup(self):
            super().setup()
            self.connection.settimeout(10)

        def log_message(self, *args):
            pass

        def send(self, data, content_type, status=200):
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("Referrer-Policy", "same-origin")
            self.send_header(
                "Content-Security-Policy",
                "default-src 'self'; script-src 'self' 'wasm-unsafe-eval' blob:; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; worker-src 'self' blob:; frame-ancestors 'none'; base-uri 'self'",
            )
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            path = self.path.partition("?")[0]
            if path.startswith("/install/"):
                # Only a signed-in app offers the private shell. This static
                # entry grants no authority, even behind an HTTPS proxy.
                if accounts is None or path == "/install/index.html":
                    return self.send(b"", "text/plain", 404)
                if path == "/install/":
                    path += "index.html"
            asset = assets.get(path)
            if self.headers.get_all("Host") != [host] or not asset:
                return self.send(b"", "text/plain", 404)
            self.send(
                asset.read_bytes(),
                "application/manifest+json"
                if path.endswith(".webmanifest")
                else mimetypes.guess_type(asset)[0] or "application/octet-stream",
            )

        def do_POST(self):
            if (
                self.headers.get_all("Host") != [host]
                or self.path != "/session"
                or self.headers.get_all("Origin") != [origin]
                or self.headers.get_content_type() != "application/json"
                or self.headers.get("Transfer-Encoding") is not None
                or len(self.headers.get_all("X-Hug-Session", [])) != 1
                or not hmac.compare_digest(
                    self.headers.get("X-Hug-Session", "").encode(), token.encode()
                )
            ):
                return self.send(b"", "text/plain", 403)
            try:
                size = int(self.headers["Content-Length"])
                if (
                    not 0 < size <= getattr(session, "request_limit", LIMIT)
                    or len(self.headers.get_all("Content-Length")) != 1
                ):
                    raise ValueError
                data = self.rfile.read(size)
                if len(data) != size:
                    raise ValueError
                message = json.loads(data, object_pairs_hook=_unique)
            except (ValueError, TypeError, RecursionError):
                return self.send(b"", "text/plain", 400)
            reply = json.dumps(session.respond(message)).encode()
            # A tab may leave during a wait. A disconnected response socket
            # cannot receive an error and must never trigger another dispatch.
            with suppress(ConnectionError):
                self.send(reply, "application/json")

    accounts = None
    if isinstance(session, Session) and session.protected is not None:
        from hug.rendering import PageSession

        if not hasattr(PageSession, "peer_channels"):
            raise Unsupported(
                "For shared sign-in, install matching hug and hug-flutter wheels together."
            )
        accounts = _WebAccounts(session)
        session = accounts

    def open_warning():
        print(
            "Could not open the browser. The local app is still running. "
            "Open the printed private link in a browser on this computer.",
            file=sys.stderr,
        )

    class Server(ThreadingHTTPServer):
        opener = None
        # A paused local tab or stalled handler must not build an unbounded
        # queue of credentials and pending actions. Never replay a rejected POST.
        slots = threading.BoundedSemaphore(32)

        def process_request(self, request, client_address):
            if not self.slots.acquire(blocking=False):
                self.shutdown_request(request)
                return
            try:
                super().process_request(request, client_address)
            except (OSError, RuntimeError):
                self.slots.release()
                raise

        def process_request_thread(self, request, client_address):
            try:
                super().process_request_thread(request, client_address)
            finally:
                self.slots.release()

        def service_actions(self):
            # Never wait for a browser to close before serving its first request.
            if self.opener is not None and (status := self.opener.poll()) is not None:
                self.opener = None
                if status:
                    open_warning()
            if accounts is not None:
                accounts.expire()
            if isinstance(session, Session) and session.windows is not None:
                session.windows.expire()

    with ExitStack() as cleanup:
        try:
            server = cleanup.enter_context(Server(("127.0.0.1", 0), Handler))
        except OSError:
            raise Unsupported(
                "Cannot listen on a local browser port. Check loopback socket "
                "permissions for 127.0.0.1 in this environment."
            ) from None
        if accounts is not None:
            # Wake parked requests before server_close joins their threads.
            cleanup.callback(accounts.close)
        server.daemon_threads = False
        host = f"127.0.0.1:{server.server_port}"
        origin = "http://" + host
        url = origin + "/#" + token
        print(url, flush=True)
        if not no_open:
            try:
                server.opener = subprocess.Popen(
                    ["/usr/bin/xdg-open", url],
                    cwd=ROOT,
                    env=_client_environment(),
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
            except OSError:
                open_warning()
        server.serve_forever()
    return 0


def _library_session(args, aw):
    from hug.rendering import reviewed_library

    types = {}
    for pair in args.types:
        name, _, kind = pair.partition("=")
        if name in types or kind not in ("str", "int", "bool", "float"):
            raise Unsupported("Use one --type NAME=str|int|bool|float per input.")
        types[name] = kind
    try:
        function = reviewed_library(
            args.library_root[0], args.target, args.library_review[0], types
        )
    except PermissionError:
        raise Unsupported("Use the application's own registered interfaces.") from None
    except (OSError, ValueError, subprocess.SubprocessError):
        raise Unsupported(
            "The library changed or the input types do not match. Review the selected function and --type choices again."
        ) from None
    return _library_form(function, aw)


def _library_form(function, aw):
    with rendering.planning():
        plan = rendering.handler(
            function, rendering.resolved_signature(function), "ui", None, aw
        )
        _, name, doc, fields = plan
        session = Session()
        session.root = session.form(
            name, (rendering.desktop_form(plan), name, doc, fields), {}
        )
    return session


def main(*, terminal=None, project=None):
    browser = "--web" in sys.argv[1:]
    parser = argparse.ArgumentParser(
        prog="hug web --flutter" if browser else "hug ui --flutter",
        description="Open a trusted local Python tool in Flutter. Use a public root page or simple scalar inputs.",
        allow_abbrev=False,
    )
    parser.add_argument("--web", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--script", action="store_true")
    parser.add_argument(
        "--explicit", action="store_true", help="require registered tools"
    )
    parser.add_argument(
        "--no-open",
        action="store_true",
        help="Print the local session URL" if browser else argparse.SUPPRESS,
    )
    parser.add_argument(
        "target",
        nargs="?",
        default=".",
        help="Function name, file.py, file.py:function or current project (.)",
    )
    remote = any(
        word in ("--on", "--aws", "--remote-only") or word.startswith("--on=")
        for word in sys.argv[1:]
    )
    if remote:
        parser.allow_abbrev = False
        rendering.destination_options(parser)
    parser.add_argument(
        "--sign-in",
        action="store_true",
        help="Prompt inside the client for one protected page.",
    )
    parser.add_argument("--page", help="Select a fixed local page route.")
    parser.add_argument(
        "--page-param", action="append", default=[], help=argparse.SUPPRESS
    )
    parser.add_argument("--project-browser", action="store_true")
    parser.add_argument("--package", help="Start in a public project package.")
    parser.add_argument("--project-review", help=argparse.SUPPRESS)
    locations = parser.add_mutually_exclusive_group()
    locations.add_argument("--focus-tool", help=argparse.SUPPRESS)
    locations.add_argument("--focus-node", help=argparse.SUPPRESS)
    locations.add_argument("--focus-block", help=argparse.SUPPRESS)
    inside = parser.add_mutually_exclusive_group()
    inside.add_argument("--focus-field", help=argparse.SUPPRESS)
    inside.add_argument("--focus-action", action="store_true", help=argparse.SUPPRESS)
    inside.add_argument("--focus-result", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--browse-library", type=Path, help=argparse.SUPPRESS)
    parser.add_argument(
        "--trust-library",
        action="store_true",
        help="Import one trusted function with --library-root and --library-review.",
    )
    parser.add_argument(
        "--library-root", action="append", default=[], metavar="DIRECTORY"
    )
    parser.add_argument("--library-review", action="append", default=[], metavar="ID")
    parser.add_argument(
        "--type", action="append", dest="types", default=[], metavar="NAME=int"
    )
    args = parser.parse_args()
    if args.explicit and not args.target.endswith(".py"):
        parser.error("Use --explicit with FILE.py.")
    if args.page_param and (
        len(args.page_param) != 1
        or not args.project_review
        or not args.page
        or args.sign_in
    ):
        parser.error("Review one public page before supplying its ID.")
    if args.page and "{" in args.page and not args.page_param:
        parser.error("Supply --page-param for a reviewed numeric page.")
    focus = None
    if args.focus_field is not None or args.focus_action or args.focus_result:
        if args.focus_node is not None:
            if not args.project_review:
                parser.error(
                    "Review the page with --project-review before focusing a form control."
                )
        elif not args.focus_tool:
            parser.error(
                "Choose --focus-tool or a reviewed --focus-node with a field, action or result."
            )
    if args.focus_tool is not None or args.focus_block is not None:
        if not args.project_review or not (args.focus_tool or args.focus_block):
            parser.error("Choose a reviewed module for this launch location.")
        focus = args
    if args.focus_node is not None:
        if not args.page or not re.fullmatch(
            r"0(?:\.(?:0|[1-9][0-9]{0,5})){0,64}", args.focus_node
        ):
            parser.error("Choose --page with a location such as 0.1.")
        focus = args
    library = (
        args.trust_library or args.library_root or args.library_review or args.types
    )
    if args.browse_library is not None and (
        not args.browse_library.is_absolute()
        or remote
        or args.sign_in
        or args.page is not None
        or args.project_review is not None
        or library
    ):
        parser.error("Choose a single library to browse without launch options.")
    if library and (
        not args.trust_library
        or len(args.library_root) != 1
        or not args.library_root[0]
        or len(args.library_review) != 1
        or not args.library_review[0]
        or args.project_review is not None
        or remote
        or args.sign_in
        or args.page is not None
    ):
        parser.error(
            "Use --trust-library, --library-root and --library-review together with one qualified local function."
        )
    if args.package is not None and (not args.project_browser or not args.package):
        parser.error("Choose a package with --project-browser .")
    if args.project_browser and (
        args.target != "."
        or args.project_review is not None
        or remote
        or args.sign_in
        or args.page is not None
        or library
        or args.browse_library is not None
    ):
        parser.error("Browse a local project without execution options.")
    if args.project_review is not None and (
        remote or (args.sign_in and args.page is None)
    ):
        parser.error(
            "Use --project-review with a local file and choose --page for sign-in."
        )
    if remote and (args.sign_in or args.page is not None):
        parser.error("Page selection and sign-in need a local application.")
    if args.no_open and not args.web:
        parser.error("Use hug web --flutter --no-open.")
    rendering.handshake("3.0.0-alpha.3+protocol.28")
    if terminal is not None:
        if remote or library or args.web or args.browse_library is not None:
            raise Unsupported("Choose a local Python function or page.")
    elif not args.web:
        if not (os.getenv("WAYLAND_DISPLAY") or os.getenv("DISPLAY")):
            flags = (" --page /PATH" if args.page else "") + (
                " --sign-in" if args.sign_in else ""
            )
            target = "FILE.py" if flags else "TARGET"
            if (
                sys.argv[1:] == [args.target]
                and args.target.isascii()
                and args.target.isidentifier()
            ):
                target = args.target
            raise Unsupported(
                f"No desktop display. Use hug web --no-open{flags} {target}."
            )
        if not os.access(ROOT / "build/linux/x64/release/bundle/hug_flutter", os.X_OK):
            raise Unsupported(
                "Missing native client. Check the paired preview installation."
            )
    elif not (ROOT / "build/web/index.html").is_file():
        raise Unsupported(
            "Missing browser client. Check the paired preview installation."
        )
    if remote:
        try:
            plan, settings, reply = rendering.destination_connect(args, args.target)
        except (OSError, ValueError) as exc:
            raise Unsupported(str(exc)) from None
        _, name, doc, fields = plan
        session = Session()
        session.root = session.form(
            name,
            (rendering.desktop_form(plan), name, doc, fields),
            json.loads(settings),
            selected_text=reply["contract"]["text"],
        )
        return web(session, args.no_open) if args.web else desktop(session)
    if library or args.browse_library is not None:

        def launch_library(aw):
            if library:
                session = _library_session(args, aw)
            else:
                from hug.rendering import Library

                session = Library(
                    args.browse_library,
                    args.target,
                    lambda function: _library_form(function, aw),
                )
            return web(session, args.no_open) if args.web else desktop(session)

        return rendering.async_worker(launch_library)
    from hug.rendering import record_hint

    try:
        selection = (
            None
            if args.project_browser
            else select(
                args.target,
                reviewed=args.project_review,
                project=project,
                surface="tui" if terminal else "web" if args.web else "ui",
                explicit=args.explicit,
                script=args.script,
                page=args.page is not None or args.sign_in,
            )
        )
    except ChooseModule:
        if args.sign_in or args.page is not None:
            raise Unsupported("Choose one file for a fixed page or sign-in.") from None
        selection = None
    except ValueError as exc:
        if not args.project_review and (hint := record_hint(args.target)):
            reason = f"{exc} " if isinstance(exc, Unsupported) else ""
            raise Unsupported(reason + hint) from None
        raise

    def execute(aw):
        with ExitStack() as stack:

            def activate(selection):
                path, names, text_review, presentation = selection
                if args.sign_in or args.page is not None:
                    if names is not None or (
                        args.page is not None and not args.page.startswith("/")
                    ):
                        raise Unsupported(
                            "Select a page application and a fixed route such as /review."
                        )
                    if args.page_param:
                        presentation["page_argument"] = _page_argument(
                            presentation, args.page, args.page_param[0], focus
                        )
                    presentation.update(sign_in=args.sign_in, page=args.page)
                for directory in path.parents:
                    _check_pending(directory)
                    if directory == Path.cwd():
                        break
                if focus:
                    if focus.focus_tool and focus.focus_tool not in (names or []):
                        raise Unsupported(
                            "Choose a visible tool in the reviewed module."
                        )
                    if focus.focus_block:
                        if not _visible_block(presentation, names, focus.focus_block):
                            raise Unsupported(
                                "Choose a visible block in the reviewed module."
                            )
                        presentation["focus_block"] = focus.focus_block
                if names == []:
                    session = Session()
                    session.root = {
                        "kind": "column",
                        "children": _visual_nodes(session, [], presentation),
                    }
                    _style(session.root, presentation.get("appearance", {}))
                    _initial(session.root, focus)
                    return session
                host = "Terminal" if terminal else "Flutter"
                print(f"{host} · running trusted {path.name}", file=sys.stderr)
                try:
                    module = (
                        project.load(str(path.absolute().relative_to(project.root)))
                        if project
                        else plan.script.module()
                        if (plan := (presentation or {}).get("surface_plan"))
                        and plan.script
                        else rendering.load(path)
                    )
                except Exception as exc:  # noqa: BLE001 - no application text
                    line = _app_line(path, exc)
                    advice = _startup_hint(exc) or (
                        "Check for a misspelled or undefined name."
                        if isinstance(exc, NameError)
                        else "Check imports and top-level code."
                    )
                    if path.parent == Path.cwd() and (hint := record_hint(path.name)):
                        advice = hint
                    raise Unsupported(
                        f"Could not import {path.name}{line}. {advice}"
                    ) from None
                stack.enter_context(
                    rendering.resources(
                        rendering.registered(module, http=names is None), aw
                    )
                )
                session = Session(
                    widget_host="tui" if terminal else "flutter",
                    preview_images=terminal is None and hasattr(hug, "preview_image"),
                    preview_tables=hasattr(hug, "preview_table"),
                )
                try:
                    session.interface = (
                        "tui" if terminal else "web" if args.web else "desktop"
                    )
                    session.script = bool(
                        (presentation or {}).get("surface_plan")
                        and presentation["surface_plan"].script
                    )
                    prepare(session, module, path, names, aw, text_review, presentation)
                    if session.windows is not None:
                        stack.callback(session.windows.close)
                        if focus:
                            raise Unsupported("Component pages manage their own focus.")
                except (NameError, TypeError, ValueError) as exc:
                    if advice := _startup_hint(exc):
                        raise Unsupported(
                            f"Could not prepare {path.name}{_app_line(path, exc)}. {advice}"
                        ) from None
                    # A clock method is a valid Python value, and newer Python
                    # versions may evaluate annotations only at this point.
                    if path.parent == Path.cwd() and (hint := record_hint(path.name)):
                        reason = f"{exc} " if isinstance(exc, Unsupported) else ""
                        raise Unsupported(reason + hint) from None
                    raise
                if focus:
                    if session.protected is not None:
                        session.focus = focus
                    elif session.navigation is not None:
                        view = session.navigation
                        _initial(
                            view.root
                            if isinstance(view, Session)
                            else view.pages[view.route].root,
                            focus,
                        )
                    else:
                        _initial(session.root, focus)
                return session

            if project is not None and selection is None:
                from hug.rendering import Directory

                session = Directory(project, activate)
            elif selection is None:
                from hug.rendering import Project

                session = Project(
                    lambda file, revision: activate(select(file, reviewed=revision)),
                    package=args.package or "",
                )
            else:
                session = activate(selection)
            if terminal is not None:
                return terminal(session)
            return web(session, args.no_open) if args.web else desktop(session)

    return rendering.async_worker(execute)


def _check_pending(directory):
    # Match the on-disk pending-save barrier in hug dev before trusted import.
    for entry in directory.iterdir():
        if (
            re.fullmatch(r"\.guibuilder-[a-fA-F0-9]{32}\.(tmp|recovery)", entry.name)
            and not entry.is_symlink()
            and (
                entry.suffix == ".tmp"
                and entry.is_file()
                or entry.suffix == ".recovery"
                and entry.is_dir()
            )
        ):
            raise Unsupported(
                "Pending hug studio save. Review recovery before restarting."
            )


if __name__ == "__main__":
    os.umask(0o077)
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit(130)
    except Unsupported as exc:
        print(f"Could not start Flutter. {exc}", file=sys.stderr)
        sys.exit(2)
    except Exception:  # noqa: BLE001 - never publish a handler or import exception
        print(
            "Could not start Flutter. Check the local target, dependencies and access rules with hug check.",
            file=sys.stderr,
        )
        sys.exit(2)
