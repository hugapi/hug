"""Loopback-only FastAPI control, staged beside board.py by the benchmark."""

import re
import secrets
from dataclasses import dataclass
from pathlib import Path
from threading import Lock
from time import monotonic
from typing import Annotated
from urllib.parse import urlencode

from board import create_post, recent_posts
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from html_project import member
from jinja2 import Environment, FileSystemLoader, StrictUndefined
from markupsafe import Markup

app = FastAPI(openapi_url=None, docs_url=None, redoc_url=None)
root = Path(__file__).parent
templates = Environment(
    loader=FileSystemLoader(root), autoescape=True, undefined=StrictUndefined
)
# Trusted, fixed local framework assets only. All application data is escaped.
templates.globals.update(
    styles=Markup(
        "".join(
            (root / name).read_text("utf-8") for name in ("form.css", "components.css")
        )
    ),
    script=Markup(
        (root / "error-focus.js").read_text("utf-8")
        + (root / "components.js").read_text("utf-8")
    ),
)
template = templates.get_template("html_control.html")
CURSOR = "cursor.recent_posts"
NO_STORE = {"Cache-Control": "no-store"}


@dataclass
class Session:
    actor: str
    token: str
    expires: float
    notice: tuple[float, str] | None = None


sessions: dict[str, Session] = {}
lock = Lock()


@app.exception_handler(HTTPException)
async def denied(request, exc):
    return Response(status_code=exc.status_code, headers=NO_STORE)


def identify(request: Request) -> str:
    host, port = request.scope["server"]
    expected = f"127.0.0.1:{port}"
    headers = request.headers
    if host != "127.0.0.1" or headers.getlist("host") != [expected]:
        raise HTTPException(403)
    if headers.getlist("origin") not in ([], ["http://" + expected]):
        raise HTTPException(403)
    if len(headers.getlist("authorization")) != 1:
        raise HTTPException(403)
    try:
        return member(headers["authorization"])
    except PermissionError:
        raise HTTPException(403) from None


def url(cursor):
    return "/" if cursor is None else "/?" + urlencode({CURSOR: cursor})


def location(request):
    query = request.query_params
    if query and (
        set(query) != {CURSOR}
        or len(query.getlist(CURSOR)) != 1
        or len(query[CURSOR].encode()) > 1024
    ):
        raise HTTPException(400)
    return url(query.get(CURSOR))


def cookie_name(request):
    return f"hug_session_{request.scope['server'][1]}_0"


def read_session(request, actor):
    sid = request.cookies.get(cookie_name(request))
    now = monotonic()
    with lock:
        for key in [k for k, s in sessions.items() if s.expires <= now]:
            del sessions[key]
        if sid not in sessions:
            if len(sessions) >= 512:
                raise HTTPException(503)
            sid = secrets.token_hex(32)
            sessions[sid] = Session(actor, secrets.token_hex(32), now + 1800)
        session = sessions[sid]
        if session.actor != actor:
            session.actor = actor
            session.token = secrets.token_hex(32)
            session.notice = None
        notice, session.notice = session.notice, None
        email = notice[1] if notice and notice[0] > now else ""
        return sid, session.token, email


def render(
    request,
    action,
    *,
    fragment=False,
    sid="",
    token="",
    email="",
    text="",
    saved=False,
    errors=None,
):
    page = None
    if saved or "x-hug-form" not in request.headers:
        page = recent_posts(cursor=request.query_params.get(CURSOR), limit=20)
    nonce = "" if fragment else secrets.token_hex(32)
    body = template.render(
        fragment=fragment,
        nonce=nonce,
        action=action,
        token=token,
        email=email,
        text=text,
        saved=saved,
        errors=errors or {},
        page=page,
        older=url(page.next_cursor) if page and page.next_cursor else None,
    )
    response = HTMLResponse(body, status_code=400 if errors else 200, headers=NO_STORE)
    if not fragment:
        response.set_cookie(cookie_name(request), sid, httponly=True, samesite="strict")
        response.headers["Content-Security-Policy"] = (
            f"default-src 'none'; style-src 'nonce-{nonce}'; script-src 'nonce-{nonce}'; "
            "connect-src 'self'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'"
        )
    return response


@app.get("/")
def home(request: Request, actor: Annotated[str, Depends(identify)]):
    action = location(request)
    if "x-hug-table" in request.headers:
        if "x-hug-form" in request.headers:
            raise HTTPException(400)
        if request.headers.getlist("x-hug-table") != ["recent_posts"]:
            raise HTTPException(404)
        return render(request, action, fragment=True)
    if request.headers.getlist("x-hug-form") not in ([], ["create_post"]):
        raise HTTPException(404)
    sid, token, email = read_session(request, actor)
    return render(request, action, sid=sid, token=token, email=email, saved=bool(email))


def valid_email(value):
    user, _, host = value.partition("@")
    return (
        len(value) <= 254
        and re.fullmatch(r"[a-zA-Z0-9.!#$%&'*+/=?^_`{|}~-]{1,64}", user)
        and not user.startswith(".")
        and not user.endswith(".")
        and ".." not in user
        and "." in host
        and all(
            re.fullmatch(r"[a-zA-Z0-9-]{1,63}", label)
            and not label.startswith("-")
            and not label.endswith("-")
            for label in host.split(".")
        )
    )


async def submission(request: Request):
    if (
        request.headers.get("content-type", "").split(";")[0]
        != "application/x-www-form-urlencoded"
    ):
        raise HTTPException(415)
    if len(await request.body()) > 65536:
        raise HTTPException(413)
    form = await request.form()
    if len(form) != len(form.multi_items()) or set(form) - {
        "email",
        "text",
        "_hug_form",
        "_hug_csrf",
    }:
        raise HTTPException(400)
    return form


@app.post("/")
def submit(
    request: Request,
    actor: Annotated[str, Depends(identify)],
    form: Annotated[dict, Depends(submission)],
):
    action = location(request)
    if "x-hug-table" in request.headers or "_hug_form" not in form:
        raise HTTPException(400)
    if request.headers.getlist("x-hug-form") not in ([], [form["_hug_form"]]):
        raise HTTPException(400)
    sid = request.cookies.get(cookie_name(request))
    token = form.get("_hug_csrf", "")
    with lock:
        session = sessions.get(sid)
        if (
            not session
            or session.expires <= monotonic()
            or not token.isascii()
            or not secrets.compare_digest(session.token, token)
        ):
            raise HTTPException(403)
        if session.actor != actor or form["_hug_form"] != "create_post":
            raise HTTPException(409)
    email, text = form.get("email", ""), form.get("text", "")
    errors = {}
    if not valid_email(email):
        errors["email"] = (
            "invalid_email",
            "Email must be an email address such as name@example.org.",
        )
    if not text.strip():
        errors["text"] = ("empty", "Text must be more than whitespace.")
    if errors:
        return render(
            request, action, sid=sid, token=token, email=email, text=text, errors=errors
        )
    create_post(email, text)
    with lock:
        if session.actor == actor and session.token == token:
            session.notice = (monotonic() + 60, email)
    return RedirectResponse(action, status_code=303, headers=NO_STORE)
