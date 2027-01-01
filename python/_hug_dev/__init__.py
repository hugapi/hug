"""The files of hug-dev. Use them through hug, such as hug.store.

The core adds this folder to hug's own search path. The empty path below keeps
any module from also loading under this package's name as a second copy.
"""

import os  # Python has it loaded already. pathlib would cost 10 ms.

__version__ = "3.0.0a3"
FOLDER = os.path.dirname(__file__)
__path__ = []

# Names this package still provides in its own way. Each one moves to the shared
# core or to its interface, and then leaves this list.
REPLACES = frozenset(
    [
        "Argument",
        "Command",
        "Duration",
        "Email",
        "Group",
        "Length",
        "NonEmpty",
        "Option",
        "Range",
        "ensure",
        "example",
        "launch",
        "local",
        "not_before",
        "require",
        "required_if",
        "requires_positive",
    ]
)
