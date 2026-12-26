"""Send the exact, exercised web sources to native_issue.py after the web case passes."""

import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_issue_desk as web


class IssueDesk(web.IssueDesk):
    def create(self):
        super().create()
        self.sources = {
            p.name: p.read_bytes().decode("utf-8") for p in (self.app, self.desk)
        }


if __name__ == "__main__":
    case = IssueDesk("test_two_reporters_two_reviewer_sessions_and_role_withdrawal")
    if not unittest.TextTestRunner().run(unittest.TestSuite([case])).wasSuccessful():
        raise SystemExit(1)
    print(json.dumps(case.sources))
