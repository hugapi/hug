"""Trusted controls for both adapters, including failure and denial paths."""

import tempfile
from pathlib import Path

from judge import HTTP, cases, run


def check():
    with tempfile.TemporaryDirectory() as folder:
        src = Path(folder) / "app.py"
        for arm in ("plain", "python"):
            program = "def total(n: int) -> int:\n    return (n + 5) // 6\n"
            cmd = ["hug", "run", "app.py", "total"]
            if arm == "python":
                program += """
import argparse
from fastapi import FastAPI,Body
app=FastAPI()
@app.post('/total')
def post(n: int = Body(...,embed=True)):
    return total(n)
if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('n',type=int)
    print(total(parser.parse_args().n))
"""
                cmd = ["python", "app.py"]
            src.write_text(program)
            assert run(src, cmd + ["7"]) == "2"
            assert run(src, ["python", "-c", HTTP, arm, "6", "7"]) == "1\n2"
        src.write_text(
            "import os,socket\nassert not os.path.exists('/home') and os.environ['HOME']=='/tmp'\nassert socket.if_nameindex()==[(1,'lo')]\nprint('isolated')\n"
        )
        assert run(src, ["python", "app.py"]) == "isolated"
    assert cases("museum", 9)[12] == 55 and cases("museum", 10)[12] == 58
    assert cases("storage", 9)[60] == 9 and cases("storage", 10)[60] == 8
    assert cases("storage", 10)[241] == -1 and cases("museum", 10)[51] == -1


if __name__ == "__main__":
    check()
