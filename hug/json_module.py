"""Select a JSON backend without modifying the process-wide ujson module."""

import json
from json import dumps as _stdlib_dumps
import os

HUG_USE_UJSON = os.environ.get("HUG_USE_UJSON", "1").strip().lower() not in (
    "",
    "0",
    "false",
    "no",
    "off",
)
if HUG_USE_UJSON:
    try:
        import ujson
    except ImportError:
        pass
    else:

        class _JSON:
            loads = staticmethod(ujson.loads)
            load = staticmethod(ujson.load)
            dump = staticmethod(ujson.dump)

            @staticmethod
            def dumps(value, **kwargs):
                # ujson encodes Decimal as a float before calling a custom converter.
                if "default" in kwargs:
                    return _stdlib_dumps(value, **kwargs)
                kwargs.setdefault("escape_forward_slashes", False)
                return ujson.dumps(value, **kwargs)

        if int(ujson.__version__.split(".")[0]) >= 5:
            json = _JSON
