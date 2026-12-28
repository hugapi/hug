"""Expose only the named in-process test fixtures to the workspace catalog."""

import sys
import unittest
from unittest.mock import patch

from hug import _installed, _stdlib


def fixtures(module, *names):
    describe = _installed.describe

    def lookup(target, **kwargs):
        if target != module:
            return describe(target, **kwargs)
        return {
            "origin": sys.modules[module].__file__,
            "symbols": [_stdlib._symbol(name, "function", "fixture") for name in names],
        }

    unittest.enterModuleContext(patch.object(_installed, "describe", lookup))
