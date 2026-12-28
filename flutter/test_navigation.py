"""Run through the actual local bridge with an installed matching core."""

import runpy
import unittest
from pathlib import Path

bridge = runpy.run_path(str(Path(__file__).with_name("test_runtime.py")))
OPEN = bridge["OPEN"]
APP = """
import hug
from pathlib import Path

hug.site(navigation=[("Home","/"),("Next","/next"),("Private","/private")],
         accent="#245c90", spacing="compact",font="serif-headings")

def save(value: str):
    Path("calls").touch()
    return value

def member(request):
    Path("auth").touch()
    if request.authorization != "Member":
        raise PermissionError
    return "member"

@hug.page("/next")
def next_page():
    with Path("visits").open("a") as stream:
        stream.write("x")
    return hug.column(hug.heading("Details"), hug.link("Home","/"))

@hug.page("/private",provide={"_actor":member})
def private(*, _actor:str):
    return hug.column(hug.heading("Members"),hug.link("Public","/"),hug.link("Next",next_page))

@hug.page("/broken")
def broken():
    raise RuntimeError("private-canary")

@hug.page("/hidden")
def hidden():
    Path("hidden").touch()
    return hug.text("Never")

@hug.page("/")
def start():
    return hug.column(hug.form(save), hug.link("View",next_page),
                      hug.link("Member","/private"),hug.link("Broken","/broken"))
"""


class PageNavigation(unittest.TestCase):
    start = bridge["InstalledBridge"].start
    stop = bridge["InstalledBridge"].stop
    send = bridge["InstalledBridge"].send

    def setUp(self):
        bridge["InstalledBridge"].setUp(self)
        self.source.write_text(APP)

    def test_keyed_table_uses_raw_names_without_changing_reads(self):
        self.source.write_text("""import hug
from pathlib import Path

def activities(cursor=None, limit=5):
    Path("calls").touch()
    return hug.Page([{"entry_name": "Sketch", "author": "Kim"}])

@hug.page("/")
def home():
    return hug.table(activities, columns=["entry_name", "author"])
""")
        (
            self.root / "hug.layout.toml"
        ).write_text("""[appearance."file.py:home/activities"]
version = 1
rules = {}
columns = ["entry_name", "author"]
result = { wide = { kind = "table" }, narrow = { kind = "cards", title = "entry_name" } }
""")
        self.start("file.py")
        table = self.send(OPEN)["root"]
        self.assertEqual(table["id"], "activities")
        self.assertEqual(table["columns"], ["Entry Name", "Author"])
        self.assertEqual(table["field_names"], ["entry_name", "author"])
        self.assertEqual(table["presentation"]["narrow"]["kind"], "cards")
        self.assertNotIn("automatic", table)
        self.assertFalse(self.calls.exists())
        self.assertEqual(
            self.send({"action": "read", "id": "activities"})["rows"],
            [["Sketch", "Kim"]],
        )
        self.assertTrue(self.calls.exists())

    def test_shipping_site_returns_to_a_working_quote(self):
        shipping = Path(__file__).resolve().parents[1] / "examples/shipping"
        for filename in ("app.py", "file.py"):
            (self.root / filename).write_bytes((shipping / filename).read_bytes())
        self.start("app.py")
        opened = self.send(OPEN)
        details = self.send(
            {
                "action": "navigate",
                "path": "/packing",
                "view": opened["navigation"]["view"],
            }
        )
        self.assertEqual(details["root"]["children"][0]["text"], "Packing guide")
        back = self.send({"action": "back", "view": details["navigation"]["view"]})
        reply = self.send(
            {
                "action": "submit",
                "view": back["navigation"]["view"],
                "id": back["root"]["children"][2]["id"],
                "values": {"weight": "10", "international": True},
            }
        )
        self.assertEqual(reply, {"result": "45.0"})

    def test_menu_inline_and_back_are_scoped_to_the_current_page(self):
        self.start("file.py")
        opened = self.send(OPEN)
        nav = opened["navigation"]
        self.assertEqual(nav["theme"]["accent"], "#245c90")
        self.assertEqual([x.get("path") for x in nav["menu"]], ["/", "/next", None])
        form, link, private, _ = opened["root"]["children"]
        self.assertNotIn("path", private)
        self.assertEqual(link["path"], "/next")
        self.assertFalse((self.root / "visits").exists())
        submit = {
            "action": "submit",
            "id": form["id"],
            "values": {"value": "done"},
            "view": nav["view"],
        }

        def visit(path, **extra):
            return self.send(
                {"action": "navigate", "view": nav["view"], "path": path, **extra}
            )

        for path in ("/hidden", "/private", "https://example.com", "/broken"):
            result = visit(path)
            self.assertIn("error", result)
            self.assertNotIn("private-canary", str(result))
        self.assertIn("error", visit("/next", access="Member"))
        self.assertFalse((self.root / "hidden").exists())
        self.assertFalse((self.root / "auth").exists())
        page = visit("/next")["navigation"]
        self.assertTrue(page["back"])
        self.assertIn("error", self.send(submit))
        back = self.send({"action": "back", "view": page["view"]})["navigation"]
        self.assertFalse(back["back"])
        self.assertNotEqual(nav["view"], back["view"])
        self.assertIn("error", self.send(submit))
        self.assertFalse(self.calls.exists())
        self.assertEqual(
            self.send({**submit, "view": back["view"]}), {"result": "done"}
        )
        nav = back
        visit("/next")
        self.assertEqual((self.root / "visits").read_text(), "x")

    def test_signed_in_page_cannot_forward_its_authorization(self):
        self.command.extend(["--page", "/private", "--sign-in"])
        self.start("file.py")
        self.assertEqual(self.send(OPEN), {"sign_in": "/private"})
        signed = self.send({"action": "sign_in", "authorization": "Member"})
        self.assertNotIn("navigation", signed)
        _, home, details = signed["root"]["children"]
        self.assertNotIn("path", home)
        self.assertNotIn("path", details)
        self.assertTrue(
            self.send(
                {"action": "navigate", "path": "/next", "access": signed["access"]}
            )["denied"]
        )
        self.assertFalse((self.root / "visits").exists())

    def test_fixed_start_without_menu(self):
        self.source.write_text(
            APP[: APP.index("hug.site")] + APP[APP.index("def save") :]
        )
        self.command.extend(["--page", "/next"])
        self.start("file.py")
        nav = self.send(OPEN)["navigation"]
        self.assertEqual(nav["menu"], [])
        self.assertEqual(nav["route"], "/next")
        self.assertEqual(
            self.send({"action": "navigate", "view": nav["view"], "path": "/"})[
                "navigation"
            ]["route"],
            "/",
        )


if __name__ == "__main__":
    unittest.main()
