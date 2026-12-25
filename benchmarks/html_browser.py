"""Untimed keyboard check for either protected board on a disposable database."""

import re
import secrets

from playwright.async_api import Error, async_playwright, expect


async def check(origin: str, authorization: str) -> None:
    """Use the same member in two cookie jars. Commit exactly one example post."""
    if not re.fullmatch(r"http://127\.0\.0\.1:[0-9]+/", origin):
        raise ValueError("Browser preflight requires a loopback origin.")

    async def local(route):
        if route.request.url.startswith(origin):
            await route.continue_()
        else:
            await route.abort()

    suffix = secrets.token_hex(8)
    address = "keyboard@example.org"
    message = f"<b>Board & {suffix}</b>"
    stage = "Chromium launch"
    try:
        async with async_playwright() as playwright:
            browser = await playwright.chromium.launch()

            async def open_board():
                page = await browser.new_page(
                    java_script_enabled=False,
                    service_workers="block",
                    extra_http_headers={"Authorization": authorization},
                )
                await page.route("**/*", local)
                await page.goto(origin)
                await expect(
                    page.get_by_role("heading", name="Post board")
                ).to_be_visible()
                return page

            stage = "first form"
            page = await open_board()
            email = page.get_by_label("Email")
            text = page.get_by_label("Text")
            button = page.get_by_role("button", name="Create Post")
            summary = page.get_by_role("region", name="Check your submission")
            keys = page.keyboard

            async def submit(status):
                await keys.press("Tab")
                await expect(button).to_be_focused()
                async with page.expect_response(
                    lambda r: r.request.method == "POST"
                ) as sent:
                    await keys.press("Enter")
                if (await sent.value).status != status:
                    raise RuntimeError

            stage = "keyboard validation"
            await keys.press("Tab")
            await expect(email).to_be_focused()
            await keys.type("invalid")
            await keys.press("Tab")
            await expect(text).to_be_focused()
            await keys.type("  ")
            await submit(400)
            await expect(summary).to_be_focused()
            await expect(summary.get_by_role("link")).to_have_count(2)
            for field in (email, text):
                await expect(field).to_have_attribute("aria-invalid", "true")

            stage = "error link and correction"
            await keys.press("Tab")
            await keys.press("Enter")
            await expect(email).to_be_focused()
            await keys.press("ControlOrMeta+a")
            await keys.type(address)
            await keys.press("Tab")
            await expect(text).to_be_focused()
            await keys.press("ControlOrMeta+a")
            await keys.type(message)
            await submit(303)

            stage = "redirect and form reset"
            await expect(page.locator("[data-success]")).to_be_visible()
            await expect(email).to_have_value(address)
            await expect(text).to_have_value("")
            await expect(text).to_be_focused()
            await expect(summary).to_have_count(0)
            await expect(page.locator('[aria-invalid="true"]')).to_have_count(0)

            stage = "independent session"
            other = await open_board()
            for view in (page, other):
                table = view.get_by_role("table")
                await expect(
                    table.get_by_role("cell", name=message, exact=True)
                ).to_have_count(1)
                await expect(table).not_to_contain_text(address)
            await expect(other.get_by_label("Email")).to_have_value("")
            await expect(other.locator("[data-success]")).to_have_count(0)
            if address in await other.content():
                raise RuntimeError
            await browser.close()
    except (AssertionError, Error, RuntimeError):
        # Playwright errors may include DOM snapshots and request details.
        raise RuntimeError(f"Board browser preflight failed during {stage}.") from None
