"""Run one explicitly selected form case in an offline browser."""

import json
import os

from . import _worker
from ._fixtures import _equal

# This address is only a document origin. Route interception supplies every
# response, even the first navigation. No request is continued to a server.
_ORIGIN = "http://hug.invalid/"
_CONTROLS = "form input:not([type=hidden]), form select, form textarea"


def browser_name():
    name = os.environ.get("HUG_BROWSER", "chromium")
    if name not in ("chromium", "firefox", "webkit"):
        raise ValueError("Set HUG_BROWSER to chromium, firefox or webkit.")
    return name


def launch_browser(playwright):
    return getattr(playwright, browser_name()).launch(headless=True)


def probe() -> None:
    """Check the selected engine in a disposable child before loading any project."""
    from playwright.sync_api import sync_playwright

    with sync_playwright() as playwright:
        launch_browser(playwright).close()


def _label(name):
    return " ".join(part[:1].upper() + part[1:] for part in name.split("_") if part)


def _enter(page, case, expect, settings, booleans):
    def label(key):
        leaf = key.rsplit(".", 1)[-1]
        return settings.get("fields", {}).get(key, {}).get("label", _label(leaf))

    values = case["browser"]
    seen = set()
    nulls = {name for name, value in values.items() if value is None}
    for field in page.locator(_CONTROLS).all():
        name = field.get_attribute("name")
        page.keyboard.press("Tab")
        expect(field).to_be_focused()
        if name.startswith("_hug_null."):
            target = name.removeprefix("_hug_null.")
            expect(field).to_have_accessible_name(f"Use null for {label(target)}")
            if target in values:
                use_null = target in nulls
                if field.is_checked() != use_null:
                    page.keyboard.press("Space")
                expect(field).to_be_checked(checked=use_null)
                nulls.discard(target)
            continue
        seen.add(name)
        expect(field).to_have_accessible_name(label(name))
        if name not in values or values[name] is None:
            continue
        value = values[name]
        kind = field.evaluate("control => control.type")
        if kind == "checkbox" and type(value) is bool:
            if field.is_checked() != value:
                page.keyboard.press("Space")
        elif kind == "select-one":
            if type(value) is bool:
                if name not in booleans:
                    return False
                value = str(value).lower()
            # A real empty choice can share its value with the disabled prompt.
            index = field.locator("option").evaluate_all(
                "(options, value) => options.findIndex(o => !o.disabled && o.value === value)",
                value,
            )
            if index < 0 or field.select_option(index=index) != [value]:
                return False
        elif isinstance(value, str) and kind != "checkbox":
            field.fill(value)
            if field.input_value() != value:
                return False
        else:
            return False
    return not nulls and values.keys() <= seen


def _verify(page, status, case, expect, settings):
    result = page.get_by_role(
        "region", name=settings.get("result_label", "Result"), exact=True
    )
    if "error" in case:
        if status != 400:
            return False
        error = case["error"]
        name = error["field"]
        # Dots in record paths are literal parts of the ID, not CSS classes.
        field = page.locator(f'[id="hug-field-{name}"]')
        summary = page.get_by_role("region", name="Check your submission")
        expect(summary).to_be_focused()
        expect(result).to_have_count(0)
        expect(field).to_have_attribute("aria-invalid", "true")
        expect(field).to_have_attribute("data-code", error["code"])
        description = f"hug-field-{name}-error"
        options = settings.get("fields", {}).get(name, {})
        hint = options.get("hint")
        if error["code"] == "invalid_float" and not hint:
            hint = "Use a decimal point, for example 1.25."
        hint = " ".join(filter(None, (hint, options.get("requirement"))))
        if hint:
            description += f" hug-field-{name}-hint"
            help_text = page.locator(f'[id="hug-field-{name}-hint"]')
            expect(help_text).to_be_visible()
            expect(help_text).to_have_text(hint)
        expect(field).to_have_attribute("aria-describedby", description)
        issue = page.locator(f'[id="hug-field-{name}-error"]')
        expect(issue).to_be_visible()
        summary.locator(f'a[href="#hug-field-{name}"]').press("Enter")
        expect(field).to_be_focused()
        return bool(issue.inner_text().strip())
    if status != 200:
        return False
    expect(result).to_be_visible()
    actual = result.locator("pre").text_content()
    expected = case["expect"]
    if isinstance(expected, str):
        return actual == expected
    return _equal(json.loads(actual), expected)


def run(function, case: dict, source=None) -> bool:
    """Use Playwright only when the sidecar requests this optional adapter."""
    from playwright.sync_api import Error, expect, sync_playwright

    def exercise(request, settings, booleans):
        methods = []

        def route_form(route):
            req = route.request
            methods.append(req.method)
            if (
                req.url != _ORIGIN
                or not req.is_navigation_request()
                or methods not in (["GET"], ["GET", "POST"])
            ):
                methods.append("rejected")
                route.abort()
                return
            status, html = request(req.post_data)
            route.fulfill(
                status=status, content_type="text/html; charset=utf-8", body=html
            )

        with sync_playwright() as playwright:
            browser = launch_browser(playwright)
            try:
                # Firefox rejects offline loads before interception. Install
                # the deny-by-default route before creating any page.
                context = browser.new_context(
                    offline=browser.browser_type.name != "firefox",
                    java_script_enabled=False,
                    service_workers="block",
                )
                context.route("**/*", route_form)
                page = context.new_page()
                page.set_default_timeout(3000)
                first = page.goto(_ORIGIN)
                if first.status != 200 or not _enter(
                    page, case, expect, settings, booleans
                ):
                    return False
                page.keyboard.press("Tab")
                submit = page.get_by_role(
                    "button",
                    name=settings.get("button", _label(function.__name__)),
                    exact=True,
                )
                expect(submit).to_be_focused()
                with page.expect_response(
                    lambda response: response.request.method == "POST"
                ) as sent:
                    page.keyboard.press("Enter")
                return methods == ["GET", "POST"] and _verify(
                    page, sent.value.status, case, expect, settings
                )
            finally:
                browser.close()

    try:
        return _worker.fixture_ui(function, exercise, source)
    except (AssertionError, Error, json.JSONDecodeError):
        # Playwright's assertion text can contain sensitive input or output.
        return False
