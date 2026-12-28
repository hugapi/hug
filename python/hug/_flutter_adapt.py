"""Review a single generated wrapper in the private library explorer."""

import secrets
from pathlib import Path

from . import _adapt


def _preview(current, message):
    if not current or message.get("module") != current[0]:
        raise ValueError("Select the module again before adapting it.")
    symbol = message["symbol"]
    selected = current[1].get(symbol)
    if not selected:
        raise ValueError("Select a listed callable.")
    target = f"{current[0]}.{symbol}"
    module, form = _adapt._select(
        target, construct=selected["kind"] in {"method", "property"}
    )
    if module != current[0] or form["origin"] != current[2]["origin"]:
        raise ValueError("Module origin changed. Reopen the explorer.")
    if "variant" in message:
        index = message["variant"]
        variants = form.get("variants", [])
        if type(index) is not int or not 0 <= index < len(variants):
            raise ValueError("Choose a listed overload.")
        form = {**form, **variants[index]}
        if form["reason"]:
            raise ValueError(form["reason"])
    conversion = message.get("conversion", "")
    options = {
        "": {},
        "raw": {"result": "raw"},
        "size": {"field": "size"},
        "mode": {"field": "mode"},
        "array": {"result": "array"},
        "columns": {"result": "columns"},
        "items": {"result": "items"},
        "text": {"result": "text"},
        "hex": {"byte_format": "hex"},
        "ascii": {"byte_format": "ascii"},
        "utf-8": {"byte_format": "utf-8"},
    }
    inputs = message.get("json_inputs", [])
    if conversion not in options or type(inputs) is not list:
        raise ValueError("Review the selected conversions.")
    source = _adapt._render(
        module,
        form,
        required_only=message.get("required_only") is True,
        json_inputs=inputs,
        **options[conversion],
    )
    # A fixed flat name derived from the validated target. Never accept a
    # path or Python body from a client, even when saving a reviewed draft.
    path = Path(target.replace(".", "_") + ".py")
    return {"file": path.name, "source": source, "function": symbol.split(".")[-1]}


class Adaptation:
    def __init__(self):
        self.pending = None

    def respond(self, current, message):
        pending, self.pending = self.pending, None
        try:
            if message["action"] == "adapt":
                draft = _preview(current, message)
                token = secrets.token_hex(16)
                self.pending = token, message, draft
                return {**draft, "review": token}
            if not pending or message != {"action": "save_adapt", "review": pending[0]}:
                raise ValueError("Preview the current wrapper before saving.")
            _, request, draft = pending
            if draft != _preview(current, request):
                raise ValueError("The declaration changed. Preview the wrapper again.")
            with Path(draft["file"]).open(
                "x", encoding="utf-8", newline="\n"
            ) as output:
                output.write(draft["source"])
            return {"saved": draft["file"], "function": draft["function"]}
        except FileExistsError:
            return {"error": "File already exists. Copy the preview to a new file."}
        except (ValueError, SyntaxError) as exc:
            return {"error": str(exc)[:500]}
        except (KeyError, TypeError, OSError, RecursionError):
            return {
                "error": "Check the selection and working directory before retrying."
            }
