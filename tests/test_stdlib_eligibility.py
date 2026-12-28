"""The stdlib explorer authorizes exact operations, independently of stubs."""

import subprocess
import sys
import unittest

from hug import _eligibility


class EligibilityTests(unittest.TestCase):
    def test_isolated_worker_can_load_policy(self):
        command = (
            "import runpy, sys; "
            "allowed = runpy.run_path(sys.argv[1])['permitted']; "
            "assert allowed('math', 'sqrt') and not allowed('os', 'system')"
        )
        subprocess.run(
            [sys.executable, "-I", "-S", "-B", "-c", command, _eligibility.__file__],
            check=True,
        )

    def test_review_is_for_the_exact_path(self):
        for module, symbol in (
            ("math", "sqrt"),
            ("datetime", "date"),
            ("datetime", "date.isoformat"),
            ("collections", "Counter.most_common"),
            ("pathlib", "PurePath.parts"),
            ("itertools", "chain.from_iterable"),
            ("builtins", "str.casefold"),
            ("os", "fsencode"),
            ("posixpath", "normpath"),
            ("socket", "inet_ntoa"),
            ("xml.sax.saxutils", "escape"),
            ("tarfile", "TarInfo.isdir"),
            ("io", "StringIO.getvalue"),
            ("urllib.robotparser", "RobotFileParser.can_fetch"),
        ):
            with self.subTest(module=module, symbol=symbol):
                self.assertTrue(_eligibility.permitted(module, symbol))
                self.assertFalse(_eligibility.permitted(module, symbol + ".other"))
                self.assertFalse(_eligibility.permitted("other." + module, symbol))

    def test_unreviewed_effects_and_traversal_are_denied(self):
        for module, symbol in (
            ("math", "future_public_export"),
            ("collections", "Counter.future_public_member"),
            ("math", "__loader__"),
            ("math", "sqrt.__call__"),
            ("math", "sqrt "),
            ("math", ["sqrt"]),
            (None, "sqrt"),
            ("builtins", "open"),
            ("builtins", "eval"),
            ("builtins", "exec"),
            ("builtins", "getattr"),
            ("builtins", "str.format"),
            ("operator", "call"),
            ("operator", "attrgetter"),
            ("io", "FileIO.read"),
            ("os", "getenv"),
            ("os", "system"),
            ("os", "remove"),
            ("posixpath", "exists"),
            ("pathlib", "Path.read_text"),
            ("pathlib", "Path.write_text"),
            ("array", "array.tofile"),
            ("array", "array.buffer_info"),
            ("traceback", "format_list"),
            ("subprocess", "run"),
            ("socket", "gethostbyname"),
            ("urllib.request", "urlopen"),
            ("urllib.robotparser", "RobotFileParser.read"),
            ("tarfile", "TarFile.extractall"),
            ("pickle", "loads"),
            ("doctest", "testmod"),
            ("logging", "basicConfig"),
            ("threading", "Thread.start"),
        ):
            with self.subTest(module=module, symbol=symbol):
                self.assertFalse(_eligibility.permitted(module, symbol))

    def test_ambient_defaults_and_discarded_mutations_stay_browse_only(self):
        for module, name in (
            ("argparse", "ArgumentParser.format_usage"),
            ("argparse", "ArgumentParser.format_help"),
            ("datetime", "date.today"),
            ("datetime", "datetime.timestamp"),
            ("datetime", "datetime.astimezone"),
            ("time", "localtime"),
            ("email.utils", "formatdate"),
            ("email.utils", "mktime_tz"),
            ("heapq", "heapify"),
            ("collections", "Counter.update"),
            ("operator", "setitem"),
            ("decimal", "Context.canonical"),
            ("decimal", "Context.is_canonical"),
        ):
            with self.subTest(name=name):
                self.assertFalse(_eligibility.permitted(module, name))
        self.assertTrue(_eligibility.permitted("decimal", "Decimal.canonical"))
