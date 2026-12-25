//! Local command help stays available outside a project and without Python.
pub fn command(name: &str) -> &'static str {
    match name {
        "run" => {
            "Usage: hug run TARGET [ARG ...]
       hug run FILE.py COMMAND [ARG ...]
Run a trusted Python function or registered command once.
Try hug run calculate_shipping 10 --international
Use hug run TARGET --help for the live options. This imports the module."
        }
        "inspect" => {
            "Usage: hug inspect TARGET [--json] [--presentation | --against FILE [--strict]]
       hug inspect --runtime FILE.py [FUNCTION] [--json | --openapi]
Read saved source without importing it. Use . or FILE.py to list definitions.
--runtime imports a trusted application to read registrations. --openapi
exports its JSON routes. Neither option invokes handlers or providers."
        }
        "dev" => {
            "Usage: hug dev FILE.py
Import a trusted application and serve its registered routes on loopback.
Save the file or a local dependency to reload. Stop with Ctrl+C.
Try hug inspect --runtime FILE.py to review registrations first."
        }
        "start" => {
            "Usage: hug start FILE.py --origin https://HOST[:PORT] --socket ABSOLUTE_PATH
Experimental Unix worker for registered applications. No TCP listener or reload.
Choose a new socket inside a private directory. A separate trusted reverse
proxy must terminate HTTPS, preserve Host and enforce the intended access policy."
        }
        "design" => {
            "Usage: hug design [TARGET | FILE.py | .] [--no-open]
Open optional GuiBuilder for a public function, a Python file or the current project.
The editor runs in the selected Python environment without importing the app."
        }
        "profile" => {
            "Usage: hug profile FILE.py [--export NEW.jsonl]
Serve a trusted application on loopback with local startup and request
timings on stderr. --export saves aggregate route snapshots to a new local file.
No reload. Stop with Ctrl+C for remaining samples."
        }
        "test" => {
            "Usage: hug test TARGET [--interfaces]
Run doctest examples in the selected function. --interfaces runs only
explicit adapter fixtures. Use trusted code and disposable data.
Exit 0 on success, 1 on failure and 2 for missing examples or usage errors."
        }
        "serve" => {
            "Usage: hug serve TARGET
Serve a trusted function locally. POST a JSON object to the printed path.
Read GET /openapi.json for its input schema. Stop with Ctrl+C."
        }
        "docs" => {
            "Usage: hug docs TARGET
       hug docs DIRECTORY [--no-open | --explain | --build OUTPUT]
Print Markdown for one function or preview a project without importing it.
Try hug docs . --build site to export into a new directory."
        }
        "ui" => {
            "Usage: hug ui [--preview] [--no-open] TARGET
Build a local form. Use --no-open to print the URL without opening a browser.
--preview uses source and sample data without importing or submitting.
Otherwise the target must be trusted. A valid submission calls it.
For an untyped helper, write a typed wrapper such as:

  def clean(text: str):
      return helper(text)"
        }
        _ => super::HELP,
    }
}
