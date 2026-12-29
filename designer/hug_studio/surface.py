"""Studio editor for explicit surface documents. No project imports."""

import difflib
import hashlib
import json
import os
import secrets
import stat
import tempfile
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from hug import surface
from hug.surface import VERSION, apply_style, named_fields, named_layouts, validate

from .surface_history import History


def _active(layers):
    return next((data for data in reversed(layers) if data is not None), None)


def _level(data):
    if data is None:
        return 0
    settings = json.loads(data)
    if not isinstance(settings, dict):
        raise TypeError("Expected a style document")
    if "layer" in settings:
        if settings["layer"] != 3:
            raise ValueError("Expected style layer 3")
        return 2
    return int("previousStyle" in settings)


def _transition(layers, data):
    """Compute the single file operation for review, save and history."""
    current = _level(_active(layers))
    target = _level(data)
    index = max(current, target)
    after = data
    if target < current:
        if data != _active(layers[:current]):
            raise ValueError("Restore the fallback style before changing it.")
        after = None
    elif target:
        fallback = _active(layers[:target])
        expected = (
            hashlib.sha256(fallback).hexdigest() if fallback is not None else None
        )
        candidate = json.loads(data)
        if "previousStyle" not in candidate or candidate["previousStyle"] != expected:
            raise ValueError("The fallback style changed. Reopen Studio.")
    return index, layers[index], after


def _repair(model, settings):
    """Offer a minimal repair only when the remaining graph validates."""
    placements = settings.get("placements", {})
    choices = surface.placement_choices(model)
    owners = choices["parents"]
    added = settings.get("groups", {})
    destinations = set(choices["groups"]) | set(added)
    stale = [
        key
        for key, (origin, target) in placements.items()
        if owners.get(key, "@root" if key in added else None) != origin
        or target not in destinations
    ]
    if not stale:
        return None
    remaining = dict(placements)
    for key in stale:
        del remaining[key]
    try:
        groups = surface.child_orders(model, placements=remaining, groups=added)
    except ValueError:
        return None
    orders = [
        name
        for name, keys in settings.get("orders", {}).items()
        if set(keys) != set(groups.get(name, ()))
    ]
    return {"placements": stale, "orders": orders}, groups


class Session:
    def __init__(self, root):
        self.source = root / "surface.json"
        self.path = root / "surface.style.json"
        self.ordered = root / "surface.style.2.json"
        self.placed = root / "surface.style.3.json"
        self.files = (self.path, self.ordered, self.placed)
        self.before = self.snapshot()
        self.accepted = None
        self.history = History(self.source, self.before)

    def request(self, op, **args):
        """Handle only surface operations on the native Studio pipe."""
        from .session import StudioError

        try:
            if op == "project" and not args:
                return {"surface": self.review()}
            if op == "surface_review" and set(args) == {"style"}:
                return self.review(args["style"])
            if op == "surface_move" and set(args) == {"style", "move"}:
                return self.review(args["style"], move=args["move"])
            if op == "surface_reset" and not args:
                return self.review()
            if op == "surface_redo" and not args:
                return self.review(redo=True)
            if op == "surface_undo" and not args:
                return self.review(undo=True)
            if op == "surface_save" and set(args) == {"ticket"}:
                return self.save(args["ticket"])
        except (TypeError, ValueError, KeyError) as exc:
            raise StudioError(str(exc)) from None
        except OSError:
            raise StudioError(
                "Check workspace permissions and reopen Studio."
            ) from None
        raise StudioError("Unknown surface operation.")

    def snapshot(self):
        for p in (self.source, *self.files):
            try:
                info = p.lstat()
            except FileNotFoundError:
                # Another editor may have undone a saved sidecar. The actual
                # snapshot below still has to match before review or save.
                continue
            if not stat.S_ISREG(info.st_mode) or info.st_size > 1024 * 1024:
                raise ValueError("Choose regular documents up to one MiB")
        if hasattr(surface, "style_layers"):
            layers = surface.style_layers(self.source)
        else:
            if self.placed.exists():
                raise ValueError("Install the matching Hug core for group changes")
            if hasattr(surface, "style_snapshot"):
                active, legacy = surface.style_snapshot(self.source)
                layers = (legacy, active if active != legacy else None, None)
            else:
                if self.ordered.exists():
                    raise ValueError(
                        "Install the matching Hug core for ordered layouts"
                    )
                try:
                    legacy = self.path.read_bytes()
                except FileNotFoundError:
                    legacy = None
                layers = (legacy, None, None)
        return self.source.read_bytes(), _active(layers), layers

    def review(self, style=None, undo=False, redo=False, *, move=None):
        self.accepted = None
        if self.snapshot() != self.before:
            raise ValueError("Files changed on disk. Reopen Studio.")
        source, old, layers = self.before
        model = validate(json.loads(source))
        base = hashlib.sha256(source).hexdigest()
        if (
            type(undo) is not bool
            or type(redo) is not bool
            or (undo and redo)
            or ((undo or redo) and style is not None)
        ):
            raise ValueError("Choose one history operation")
        if move is not None:
            if not (
                hasattr(surface, "place")
                and isinstance(move, list)
                and len(move) in (2, 3)
                and isinstance(style, dict)
            ):
                raise ValueError("Select a component and destination")
            style = surface.place(
                model, style, *move[:2], create=move[2] if len(move) == 3 else None
            )
        step = int(redo) - int(undo)
        if step:
            next_bytes = self.history.target(step)
        elif style is not None:
            style = dict(style, base=base)
            style.pop("previousStyle", None)
            style.pop("layer", None)
            for name in ("orders", "placements", "groups"):
                if style.get(name) == {}:
                    style.pop(name)
            if "orders" in style and not hasattr(surface, "style_snapshot"):
                raise ValueError("Install the matching Hug core for ordered layouts")
            transfers = "placements" in style or "groups" in style
            if transfers and not hasattr(surface, "style_layers"):
                raise ValueError("Install the matching Hug core for group changes")
            level = max(_level(old), 2 if transfers else int("orders" in style))
            if level == 2:
                style["layer"] = 3
            if level:
                previous = _active(layers[:level])
                style["previousStyle"] = (
                    hashlib.sha256(previous).hexdigest()
                    if previous is not None
                    else None
                )
            if style.get("layout") == model["root"]["kind"]:
                style.pop("layout")
            next_bytes = (
                json.dumps(style, indent=2, ensure_ascii=False) + "\n"
            ).encode()
        else:
            next_bytes = old
        if next_bytes is not None and len(next_bytes) > 1024 * 1024:
            raise ValueError("Keep the style document within one MiB")
        settings = (
            json.loads(next_bytes)
            if next_bytes is not None
            else {"version": VERSION, "tokens": {}, "layout": model["root"]["kind"]}
        )
        index, before, after = _transition(layers, next_bytes)
        settings.pop("previousStyle", None)
        settings.pop("layer", None)
        inherited = {key: item["kind"] for key, item in named_layouts(model).items()}
        field_defaults = {
            key: {name: field.get(name) for name in ("label", "hint", "control")}
            for key, field in named_fields(model).items()
        }
        inherited_tokens = model["tokens"].copy()
        # Older 3.0 alpha cores have no ordering support.
        groups = (
            surface.child_orders(model) if hasattr(surface, "style_snapshot") else {}
        )
        stale_placements = []
        stale_orders = []
        ignored = []
        changed = isinstance(settings, dict) and settings.get("base", base) != base
        recovery = changed and style is None
        options = {}
        if recovery and hasattr(surface, "child_orders"):
            options["stale_orders"] = stale_orders
        if recovery and hasattr(surface, "place"):
            options["stale_placements"] = stale_placements
        apply_style(
            model,
            settings,
            stale_controls=ignored if recovery else None,
            **options,
        )
        if (
            settings.get("placements") or settings.get("groups")
        ) and not stale_placements:
            inherited.update(settings.get("groups", {}))
            groups = surface.child_orders(
                json.loads(source),
                placements=settings.get("placements"),
                groups=settings.get("groups"),
            )
        warnings = [self.history.warning] if self.history.warning else []
        repair = None
        if stale_placements:
            proposed = _repair(json.loads(source), settings)
            if proposed:
                # Both editors must order the children that will actually
                # survive the repair, including retained incoming moves.
                repair, groups = proposed
                inherited.update(settings.get("groups", {}))
                stale_orders = repair["orders"]
            action = (
                "Review removal of stale moves for "
                + ", ".join(repair["placements"])
                + ". Order controls show the groups after repair. "
                if repair
                else "Reset groups and order before saving. "
            )
            warnings.append("Group changes ignored. " + action + stale_placements[0])
        if stale_orders:
            warnings.append(
                "Changed child groups use source order. Reset order before saving: "
                + ", ".join(stale_orders)
            )
        if ignored:
            warnings.append(
                "Incompatible controls ignored. Choose inherit before saving: "
                + ", ".join(ignored)
            )
        stale_fields = sorted(set(settings.get("fields", {})) - set(field_defaults))
        if stale_fields:
            warnings.append(
                "Missing fields ignored. Clear their overrides to remove: "
                + ", ".join(stale_fields)
            )
        if settings.get("base", base) != base:
            warnings.append("Base document changed. Review inherited settings.")
        stale = sorted(set(settings.get("layouts", {})) - set(inherited))
        if stale:
            warnings.append(
                "Missing layouts ignored. Choose inherit to remove: " + ", ".join(stale)
            )
        target = self.files[index].name
        diff = "".join(
            difflib.unified_diff(
                (before or b"").decode().splitlines(True),
                (after or b"").decode().splitlines(True),
                target if before is not None else "/dev/null",
                target if after is not None else "/dev/null",
            )
        )
        ticket = None
        if diff:
            ticket = secrets.token_hex(16)
            self.accepted = (ticket, next_bytes, step)
        return {
            "repair": repair,
            "placementChoices": surface.placement_choices(model)
            if hasattr(surface, "place")
            else None,
            "childOrders": groups,
            "staleOrders": stale_orders,
            "styleFile": target,
            "fieldDefaults": field_defaults,
            "tokenNames": [
                "paper",
                "ink",
                "accent",
                "font",
                "fontFile",
                "backgroundImage",
                "gap",
                "radius",
                "breakpoint",
                "darkPaper",
                "darkInk",
                "darkAccent",
                "gradient",
                "shadow",
                "border",
                "hover",
                "focus",
                "duration",
                "icon",
            ],
            "diff": diff,
            "ticket": ticket,
            "model": model,
            "style": {**settings, "layout": model["root"]["kind"]},
            "inherited": inherited,
            "inheritedTokens": inherited_tokens,
            "warning": " ".join(warnings),
            "undo": self.history.position > 0,
            "redo": self.history.position + 1 < len(self.history.revisions),
        }

    def save(self, ticket):
        if not self.accepted or ticket != self.accepted[0]:
            raise ValueError("Review these changes first")
        _, data, step = self.accepted
        self.accepted = None
        self.history.commit(data, step, lambda: self.write(data))
        layers = list(self.before[2])
        index, _, after = _transition(layers, data)
        layers[index] = after
        self.before = self.before[0], data, tuple(layers)
        return self.review()

    def write(self, data):
        index, old, data = _transition(self.before[2], data)
        path = self.files[index]
        replacing = old is not None
        temp = None
        try:
            if data is not None:
                with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
                    temp = Path(f.name)
                    if replacing:
                        os.chmod(temp, path.stat().st_mode & 0o777)
                    f.write(data)
            if self.snapshot() != self.before:
                raise ValueError("Files changed on disk. Reopen Studio.")
            if data is None:
                path.unlink()
            elif replacing:
                os.replace(temp, path)
            else:
                os.link(temp, path)
        finally:
            if temp:
                temp.unlink(missing_ok=True)


def launch(no_open):
    lock = threading.Lock()
    try:
        session = Session(Path.cwd())
        session.review()
    except (OSError, TypeError, ValueError, KeyError) as exc:
        raise SystemExit(f"Cannot open surface.json. {exc}") from None
    route = "/" + secrets.token_urlsafe(24)

    class Handler(BaseHTTPRequestHandler):
        timeout = 5

        def log_message(self, *args):
            pass

        def reply(self, body, kind):
            self.send_response(200)
            self.send_header("Content-Type", kind + "; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header(
                "Content-Security-Policy",
                "default-src 'none'; connect-src 'self'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; frame-ancestors 'none'",
            )
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            if self.path != route or self.headers.get("Host") != host:
                return self.send_error(404)
            self.reply(
                Path(__file__).with_name("surface.html").read_bytes(), "text/html"
            )

        def do_POST(self):
            if (
                self.path != route
                or self.headers.get("Host") != host
                or self.headers.get("Origin") != "http://" + host
                or self.headers.get("Content-Type") != "application/json"
            ):
                return self.send_error(403)
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if not 0 < length <= 65536:
                    raise ValueError("Request too large")
                command = json.loads(self.rfile.read(length))
                with lock:
                    if "save" in command:
                        result = session.save(command["save"])
                    else:
                        result = session.review(
                            command.get("style"),
                            command.get("undo", False),
                            command.get("redo", False),
                            move=command.get("move"),
                        )
            except (ValueError, TypeError, OSError, KeyError) as error:
                result = {"error": str(error)}
            self.reply(json.dumps(result).encode(), "application/json")

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        host = f"127.0.0.1:{server.server_port}"
        url = "http://" + host + route
        print(url, flush=True)
        if not no_open:
            webbrowser.open(url)
        server.serve_forever()
