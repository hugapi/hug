"""Read-only project inspection. No queue, worker or application import."""

import json

import hug
from hug.extensions import project_plan


@hug.mcp()
def task_plan(name: str) -> str:
    """Review a named task plan without submitting work.

    Supply a project call name without the leading @. The dependency order,
    public function names and argument counts come from pyproject.toml.
    Argument values, job data and handler code are never returned.
    """
    return json.dumps([call.preview() for call in project_plan("task", name)])
