import subprocess
import sys
import unittest
from importlib.util import find_spec

from hug._objects import ObjectSession, Ref


class ObjectTests(unittest.TestCase):
    @unittest.skipUnless(find_spec("PIL"), "requires Pillow")
    def test_pillow(self):
        s = ObjectSession()
        image = s.call(
            "PIL.Image",
            "new",
            ["RGB", [40, 20], "blue"],
            {},
            approval="once",
            label="image",
        )
        self.assertIn("resize", s.members(image))
        small = s.invoke(image, "resize", [[10, 5]], {}, approval="once", label="small")
        original = s.value(image)
        mutation = s.invoke(image, "paste", [Ref(small), [5, 2]], {}, approval="once")
        self.assertIsNone(s.value(mutation))
        self.assertIs(original, s.value(image))
        self.assertIsNot(original, s.value(small))
        self.assertEqual(s.value(small).size, (10, 5))
        s.invoke(image, "putpixel", [[0, 0], (255, 0, 0)], {}, approval="once")
        s.release(small)
        self.assertNotIn(image, s.source())
        pixels = subprocess.check_output(
            [
                sys.executable,
                "-I",
                "-c",
                s.source() + "import sys; sys.stdout.buffer.write(image.tobytes())",
            ]
        )
        self.assertEqual(pixels, original.tobytes())

    def test_denial_and_lifetime(self):
        s = ObjectSession()
        with self.assertRaises(PermissionError):
            s.call("nonexistent", "create", [], {})
        result = s.call("builtins", "list", [], {}, approval="session")
        s.call("builtins", "list", [], {})
        s.revoke()
        with self.assertRaises(PermissionError):
            s.call("builtins", "list", [], {})
        s.release(result)
        with self.assertRaises(ValueError):
            s.value(result)
