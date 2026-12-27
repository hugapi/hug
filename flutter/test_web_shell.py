"""Private Flutter shell checks for the isolated TLS proxy rehearsal."""

import json
from urllib.parse import urlsplit

from playwright.sync_api import Error, expect


def readiness(driver, profile, chromium, pin, base, trial):
    """Chromium suppresses installation for incognito contexts. Use tmpfs here."""
    with driver.chromium.launch_persistent_context(
        user_data_dir=profile,
        executable_path=chromium,
        args=["--ignore-certificate-errors-spki-list=" + pin, "--no-proxy-server"],
        extra_http_headers={"X-Hug-Trial": trial},
    ) as context:
        page = context.new_page()
        page.goto(base + "install/")
        expect(page.locator("section")).to_be_visible()
        cdp = context.new_cdp_session(page)
        errors = cdp.send("Page.getInstallabilityErrors")["installabilityErrors"]
        print(
            "Chrome installability errors", [e["errorId"] for e in errors], flush=True
        )
        assert not errors
        context.set_offline(True)
        try:
            page.reload(timeout=5000)
        except Error as exc:
            assert "ERR_INTERNET_DISCONNECTED" in str(exc)
        else:
            raise AssertionError("A cold launch requires the server.")


def exercise(browser, base, worker_port, trial, launch, code):
    assert base.startswith("https://127.0.0.1:")
    context = browser.new_context(
        viewport={"width": 320, "height": 812},
        extra_http_headers={"X-Hug-Trial": trial},
    )
    page = context.new_page()
    page.set_default_timeout(7000)
    page.goto(f"http://127.0.0.1:{worker_port}/install/")
    expect(page.locator("link[rel=manifest]")).to_have_count(0)
    expect(page.locator("section")).to_be_hidden()
    page.close()

    page = context.new_page()
    page.set_default_timeout(7000)
    cdp = context.new_cdp_session(page)
    posts = []
    requests = []
    responses = []

    def record(request):
        requests.append(request.url)
        if request.method == "POST":
            posts.append(request.post_data_json["action"])

    def private(*, direct=False):
        assert launch not in page.url and code not in page.url
        history = cdp.send("Page.getNavigationHistory")
        # A typed direct URL can survive in Chromium's internal userTypedURL.
        # The install route never navigates to a private URL in the first place.
        assert code not in str(history)
        assert all(launch not in entry["url"] for entry in history["entries"])
        if not direct:
            assert launch not in str(history)
        assert not context.cookies()
        assert page.evaluate("""async () =>
            localStorage.length === 0 && sessionStorage.length === 0 &&
            !document.cookie && !(await indexedDB.databases()).length &&
            !(await caches.keys()).length &&
            !(await navigator.serviceWorker.getRegistrations()).length
        """)
        assert all(
            url.startswith(base) and launch not in url and code not in url
            for url in requests
        )
        assert all(
            response.headers.get("cache-control") == "no-store"
            for response in responses
            if response.url.startswith(base)
        )

    page.on("request", record)
    page.on("response", responses.append)
    shell = base + "install/"
    page.goto(shell)
    expect(page.locator("section")).to_be_visible()
    manifest = cdp.send("Page.getAppManifest")
    assert not manifest["errors"], manifest["errors"]
    data = json.loads(manifest["data"])
    for key in ("id", "start_url", "scope"):
        assert data[key] == "/install/"
    assert data["display"] == "standalone"
    assert launch not in manifest["data"] and code not in manifest["data"]
    assert await_icons(page, data["icons"]) == [192, 512]
    private()
    field = page.locator("#link")
    for invalid in (
        base + "?token=" + launch,
        "https://unrelated.invalid/#" + launch,
        base + "#" + launch[:-1],
    ):
        field.fill(invalid)
        field.press("Enter")
        expect(field).to_have_value("")
        expect(page.get_by_role("status")).to_contain_text("full private link")
    assert posts == []
    stale = ("0" if launch[0] != "0" else "1") + launch[1:]
    field.fill(base + "#" + stale)
    field.press("Enter")
    expect(page.get_by_text("Reload this shortcut", exact=False)).to_be_attached()
    assert posts == ["open"]
    assert stale not in str(cdp.send("Page.getNavigationHistory"))
    page.reload()
    expect(field).to_have_value("")
    posts.clear()
    field.fill(base + "#" + launch)
    page.get_by_role("button", name="Continue to sign in").click()
    password = page.locator("input[type=password]")
    expect(password).to_be_focused()
    assert posts == ["open"]
    assert urlsplit(page.url).path == "/install/"
    private()
    page.evaluate(
        "() => new Promise(done => requestAnimationFrame(() => requestAnimationFrame(done)))"
    )
    page.keyboard.type(code, delay=25)
    page.get_by_role("button", name="Sign in").dispatch_event("click")
    expect(page.get_by_text("Signed in as Kim", exact=False)).to_be_attached()
    assert posts == ["open", "sign_in", "read"]
    private()
    page.reload()
    expect(field).to_be_visible()
    expect(field).to_have_value("")
    expect(page.get_by_role("heading", name="Team workshop")).to_have_count(0)
    assert posts.count("open") == 1 and posts.count("sign_in") == 1
    private()
    page.goto(base + "#" + launch)
    expect(password).to_be_focused()
    assert posts.count("open") == 2
    private(direct=True)
    context.close()
    print("Verified the private HTTPS manifest, local icons and fresh sign-in.")


def await_icons(page, icons):
    return page.evaluate(
        """async icons => Promise.all(icons.map(async icon => {
      const image = new Image();
      image.src = '/install/' + icon.src;
      await image.decode();
      return image.naturalHeight === image.naturalWidth ? image.naturalWidth : 0;
    }))""",
        icons,
    )
