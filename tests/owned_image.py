"""Shared installed-image fixture for Studio protocol and graphical checks."""

from hug._workspace import Workspace


def generate():
    workspace = Workspace()

    def request(op, **fields):
        response = workspace.request(dict(op=op, **fields))
        assert response["ok"], response
        return response

    try:
        image = request(
            "call",
            module="PIL.Image",
            name="new",
            args=["RGB", [640, 480], "royalblue"],
            approval="once",
        )["result"]
        resized = request(
            "invoke",
            token=image["token"],
            name="resize",
            args=[[160, 120]],
            approval="once",
        )["result"]
        options = request("function_options")["options"]
        (width,) = [
            i["id"]
            for i in options["inputs"]
            if i["label"] == f"{resized['label']} · argument 1[0]"
        ]
        spec = {
            "name": "resize_sample",
            "result": resized["label"],
            "projection": "image",
            "parameters": {width: "width"},
            "revision": options["revision"],
        }
        draft = request("function_preview", **spec)
        request("save_function", **spec, digest=draft["digest"], filename="app.py")
    finally:
        workspace.close()
