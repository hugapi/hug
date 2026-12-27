"""Edit a two-page HTML site's CSS and exercise both pages without studio.

Use the same installation wrappers as rehearse_visual.py. All edits and the
shipping calculation are confined to a disposable copy of examples/shipping.
"""

import argparse
import base64
import re
import sys
import tempfile
import tomllib
from http.client import HTTPConnection, RemoteDisconnected
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from rehearse import button, enter, visit
from rehearse_visual import exchange, pick, safe

SOURCE = "app.py"
SETTINGS = "app.hug.toml"
CSS = "h1 { color: #6b2344; font-family: monospace; } p { font-size: 1.25rem; } .column { gap: 2rem; }"
SCOPE = ".hug.composed main"
CONSENT = "I reviewed the CSS, affected pages and resource loads."


def fixture(root):
    directory = HERE.parents[1] / "examples" / "shipping"
    modules = {name: (directory / name).read_bytes() for name in (SOURCE, "file.py")}
    # Signal execution separately from the import-free CSS operations.
    marker = b'from pathlib import Path as _Path\n_Path("imported").touch()\n'
    # Keep the declarative site file exact. Its ordinary sibling import
    # supplies the tripwire without adding a top-level call beside hug.site.
    modules["file.py"] = marker + modules["file.py"]
    for name, content in modules.items():
        (root / name).write_bytes(content)
    return modules


def appearance(page, title):
    main = page.locator(SCOPE)
    heading = main.get_by_role("heading", name=title, level=1, exact=True)
    expect(heading).to_have_css("color", "rgb(107, 35, 68)")
    expect(heading).to_have_css("font-family", "monospace")
    expect(main.locator("p:not([class])").first).to_have_css("font-size", "20px")
    expect(main.locator(".column").first).to_have_css("gap", "32px")


def preview(page):
    with exchange(page, "op", "website") as opened:
        button(page, "Preview HTML").click()
    assert opened.value.request.post_data_json["mode"] == "preview"
    document = opened.value.json()["result"]
    assert document["website"]["resources"] == []
    link = document["url"]
    assert re.fullmatch(r"http://127\.0\.0\.1:[1-9]\d{0,4}/[0-9a-f]{48}", link)
    url = urlsplit(link)
    assert url.port != urlsplit(page.url).port
    context = page.context
    resources = []

    def only_document(route):
        if (
            route.request.url == link
            and route.request.method == "GET"
            and not resources
        ):
            resources.append("document")
            route.continue_()
        else:
            resources.append("unexpected")
            route.abort()

    # The popup must use a separate loopback origin. Neither application
    # data nor the editor session is needed to inspect its rendered style.
    context.route("**/*", only_document)
    try:
        with (
            context.expect_event(
                "response", predicate=lambda reply: reply.url == link
            ) as received,
            context.expect_page() as popup,
        ):
            button(page, "Open preview").click()
        tab = popup.value
        tab.wait_for_load_state()
        assert tab.url == link
        response = received.value
        assert response.status == 200
        assert response.headers["cache-control"] == "no-store"
        assert response.headers["referrer-policy"] == "no-referrer"
        policy = response.headers["content-security-policy"].split("; ")
        assert {
            "sandbox",
            "default-src 'none'",
            "form-action 'none'",
            "frame-ancestors 'none'",
        } <= set(policy)
        assert "referer" not in response.request.headers
        appearance(tab, "Shipping calculator")
        expect(tab.locator("footer")).to_contain_text("No application code runs.")
        expect(
            tab.locator("script,a[href],input:enabled,button:enabled")
        ).to_have_count(0)
        tab.close()
        assert resources == ["document"]
    finally:
        context.unroute("**/*", only_document)
    # Once consumed this endpoint may already have stopped listening.
    conn = HTTPConnection("127.0.0.1", url.port, timeout=2)
    try:
        conn.request("GET", url.path)
        assert conn.getresponse().status == 404
    except (ConnectionRefusedError, ConnectionResetError, RemoteDisconnected):
        pass
    finally:
        conn.close()
    button(page, "Done").click()


def review(page, command):
    op = "website" if command == "Review CSS" else "websiteundo"
    with exchange(page, "op", op) as response:
        button(page, command).click()
    data = response.value.json()["result"]
    assert data["settings"] == SETTINGS
    assert {
        (route["name"], route["route"], route["guarded"])
        for route in data["site_routes"]
    } == {("quote", "/", False), ("packing", "/packing", False)}
    assert data["delete"] == (command == "Undo")
    expect(button(page, "Save changes")).to_be_disabled()
    shown = safe(page)
    assert "Resource loads · None" in shown
    assert "quote · /" in shown and "packing · /packing" in shown
    if command != "Undo":
        assert data["website"] == {
            "scope": SCOPE,
            "resources": [],
            "selectors": ["h1", "p", ".column"],
            "css": CSS,
            "version": 1,
        }
        assert "Selectors · h1, p, .column" in shown and SCOPE in shown
    return response.value.request.post_data_json, data


def approve(page, proposal):
    command, reviewed = proposal
    approve = page.get_by_role("checkbox", name=CONSENT)
    expect(approve).not_to_be_checked()
    approve.click()
    with exchange(page, "op", command["op"]) as saved:
        button(page, "Save changes").click()
    payload = {**command, "digest": reviewed["digest"], "acknowledged": True}
    if command["op"] == "website":
        payload["mode"] = "save"
    assert saved.value.request.post_data_json == payload
    assert saved.value.json()["result"]["reverse"]
    expect(button(page, "Website CSS")).to_be_enabled()


def design(page, root):
    path = root / SETTINGS
    page.set_viewport_size({"width": 1390, "height": 1470})
    expect(button(page, "Open page quote · app.py")).to_be_enabled()
    button(page, "Website CSS").click()
    for bad in (
        "p { position: fixed; }",
        'p { background-image: url("/unexpected.png"); }',
    ):
        enter(page, "Scoped CSS", bad)
        with exchange(page, "op", "website") as refused:
            button(page, "Review CSS").click()
        denial = refused.value.json()
        assert refused.value.status == 409 and denial["ok"] is False
        if "url(" in bad:
            assert "URLs" in denial["error"] and "unexpected.png" not in denial["error"]
        expect(
            page.locator("flt-semantics")
            .get_by_text(denial["error"], exact=False)
            .first
        ).to_be_attached()
        expect(button(page, "Save changes")).to_have_count(0)
        assert not path.exists()
    enter(page, "Scoped CSS", CSS)
    preview(page)
    review(page, "Review CSS")
    button(page, "Back").click()
    draft = page.get_by_role("textbox", name="Scoped CSS")
    draft.click()
    expect(draft).to_have_value(CSS)
    assert not path.exists()
    proposed = review(page, "Review CSS")
    approve(page, proposed)
    content = path.read_bytes()
    assert tomllib.loads(content.decode()) == {"_html": {"version": 1, "css": CSS}}
    assert [
        line[1:]
        for line in proposed[1]["diff"].splitlines()[3:]
        if line.startswith("+")
    ] == content.decode().splitlines()
    approve(page, review(page, "Undo"))
    assert not path.exists()
    approve(page, review(page, "Redo"))
    assert path.read_bytes() == content
    pick(page, "Open page", "packing · app.py")
    button(page, "Website CSS").click()
    draft.click()
    expect(draft).to_have_value(CSS)
    assert not (root / "imported").exists()
    return content


def website(page, root):
    appearance(page, "Shipping calculator")
    assert (root / "imported").exists()
    page.get_by_role("textbox", name="Weight").fill("10")
    page.get_by_role("checkbox", name="International").check()
    button(page, "Calculate shipping").click()
    expect(page.locator("main")).to_contain_text("45.0")
    page.get_by_role("link", name="Packing guide").click()
    appearance(page, "Packing guide")
    expect(page.locator("main")).to_contain_text("Weekday pickup closes at 4 pm.")
    page.get_by_role("link", name="Quote").click()
    appearance(page, "Shipping calculator")


def without_styles(browser, address):
    # Use the same running server in a new session with page JavaScript off.
    # A page.route handler alone misses the GET after a form's 303. Add a
    # stricter CSP on each document response using Chromium's network layer,
    # preserving every server policy and the original HTML body.
    with browser.new_context(
        java_script_enabled=False, service_workers="block"
    ) as context:
        page = context.new_page()
        page.set_default_timeout(9000)
        session = context.new_cdp_session(page)
        seen = []
        denied = []

        def local(route):
            request = route.request
            if request.resource_type == "document" and request.url in {
                address,
                address + "packing",
            }:
                route.continue_()
            else:
                denied.append(request.resource_type)
                route.abort()

        def restrict(event):
            request = event["request"]
            token = {"requestId": event["requestId"]}
            headers = event["responseHeaders"]
            status = event["responseStatusCode"]
            seen.append((request["method"], urlsplit(request["url"]).path, status))
            if status == 303:
                if any(
                    h["name"].lower() == "location" and h["value"] == "/"
                    for h in headers
                ):
                    session.send("Fetch.continueRequest", token)
                else:
                    session.send(
                        "Fetch.failRequest", {**token, "errorReason": "BlockedByClient"}
                    )
                return
            payload = session.send("Fetch.getResponseBody", token)
            body = payload["body"]
            if not payload["base64Encoded"]:
                body = base64.b64encode(body.encode()).decode()
            session.send(
                "Fetch.fulfillRequest",
                {
                    **token,
                    "responseCode": status,
                    "responseHeaders": [
                        *headers,
                        {
                            "name": "Content-Security-Policy",
                            "value": "style-src 'none'",
                        },
                    ],
                    "body": body,
                },
            )

        page.route("**/*", local)
        session.on("Fetch.requestPaused", restrict)
        session.send(
            "Fetch.enable",
            {"patterns": [{"resourceType": "Document", "requestStage": "Response"}]},
        )

        def plain(title):
            expect(
                page.get_by_role("heading", name=title, level=1, exact=True)
            ).to_be_visible()
            assert page.evaluate("document.styleSheets.length") == 0
            expect(page.get_by_role("link")).to_have_count(2)

        page.goto(address)
        plain("Shipping calculator")
        quote = page.get_by_role("link", name="Quote")
        packing = page.get_by_role("link", name="Packing guide")
        form = page.get_by_role("form", name="Calculate shipping")
        weight = form.get_by_role("textbox", name="Weight")
        international = form.get_by_role("checkbox", name="International")
        page.keyboard.press("Tab")
        expect(quote).to_be_focused()
        page.keyboard.press("Tab")
        expect(packing).to_be_focused()
        page.keyboard.press("Tab")
        expect(weight).to_be_focused()
        page.keyboard.type("10")
        page.keyboard.press("Tab")
        expect(international).to_be_focused()
        expect(international).not_to_be_checked()
        page.keyboard.press("Tab")
        expect(button(form, "Calculate shipping")).to_be_focused()
        page.keyboard.press("Enter")
        expect(form.get_by_role("heading", name="Result")).to_be_visible()
        expect(form).to_contain_text("12.5")
        plain("Shipping calculator")
        packing.press("Enter")
        plain("Packing guide")
        expect(page.get_by_role("main")).to_contain_text(
            "Weekday pickup closes at 4 pm."
        )
        expect(page.get_by_role("form")).to_have_count(0)
        quote.press("Enter")
        plain("Shipping calculator")
        assert not denied and seen == [
            ("GET", "/", 200),
            ("POST", "/", 303),
            ("GET", "/", 200),
            ("GET", "/packing", 200),
            ("GET", "/", 200),
        ], (denied, seen)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("launcher", type=Path)
    parser.add_argument("--app-launcher", type=Path, required=True)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as directory, sync_playwright() as playwright:
        root = Path(directory)
        original = fixture(root)
        browser = playwright.chromium.launch()
        try:
            with visit(
                browser,
                root,
                [
                    args.launcher.resolve(),
                    "hug",
                    "design",
                    "--web",
                    "--no-open",
                    SOURCE,
                ],
            ) as page:
                settings = design(page, root)
            assert set(root.iterdir()) == {
                root / SOURCE,
                root / "file.py",
                root / SETTINGS,
            }
            assert all(
                (root / name).read_bytes() == source
                for name, source in original.items()
            )
            with visit(
                browser,
                root,
                [
                    args.app_launcher.resolve(),
                    "hug",
                    "web",
                    "--html",
                    "--no-open",
                    SOURCE,
                ],
            ) as page:
                website(page, root)
                without_styles(browser, page.url)
            assert all(
                (root / name).read_bytes() == source
                for name, source in original.items()
            )
            assert (root / SETTINGS).read_bytes() == settings
        finally:
            browser.close()
    print(
        "Verified scoped CSS, private preview, rejection, exact reviewed save, undo, redo, both HTML routes and keyboard submission with CSS and JavaScript disabled."
    )


if __name__ == "__main__":
    main()
