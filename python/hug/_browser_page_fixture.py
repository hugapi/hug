"""Exercise one explicit page submission against the in-process router."""

from ._browser_fixture import _ORIGIN, _label, launch_browser
from ._page_case import check


def _controls(page, case, expect):
    (form,) = page.locator("form").all()
    label = form.get_attribute("aria-label")
    if (
        not label
        or not form.is_visible()
        or form.get_attribute("data-hug-form") != case["submit"]
        or form.get_attribute("method") != "post"
        or form.get_attribute("action") != "/"
        or page.locator("[form], base").count()
        or form.locator(
            "[formaction], [formmethod], [formtarget], .destructive"
        ).count()
        or form.get_attribute("target")
        or form.get_attribute("enctype")
    ):
        raise ValueError
    hidden = form.locator('input[type="hidden"]')
    if (
        hidden.count() != 2
        or form.locator('[name="_hug_form"]').input_value() != case["submit"]
        or not form.locator('[name="_hug_csrf"]').input_value()
    ):
        raise ValueError
    (button,) = form.locator("button").all()
    if (
        button.get_attribute("type") != "submit"
        or not button.is_enabled()
        or not button.is_visible()
    ):
        raise ValueError
    expect(button).to_have_accessible_name(label)
    fields = {}
    for field in form.locator("input:not([type=hidden]), select, textarea").all():
        name = field.get_attribute("name")
        if name not in case["draft"] or name in fields or not field.is_enabled():
            raise ValueError
        kinds = (
            ("checkbox",)
            if type(case["draft"][name]) is bool
            else ("text", "email", "textarea")
        )
        if field.evaluate("el => el.type") not in kinds or not field.is_visible():
            raise ValueError
        expect(field).to_have_accessible_name(_label(name))
        fields[name] = field
    if fields.keys() != case["draft"].keys():
        raise ValueError
    return form, fields, button


def _table(page, case):
    (table,) = page.locator("section[data-hug-table]").all()
    columns = (table.get_attribute("data-hug-columns") or "").split()
    if (
        columns != case["expect"]["columns"]
        or table.get_attribute("data-hug-table") != case["expect"]["table"]
        or case["submit"] not in (table.get_attribute("data-refresh-on") or "").split()
        or table.locator("[data-failed]").count()
        or not table.is_visible()
    ):
        raise ValueError
    # Empty tables advertise their projection but have no header until a row arrives.
    if table.locator("table").count():
        headers = table.get_by_role("columnheader").all_text_contents()
        if headers != [_label(name) for name in columns]:
            raise ValueError
    return table, columns


def _exercise(page, case, expect):
    expected = case["expect"]
    _table(page, case)
    _, fields, button = _controls(page, case, expect)
    for name, field in fields.items():
        value = case["draft"][name]
        if type(value) is bool:
            field.set_checked(value)
        else:
            field.fill(value)
            if field.input_value() != value:
                return False
    button.click()
    form, fields, _ = _controls(page, case, expect)
    expect(form.locator("[data-success]")).to_be_visible()
    expect(fields[expected["focus"]]).to_be_focused(timeout=1000)
    table, columns = _table(page, case)
    rows = [
        dict(zip(columns, row.get_by_role("cell").all_text_contents(), strict=True))
        for row in table.locator("tbody > tr").all()
    ]
    return check(
        {
            "fields": {
                name: field.is_checked()
                if type(case["draft"][name]) is bool
                else field.input_value()
                for name, field in fields.items()
            },
            "focus": form.locator(":focus").get_attribute("name"),
            "table": table.get_attribute("data-hug-table"),
            "columns": columns,
            "rows": rows,
        },
        expected,
    )


def run(request, case) -> bool:
    """Intercept all navigation, including the one authorized redirect read."""
    from playwright.sync_api import Error, expect, sync_playwright

    methods = []

    def respond(route):
        req = route.request
        method = req.method
        if (
            req.url != _ORIGIN
            or not req.is_navigation_request()
            or req.frame != page.main_frame
            or methods + [method] not in (["GET"], ["GET", "POST"])
            or (method == "POST" and not req.post_data)
        ):
            methods.append("blocked")
            route.abort()
            return
        methods.append(method)
        status, html = request(req.post_data)
        if method == "POST":
            if status != 303:
                route.abort()
                return
            # A browser redirect can bypass Playwright interception. Read the
            # same route directly, never follow a supplied Location.
            methods.append("GET")
            status, html = request(None)
        if status != 200:
            methods.append("failed")
            route.abort()
            return
        route.fulfill(status=status, content_type="text/html; charset=utf-8", body=html)

    try:
        with sync_playwright() as playwright, launch_browser(playwright) as browser:
            context = browser.new_context(
                offline=browser.browser_type.name != "firefox",
                java_script_enabled=False,
                service_workers="block",
            )
            context.route("**/*", respond)
            page = context.new_page()
            page.set_default_timeout(3000)
            page.goto(_ORIGIN)
            return (
                methods == ["GET"]
                and _exercise(page, case, expect)
                and methods == ["GET", "POST", "GET"]
            )
    except (AssertionError, Error, ValueError):
        # Browser diagnostics may include form inputs and rendered data.
        return False
