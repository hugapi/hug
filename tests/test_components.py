"""Composition validates stable keys and links without reading or submitting."""

import unittest
from dataclasses import FrozenInstanceError, dataclass
from typing import Annotated

from hug._components import flatten
from hug._projection import compile_result

import hug


def create_post(
    email: Annotated[str, hug.Email()],
    text: Annotated[str, hug.NonEmpty(), hug.TextArea(rows=5)],
    _owner="private",
):
    raise AssertionError("a declaration invoked an action")


def recent_posts(cursor=None, limit=20):
    raise AssertionError("a declaration invoked a reader")


class ComponentTests(unittest.TestCase):
    def test_peer_notices_need_a_link_and_a_named_audience_without_polling(self):
        writer = hug.form(create_post)
        for audience in ("", "a" * 65, "team page", "é", True):
            with self.assertRaises(ValueError):
                hug.table(
                    recent_posts, notify_peers=audience, refresh_on=writer.success
                )
        with self.assertRaises(ValueError):
            hug.table(recent_posts, notify_peers="shared")
        with self.assertRaises(ValueError):
            hug.table(
                recent_posts,
                notify_peers="shared",
                refresh_on=writer.success,
                refresh_every=60,
            )
        chosen = hug.table(
            recent_posts, notify_peers="team-1", invalidate_on=writer.success
        )
        self.assertNotIn("team-1", repr(chosen))
        flatten(hug.column(writer, chosen))

    def test_multiple_writers_belong_to_this_page(self):
        a = hug.form(create_post, key="a")
        b = hug.form(create_post, key="b")
        feed = hug.table(recent_posts, refresh_on=(a.success, b.success))
        flatten(hug.column(a, b, feed))
        with self.assertRaisesRegex(ValueError, "outside"):
            flatten(hug.column(a, feed))
        for triggers in ((), (None,), (a.success, a.success), (a, b)):
            with self.assertRaises((TypeError, ValueError)):
                hug.table(recent_posts, refresh_on=triggers)

    def test_describe_a_board_without_invocation(self):
        clear = ["text"]
        columns = ["created", "text"]
        composer = hug.form(
            create_post, clear_on_success=clear, focus_on_success="text"
        )
        feed = hug.table(
            recent_posts, columns=columns, refresh_on=composer.success, refresh_every=30
        )
        clear.clear()
        columns.clear()
        self.assertEqual(composer.clear_on_success, ("text",))
        self.assertEqual(feed.columns, ("created", "text"))
        self.assertEqual(feed.page_size, 20)
        self.assertIs(feed.refresh_on, composer.success)
        self.assertIs(feed.reader, recent_posts)
        self.assertIs(composer.function, create_post)
        tree = hug.column(
            hug.heading("Posts"), hug.row(composer, feed), hug.text("<hi>")
        )
        self.assertEqual(
            flatten(tree),
            (
                "column",
                [
                    ("heading", "Posts", 1),
                    (
                        "row",
                        [
                            ("form", "create_post", composer),
                            ("table", "recent_posts", feed),
                        ],
                    ),
                    ("text", "<hi>"),
                ],
            ),
        )

    def test_heading_levels_and_explicit_action_intent(self):
        for level in range(1, 7):
            self.assertEqual(
                flatten(hug.heading("Board", level=level)), ("heading", "Board", level)
            )
        for level in (0, 7, True, 2.0, "2"):
            with self.assertRaises(ValueError):
                hug.heading("Board", level=level)
        with self.assertRaisesRegex(ValueError, "button"):
            hug.form(create_post, destructive=True)
        for invalid in (1, 0, None, "yes"):
            with self.assertRaisesRegex(TypeError, "destructive"):
                hug.form(create_post, button="Remove post", destructive=invalid)
        self.assertFalse(hug.form(create_post, button="Remove post").destructive)

    def test_identity_is_local_and_independent_of_placement(self):
        first = hug.form(create_post, key="first", button="First")
        second = hug.form(create_post, key="second", button="Second")
        history = hug.table(recent_posts, invalidate_on=first.success)
        self.assertIsNot(first.success, second.success)
        for tree in (
            hug.column(first, second, history, key="board"),
            hug.row(history, second, "Explanation", first, key="board"),
        ):
            children = flatten(tree)[1]
            keys = {child[1]: child[2] for child in children if len(child) == 3}
            self.assertEqual(
                keys,
                {
                    "board.first": first,
                    "board.second": second,
                    "board.recent_posts": history,
                },
            )
            self.assertIs(
                keys["board.recent_posts"].invalidate_on, keys["board.first"].success
            )

    def test_invalid_keys_and_repeated_actions(self):
        for key in ("", "a.b", "x/y", "x y", 3):
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, "key"):
                flatten(hug.form(create_post, key=key))
        for children in [
            (hug.form(create_post), hug.form(create_post)),
            (hug.form(create_post), hug.form(create_post, key="again")),
            (hug.table(recent_posts, key="same"), hug.form(create_post, key="same")),
            (hug.row(key="same"), hug.column(key="same")),
        ]:
            with (
                self.subTest(children=children),
                self.assertRaisesRegex(ValueError, "key"),
            ):
                flatten(hug.column(*children))
        with self.assertRaises(TypeError):
            flatten(hug.column(object()))

    def test_only_success_of_an_instance_on_the_page_can_schedule_reads(self):
        form = hug.form(create_post)
        unrelated = hug.form(create_post)
        feed = hug.table(recent_posts, refresh_on=unrelated.success)
        with self.assertRaisesRegex(ValueError, "outside"):
            flatten(hug.column(form, feed))
        with self.assertRaisesRegex(ValueError, "separate form"):
            flatten(hug.column(hug.row(form, key="one"), hug.row(form, key="two")))
        with self.assertRaisesRegex(TypeError, "success"):
            hug.table(recent_posts, refresh_on=create_post)
        with self.assertRaisesRegex(ValueError, "invalidate"):
            hug.table(recent_posts, refresh_on=form.success, invalidate_on=form.success)

    def test_field_names_and_table_limits(self):
        self.assertEqual(hug.table(recent_posts, columns=[]).columns, ())
        self.assertIsNone(hug.table(recent_posts).columns)
        self.assertIsNone(hug.table(recent_posts).refresh_every)
        for fields in (["text", "text"], ["_owner"], [""], "text"):
            with self.subTest(fields=fields):
                with self.assertRaises((TypeError, ValueError)):
                    hug.table(recent_posts, columns=fields)
                with self.assertRaises((TypeError, ValueError)):
                    hug.form(create_post, clear_on_success=fields)
        for options in [
            {"clear_on_success": ["message"]},
            {"focus_on_success": "message"},
        ]:
            with self.assertRaisesRegex(ValueError, "email, text") as exc:
                hug.form(create_post, **options)
            self.assertNotIn("_owner", str(exc.exception))
        for value in [0, -1, True, 0.5]:
            with self.assertRaises(ValueError):
                hug.table(recent_posts, page_size=value)
            with self.assertRaises(ValueError):
                hug.table(recent_posts, refresh_every=value)
            with self.assertRaises(ValueError):
                hug.TextArea(rows=value)
        self.assertEqual(hug.table(recent_posts, page_size=100).page_size, 100)
        with self.assertRaises(ValueError):
            hug.table(recent_posts, page_size=101)

    def test_table_limits_fit_the_native_page(self):
        for rows, seconds in [(1, 1), (100, 2**32 - 1), (20, None)]:
            table = hug.table(recent_posts, page_size=rows, refresh_every=seconds)
            self.assertEqual((table.page_size, table.refresh_every), (rows, seconds))
        for seconds in (2**32, 2**64, 10**100):
            with self.assertRaisesRegex(
                ValueError, "1 to 4_294_967_295 seconds or None"
            ):
                hug.table(recent_posts, refresh_every=seconds)

    def test_page_is_a_bounded_snapshot(self):
        items = ["first"]
        page = hug.Page(items, next_cursor="2")
        items.clear()
        self.assertEqual(page.items, ("first",))
        self.assertEqual(page.next_cursor, "2")
        with self.assertRaises(FrozenInstanceError):
            page.next_cursor = "3"
        iterator = iter(["untouched"])
        with self.assertRaises(TypeError):
            hug.Page(iterator)
        self.assertEqual(next(iterator), "untouched")
        for bad in ("", 1):
            with self.assertRaises(ValueError):
                hug.Page([], next_cursor=bad)

    def test_page_projection_honors_declared_row_fields(self):
        @dataclass
        class Message:
            text: str
            _email: str

        @dataclass
        class InternalMessage(Message):
            moderator_note: str

        page = hug.Page(
            [InternalMessage("hello", "hidden@example.invalid", "private note")],
            next_cursor="4",
        )
        project = compile_result(hug.Page[Message])
        self.assertEqual(
            project(page), {"items": [{"text": "hello"}], "next_cursor": "4"}
        )


if __name__ == "__main__":
    unittest.main()


@dataclass
class Draft:
    text: str
    _owner: str = "private"


def save(draft: Draft):
    raise AssertionError("declaring a nested input invoked the action")


class RecordFieldPaths(unittest.TestCase):
    def test_reject_invalid_segments_without_loading_types(self):
        for path in (
            "draft._owner",
            "draft..text",
            "draft.",
            "other.text",
            "draft.x-y",
        ):
            with self.subTest(path=path), self.assertRaises(ValueError):
                hug.form(save, focus_on_success=path)

    def test_only_public_leaf_controls_are_targets(self):
        from hug._pages import describe
        from hug._worker import _handler

        for path in ("draft", "draft.missing"):
            with self.subTest(path=path):
                form = hug.form(save, clear_on_success=[path])
                build = describe(lambda form=form: form, None, _handler)
                with self.assertRaisesRegex(ValueError, "draft.text") as exc:
                    build()
                self.assertNotIn("_owner", str(exc.exception))
