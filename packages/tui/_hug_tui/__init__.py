"""Show functions and pages in a terminal. Reach this through `import hug`."""

import os  # Python has it loaded already.

# Holds hug.ui, hug.tui and their parts, which the core finds here.
# It comes first, because hug asks for it while it loads.
FOLDER = os.path.join(os.path.dirname(__file__), "public")

import hug

hug._match("3.0.0a3")
