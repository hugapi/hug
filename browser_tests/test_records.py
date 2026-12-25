"""Nested input records preserve distinct labels, drafts and keyboard targets."""

import tempfile
import unittest
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

from hug._browser_fixture import launch_browser

if __package__:
    from .test_shipping import ui_server
else:
    from test_shipping import ui_server


SHIPPING = """
from dataclasses import dataclass
from pathlib import Path

@dataclass
class Address:
    city: str
    zone: int
    _internal: str = "private-canary"

    def __post_init__(self):
        with Path("constructed").open("a") as log:
            log.write("!")

@dataclass
class Parcel:
    pickup: Address
    delivery: Address
    tags: list[str]
    weight: float
    note: str | None = None

def calculate_shipping(parcel: Parcel):
    return f"{parcel.pickup.city} to {parcel.delivery.city}, {parcel.delivery.zone}, {parcel.tags[0]}, {parcel.note}"
"""


class RecordForms(unittest.TestCase):
    def test_repeated_leaf_names_errors_and_keyboard_navigation(self):
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (folder / "file.py").write_text(SHIPPING)
        constructed = folder / "constructed"
        url = self.enterContext(ui_server(folder))
        browser = launch_browser(self.enterContext(sync_playwright()))
        self.addCleanup(browser.close)
        page = browser.new_page(
            java_script_enabled=False, viewport={"width": 320, "height": 640}
        )
        page.goto(url)
        self.assertNotIn("private-canary", page.content())
        self.assertNotIn("_internal", page.content())
        parcel = page.get_by_role("group", name="Parcel", exact=True)
        pickup = parcel.get_by_role("group", name="Pickup")
        delivery = parcel.get_by_role("group", name="Delivery")
        origin = pickup.get_by_role("textbox", name="City")
        destination = delivery.get_by_role("textbox", name="City")
        page.keyboard.press("Tab")
        expect(origin).to_be_focused()
        origin.fill("Portland")
        pickup.get_by_label("Zone").fill("1")
        destination.fill("Seattle")
        parcel.get_by_label("Weight").fill("2")
        expect(parcel.get_by_label("Use null for Note")).to_be_checked()
        parcel.get_by_label("Tags 1", exact=True).fill("express")
        parcel.get_by_role("button", name="Add Tags").press("Enter")
        expect(parcel.get_by_label("Tags 2", exact=True)).to_be_focused()
        expect(destination).to_have_value("Seattle")
        self.assertFalse(constructed.exists())

        submit = page.get_by_role("button", name="Calculate Shipping")
        submit.click()
        summary = page.get_by_role("region", name="Check your submission")
        expect(summary).to_be_focused()
        target = summary.get_by_role("link", name="Parcel / Delivery / Zone")
        target.press("Enter")
        zone = delivery.get_by_label("Zone")
        expect(zone).to_be_focused()
        expect(zone).to_have_attribute("aria-invalid", "true")
        expect(zone).to_have_accessible_description("Zone must be an integer.")
        expect(pickup.get_by_label("Zone")).to_have_value("1")
        self.assertFalse(constructed.exists())
        self.assertTrue(
            page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        )
        zone.fill("2")
        submit.click()
        expect(page.get_by_role("region", name="Result")).to_contain_text(
            "Portland to Seattle, 2, express, None"
        )
        self.assertEqual(constructed.read_text(), "!!")
