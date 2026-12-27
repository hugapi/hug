//! Local command help stays available outside a project and without Python.
pub fn command(name: &str) -> &'static str {
    match name {
        "execution" => "Usage: hug execution (experimental)
Choose interaction and execution independently (experimental).
  hug serve greeting --socket ./worker.sock    # in a private directory
  hug run greeting Timothy --on ./worker.sock
  hug ui greeting --on ./worker.sock
  hug web greeting --on ./worker.sock
  hug inspect greeting --on ./worker.sock --remote-only
  hug test quote_shipping --example International --on ./quote.sock
  hug deploy greeting --aws --build greeting.zip
For private Lambda replace --on PATH with:
  --aws --profile PROFILE --account ID --region REGION [--function NAME]
The socket accepts this OS user. Only connect to trusted destinations.
--remote-only uses a destination without checking local source.
Testing sends one selected example and may have real effects.
Use hug run --local NAME for local fields named --on, --aws or --remote-only.
Put destination options before NAME and conflicting function flags after --.
Omit destination flags to run locally. No automatic retry or fallback.",
        "deploy" => "Usage: hug deploy NAME --aws [--build FILE.zip] [--module FILE.py] [--wheel DEP.whl]
An offline plan is the default. To read a live plan add --account ID --profile PROFILE
--region REGION --role ROLE_ARN [--function NAME]. Add --approve DIGEST only after review.
This uploads the full selected module. See hug execution for private invocation.",
        "status" => "Usage: hug status NAME --aws --account ID --profile PROFILE --region REGION [--function NAME]
Read the state of a managed Lambda function.",
        "rollback" => "Usage: hug rollback NAME --aws --account ID --profile PROFILE --region REGION [--function NAME] [--approve DIGEST]
Review or move the live alias to its previous version. Data remains unchanged.",
        "undeploy" => "Usage: hug undeploy NAME --aws --account ID --profile PROFILE --region REGION [--function NAME] [--approve DIGEST]
Review permanent removal of the function and every version. Logs and roles remain.",
        "library" => "Usage: hug library MODULE[.FUNCTION] [--only] [--json] [--root DIRECTORY]
       hug library MODULE --project --root DIRECTORY [--json]
       hug library --search TEXT [--root DIRECTORY] [--json]
Search a local project by name, path, public signature or summary without importing it.
Use --project to browse one module with the same directory exclusions as project
search. Try hug library parcels --project --root src --json. This reads source only.
Inspect one public library module without importing it. Select an explicit
search root or use the working directory and selected Python environment.
Try hug library calendar or hug library colorsys.rgb_to_hsv --json.
Use --only on a qualified name for a focused lookup without sibling or review data.
Use hug library --builtins --trust-interpreter [--json] to start the selected
CPython interpreter and list its built-in module names without importing them.
This does not inspect functions or grant permission to run them.
For a trusted module use hug library MODULE.FUNCTION --inspect --trust-library
[--root DIRECTORY [--library-review ID] | --builtin] [--json]. This imports Python without calling
the function. --builtin selects public functions in embedded math.",
        "run" => {
            "Usage: hug run TARGET [ARG ...]
       hug run FILE.py COMMAND [ARG ...]
Run a trusted local Python function or registered command once.
Try hug run calculate_shipping 10 --international
For library functions, try hug library MODULE.FUNCTION --only without importing code.
Use hug run TARGET --help for the live options. This imports the module."
        }
        "inspect" => {
            "Usage: hug inspect TARGET [--json] [--examples] [--presentation | --against FILE [--strict]]
       hug inspect FILE.py --layout [--json]
       hug inspect --runtime FILE.py [FUNCTION] [--json | --openapi]
Use --layout to explain automatic forms, groups and exclusions without running code.
Use --examples to inspect public example inputs and expectations.
Read saved source without importing it. Use . or FILE.py to list definitions.
--runtime imports a trusted application to read registrations. --openapi
exports its JSON routes. Neither option invokes handlers or providers."
        }
        "dev" => {
            r#"Usage: hug dev FILE.py
Import a trusted application and serve its registered routes on loopback.
Save the file or a local dependency to reload. Stop with Ctrl+C.
Save this as app.py and run hug dev app.py

import hug
def calculate_shipping(weight: float, international: bool = False):
    return weight * (4.50 if international else 1.25)

hug.site(navigation=[("Quote", "/"), ("Delivery", "/delivery")])

def dispatch_note():
    return hug.text("Weekend orders ship Monday.")

@hug.page("/")
def quote():
    return hug.column(hug.form(calculate_shipping), dispatch_note())

@hug.page("/delivery")
def delivery():
    return hug.column(hug.heading("Delivery"), dispatch_note())

For the form alone, run hug ui calculate_shipping.
Review trusted registrations with hug inspect --runtime app.py."#
        }
        "start" => {
            "Usage: hug start FILE.py --origin https://HOST[:PORT] --socket ABSOLUTE_PATH
Experimental Unix worker for registered applications. No TCP listener or reload.
Choose a new socket inside a private directory. A separate trusted reverse
proxy must terminate HTTPS, preserve Host and enforce the intended access policy."
        }
        "design" => {
            "Usage: hug design [TARGET | FILE.py | .] [--no-open] [--native | --web]
Open hug studio for a public function, a Python file or the current project.
Native is the default with hug[native,studio]. Use hug design --web TARGET for a browser.
Pass a module such as calendar to browse a library in a compatible studio.
Use --library MODULE.FUNCTION [--library-root DIRECTORY] for a read-only
library selection even when a local project function matches.
--no-open selects web and prints the URL without opening it.
The editor runs in the selected Python environment without importing the app."
        }
        "profile" => {
            "Usage: hug profile FILE.py [--export NEW.jsonl]
Serve a trusted application on loopback with local startup and request
timings on stderr. --export saves aggregate route snapshots to a new local file.
No reload. Stop with Ctrl+C for remaining samples."
        }
        "test" => {
            "Usage: hug test TARGET [--interfaces [--plan [--json]] | --example NAME_OR_ID [--json [--show-result]]]
Use --interfaces --plan to review checks and reset behavior as JSON without importing the app.
Use --interfaces --case N --adapter NAME --review REVISION --json to run just that check.
Use --example to verify one trusted example without printing its values.
Use --json for a redacted report. Add --show-result only for reviewed public results.
Run doctests and @hug.example assertions for the selected function. --interfaces runs only
explicit adapter fixtures. Use trusted code and disposable data.
Choose native for an offscreen Qt form or browser for Playwright.
See the interface fixture guide in hug docs --manual.
Exit 0 on success, 1 on failure and 2 for missing examples or usage errors."
        }
        "serve" => {
            "Usage: hug serve TARGET [--example NAME_OR_ID]
Serve a trusted function locally. POST a JSON object to the printed path.
Read GET /openapi.json for its input schema. Stop with Ctrl+C.
--example publishes one reviewed set of public request inputs in that schema.
Review with hug inspect TARGET --examples. No request is sent."
        }
        "docs" => {
            "Usage: hug docs TARGET
       hug docs --manual [--no-open | --build OUTPUT]
       hug docs DIRECTORY [--examples] [--no-open | --explain | --build OUTPUT]
Print Markdown for one function or preview a project without importing it.
Use --examples only to include reviewed public examples in your project site.
Run hug docs . --examples --explain to list affected functions without printing values.
Guides and docstrings, including doctests, appear even without --examples.
Read the offline Hug guides with hug docs --manual. No project needed.
Try hug docs . --build site to export into a new directory."
        }
        "web" => {
            "Usage: hug web [--html] [--no-open] [--preview | --page /PATH] TARGET
Use hug web --html TARGET for semantic HTML or hug web --flutter TARGET for the packaged Flutter client.
Browse a library with hug web calendar. After reviewing it, try
hug web calendar.isleap --trust-library --type year=int.
Open a trusted function or page application in a local browser.
Try hug web calculate_shipping or hug web board.py.
Use hug web . for the tools in one trusted module, together on one page.
With multiple files or nested modules, browse first and trust a module to open it.
Use hug web --page /review FILE.py to start at a registered fixed page.
This changes the initial URL only. Other pages retain their access rules.
FILE.py serves registered pages and mounted assets on loopback. The default start is /.
Use FILE.py:FUNCTION for one form. Stop the server with Ctrl+C.
--no-open prints the URL without launching a browser.
--preview selects a function even for a file and shows it with sample data, without importing or submitting.
Options can go before or after TARGET. For desktop apps use hug ui.
Use hug serve for a JSON endpoint. This command does not publish your app.
For an untyped helper, write a typed wrapper such as:

  def clean(text: str):
      return helper(text)"
        }
        "ui" => {
            "Usage: hug ui --flutter TARGET (requires the matching hug-flutter package)
       hug ui [--preview] [--no-open] TARGET [--web | --native]
Open a native desktop window by default with hug[native]. Use hug web TARGET for a browser.
Browse modules with hug ui calendar. Review one function and confirm its input types
before importing it. Use --library-root DIRECTORY to select a specific source tree.
A bare FILE.py opens a declared page app or its public tools.
Use hug ui . to open the forms in one trusted module together.
With multiple files or nested modules, browse first and trust a module to open it.
For a trusted page app, use hug web FILE.py or hug ui --native FILE.py.
hug web FILE.py serves registered pages and mounted assets only on loopback.
Use FILE.py:FUNCTION to select a single function.
For a protected root page use hug ui --native --sign-in FILE.py.
Choose a fixed desktop route with --page /review. It defaults to /.
Try hug ui --native --page /review --sign-in FILE.py for a protected page.
Supply authorization only in the window.
Use --no-open to serve on the web and print the URL without opening a browser.
--preview uses source and sample data without importing or submitting.
Otherwise the target must be trusted. A valid submission calls it.
For an untyped helper, write a typed wrapper such as:

  def clean(text: str):
      return helper(text)"
        }
        _ => super::HELP,
    }
}
