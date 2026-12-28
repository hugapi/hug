"""Single-submit application sessions in a disposable fixture child."""

import json
from contextlib import redirect_stdout
from http.client import HTTPConnection
from queue import Queue
from threading import Thread
from types import SimpleNamespace
from urllib.parse import urlsplit

from . import _native, _native_fixture, _worker


def _terminal(session, inputs, booleans):
    from .tui import Application

    app = Application(session)
    (form,) = app.nodes
    key = (app.nav.get("route"), form["id"])
    # Validate supplied controls but let the terminal encode omitted defaults.
    draft = _native_fixture.draft(form, inputs, booleans)
    app.drafts[key] = {name: draft[name] for name in inputs}
    app.submit(SimpleNamespace(), form, key, app.drafts[key])
    return app.results[key]


def _web_client(runtime, session):
    # The installed web host prints its private launch URL once. Keep it
    # inside this one-shot child. Process exit closes the loopback listener.
    links = Queue()

    class Launch:
        def write(self, text):
            if text.startswith("http://127.0.0.1:"):
                links.put(text)
            return len(text)

        def flush(self):
            pass

    with redirect_stdout(Launch()):
        Thread(target=runtime.web, args=(session, True), daemon=True).start()
        link = urlsplit(links.get(timeout=3))

    def post(**message):
        connection = HTTPConnection("127.0.0.1", link.port, timeout=5)
        try:
            connection.request(
                "POST",
                "/session",
                json.dumps(message, allow_nan=False).encode(),
                {
                    "Content-Type": "application/json",
                    "Origin": f"http://{link.netloc}",
                    "X-Hug-Session": link.fragment,
                },
            )
            response = connection.getresponse()
            if response.status != 200:
                raise ValueError
            return json.load(response)
        finally:
            connection.close()

    return post


def probe_web():
    """Exercise the installed loopback transport before any project import."""
    runtime = _native_fixture.probe()
    session = runtime.Session()
    session.root = session.component(("text", "Ready"))
    post = _web_client(runtime, session)
    if post(action="open") != {"root": {"kind": "text", "text": "Ready"}}:
        raise ValueError


def _web(runtime, session, inputs, booleans):
    post = _web_client(runtime, session)
    form = post(action="open")["root"]
    values = _native_fixture.draft(form, inputs, booleans)
    return post(action="submit", id=form["id"], values=values)


def run(adapter, function, case, source):
    if adapter == "tui":
        from . import _app_session as runtime
    else:
        runtime = _native_fixture.probe()
        if adapter == "flutter":
            return _native_fixture.run(
                runtime, function, {**case, "native": case[adapter]}, source
            )

    def check(plan):
        _, name, doc, fields = plan
        settings = json.loads(_worker._fixture_settings(source, plan))
        prepared = _native.desktop_form(plan)

        class Submission:
            # Observe typed output and transport text from the same invocation.
            reply = None

            def submit(self, inputs):
                if self.reply is not None:
                    raise ValueError
                self.reply = prepared.submit(inputs)
                return self.reply

        submission = Submission()
        session = runtime.Session()
        session.root = session.form(name, (submission, name, doc, fields), settings)
        booleans = {key for key, kind, *_ in fields if kind == "bool"}
        if adapter == "tui":
            wire = _terminal(session, case[adapter], booleans)
        else:
            wire = _web(runtime, session, case[adapter], booleans)
        return submission.reply is not None and _native_fixture._matches(
            submission.reply, wire, case
        )

    return _worker._fixture_plan(function, "ui", check)
