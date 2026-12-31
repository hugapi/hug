"""A local checklist for a shared kitchen computer. Run hug ui app.py."""

from dataclasses import dataclass
from pathlib import Path

import hug
from hug import store, ui


@dataclass
class Chore:
    task: str
    done: bool = False


db = store.sqlite(Path(__file__).with_name("chores.sqlite3"))
chores = db.collection("chores", Chore)


def add_chore(task: str):
    task = task.strip()
    if not task or len(task) > 80:
        raise hug.InputError("task", "Enter a chore of 1 to 80 characters.")
    chores.add(Chore(task))


def mark(entry, revision, *, checked):
    try:
        chores.update(entry, revision, done=checked)
    except store.Conflict:
        raise hug.InputError(
            "task", "Someone edited this chore. Review the new list."
        ) from None


def item(row):
    return ui.checkbox(
        row.record.task,
        row.record.done,
        mark,
        row.id,
        row.revision,
        key=f"chore-{row.id}",
        style=ui.Style(
            background="#dcf4e4" if row.record.done else "#ffffff",
            color="#183c34",
            radius=14,
            size=17,
        ),
    )


@ui.page("/", state=dict, fallback="Open the household board with hug ui app.py.")
def board(_):
    rows = chores.snapshots(limit=50).items
    left = sum(not row.record.done for row in rows)
    return ui.column(
        ui.display(
            "Around the house", style=ui.Style(size=28, bold=True, color="#183c34")
        ),
        ui.display(
            f"{left} left among the latest {len(rows)}"
            if rows
            else "What needs doing?",
            style=ui.Style(size=16, color="#425d56"),
        ),
        hug.form(
            add_chore,
            button="Add chore",
            clear_on_success=["task"],
            focus_on_success="task",
        ),
        *(item(row) for row in rows),
        ui.button("Refresh", lambda: None, key="refresh"),
        style=ui.Style(width=500, padding=18, gap=10, radius=24, background="#f0f4ef"),
    )
