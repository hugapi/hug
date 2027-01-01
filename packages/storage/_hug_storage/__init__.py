"""Keep records. Applications reach this through `import hug`, as hug.store."""

import os  # Python has it loaded already.

# Holds hug.store and its parts, which the core finds here.
# It comes first, because hug asks for it while it loads.
FOLDER = os.path.join(os.path.dirname(__file__), "public")

import hug

hug._match("3.0.0a3")
