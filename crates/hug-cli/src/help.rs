//! Local command help stays available outside a project and without Python.
use std::{env, fmt::Write};

/// Frame only the launcher's static command list. Piped help stays plain
/// by default. Never interpret user input as markup or read project files.
pub fn commands(rows: &str, terminal: bool) -> String {
    let panels = env::var("HUG_HELP_PANELS").map_or(terminal, |value| {
        !matches!(
            value.trim().to_ascii_lowercase().as_str(),
            "" | "0" | "no" | "false" | "off" | "n" | "f"
        )
    });
    let width = env::var("COLUMNS")
        .ok()
        .and_then(|s| s.parse().ok())
        .unwrap_or(80);
    #[cfg(unix)]
    let width = if terminal {
        rustix::termios::tcgetwinsize(std::io::stdout())
            .ok()
            .map(|size| usize::from(size.ws_col))
            .filter(|&columns| columns > 0)
            .unwrap_or(width)
    } else {
        width
    };
    if !panels || !rows.is_ascii() || width < 60 || env::var("TERM").as_deref() == Ok("dumb") {
        return rows.to_owned();
    }
    command_panel(rows, width.min(106))
}

fn command_panel(rows: &str, width: usize) -> String {
    // The built-in rows are ASCII. Keep the command column aligned on
    // continuation lines and never split a flag or an example word.
    let mut out = format!("╭─ Commands {}╮", "─".repeat(width - 13));
    let inner = width - 4;
    for row in rows.lines() {
        let mut rest = row;
        let mut indent = 0;
        while rest.len() + indent > inner {
            let Some(split) = rest
                .get(..=inner - indent)
                .and_then(|s| s.rfind(' '))
                .filter(|i| *i > 0)
            else {
                return rows.to_owned();
            };
            let line = &rest[..split];
            let available = inner - indent;
            write!(out, "\n│ {:indent$}{line:<available$} │", "").unwrap();
            rest = rest[split..].trim_start();
            indent = 13;
        }
        let available = inner - indent;
        write!(out, "\n│ {:indent$}{rest:<available$} │", "").unwrap();
    }
    write!(out, "\n╰{}╯", "─".repeat(width - 2)).unwrap();
    out
}

pub fn command(name: &str) -> &'static str {
    match name {
        "--install-completion" => "Usage: hug --install-completion [bash|fish|zsh|powershell]
Install the launcher completion file for this user on POSIX. Defaults to SHELL.
Never changes a profile. Follow the printed instructions to enable it.",
        "--build-id" => "Usage: hug --build-id (no arguments)
Identify the installed core and launcher by content. Requires the project interpreter.",
        "adapt" => "Usage: hug adapt PACKAGE.FUNCTION [--preview | --design] [--guide] [--output PATH] [--overload N]
       [--construct] [--required-only] [--json-input NAME] [--bytes hex|ascii|utf-8 | --field NAME | --result raw|text|array|columns|items]
Use --design to open the saved wrapper in Studio. Review proposed conversions or choose --result raw.
Use --guide in a terminal to review the Python, choose conversions and approve a new file.
Use --required-only to leave optional arguments to Python.
Repeat --json-input to decode additional parameters. Inspect generated conversions with --preview.
Use --construct to build a fresh receiver for a method or property.
Reading an attribute or converting to text may execute library code at runtime.
Review a Python wrapper for a library callable or save it in a new file.
Check the import and its effects before running the generated application.",
        "build" => "Usage: hug build TARGET (--static | --hybrid) [--plan] [--output DIR] [--base-url URL] [--base-path /repo/]
Site builds execute trusted Python. Use --plan for source inspection.
       hug build TARGET [--output FILE] [--include FILE] [--capability TEXT]
Use --standalone with --wheel FILE for each trusted offline wheel, including Hug.
Add --runtime DIR for a movable Linux folder with a trusted python-build-standalone install tree.
Package a Python source file or named function and explicit supporting files.
Use hug build app.py --platform android for an offline development APK.
Choose app.py:FUNCTION for one form. The APK includes the entire file.
Set HUG_MOBILE_SDK and HUG_ANDROID_PYTHON using the Offline Android app guide in hug docs --manual.
Use hug build DIRECTORY --platform android with surface.json for a custom client.
Use hug build . --platform linux --terminal APP_ID --runtime DIR --wheel FILE --output DIR
for app.py with explicit --include JSON or TOML seed files. Review the runtime and wheels first.
For Linux Flutter clients add --service FILE.py:GROUP --runtime DIR --wheel FILE and
grant each local --trusted-action /api/path or --trusted-feed /api/path explicitly.
Inspect the complete bundle before sharing. No application code runs.",
        "install" => "Usage: hug install FILE.hug [--inspect | --to NEW_DIRECTORY]
For standalone archives, review --inspect before adding --accept-wheels with --to.
Print a source bundle or unpack it in a new directory without launching it.
Review the complete source and dependencies before running the launcher.",
        "extensions" => "Usage: hug extensions [list | check | stubs | inspect DIST [--source FILE] | docs DIST | new PACKAGE]
       hug extensions completion bash|zsh|fish|powershell
List installed hooks by default. Check wheel metadata and source bindings without loading hooks.
Enable commands in [tool.hug.extensions].enabled in pyproject.toml.
Generate a new completion script after changing installed wheels or project settings.",
        "example" => "Usage: hug example TARGET [--tui | --ui]
Use --ui for native Flutter, --tui for keyboard editing, or enter examples at the prompts.
Review scalar examples or named interface cases with structured results.
Optionally run trusted code. Review and approve the companion edit before saving.",
        "mcp" => "Usage: hug mcp TARGET [--tool NAME] [--preview] [--explicit]
A function-free executable FILE.py is a no-input text script. Use --script FILE.py for plain helpers.
Adding a function switches to function discovery. Use --preview before trusting code.
Use hug mcp --development --allow FILE.py for read-only authoring tools.
Use hug mcp --extension DIST [--tool NAME] [--preview] for installed extension tools.
Use hug mcp MODULE.FUNCTION [--overload N] --preview to review a library tool, then add --expose-library
instead of --preview. Installed packages also require --trust-library.
Serve trusted local tools over stdio with hug[mcp-sdk]. FILE.py and each module under DIRECTORY
infer public functions until @hug.mcp is used. --tool only narrows. --explicit requires registrations.
Directory tools include the module path. Use hug mcp tools.py for the old names.
Use --preview to list proposed tools without importing the project.",
        "review" => "Usage: hug review [TARGET] [--against BEFORE.json] [--json]
Review declarations and projected interfaces without importing the application.
Save hug review TARGET --json > BEFORE.json before editing. Compare the same project (.),
FILE.py or function with --against BEFORE.json. A function also accepts a hug inspect
TARGET --json source baseline. Verify access separately.",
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
        "library" => "Usage: hug library MODULE[.FUNCTION] [--only] [--json] [--source-only] [--root DIRECTORY]
       hug library --installed [QUERY] [--json]
       hug library MODULE[.SYMBOL] --forms [--json]
       hug library MODULE --project --root DIRECTORY [--json]
       hug library --search TEXT [--root DIRECTORY] [--package NAME] [--json]
Search a local project by name, path, public signature or summary without importing it.
Use --project to browse one module with the same directory exclusions as project
search. Try hug library parcels --project --root src --json. This reads source only.
Inspect one public library module without importing it. Select an explicit
search root or use the working directory and selected Python environment.
Try hug library calendar or hug library colorsys.rgb_to_hsv --json.
Use --installed to list distributions or filter by distribution or import name.
Try hug library --installed Pillow, then hug library PIL and hug library PIL.Image.
Installed packages list immediate public modules. The version 2 catalog (--forms) includes overloads,
classes and re-exports. This starts Python without importing the selected library.
Use --source-only for the version 1 file catalog and launch reviews.
Use --only on a qualified name for a focused lookup without sibling or review data.
Use hug library --builtins --trust-interpreter [--json] to start the selected
CPython interpreter and list its built-in module names without importing them.
This does not inspect functions or grant permission to run them.
For a trusted module use hug library MODULE.FUNCTION --inspect --trust-library
[--root DIRECTORY [--library-review ID] | --builtin] [--json]. This imports Python without calling
the function. --builtin selects public functions in embedded math.",
        "run" => {
            "Usage: hug run TARGET [ARG ...]
       hug run FUNCTION [ARG ...] [--dry-run | --record NEW.json]
Dry runs execute Python with explicit managed simulators. Recording calls live handlers.
Use hug run --local FUNCTION to pass conflicting flags directly to your application.
       hug run FILE.py [--explicit] [--preview] [COMMAND [ARG ...]]
A function-free executable script runs once with no inputs and returns stdout as text.
Use --script FILE.py for plain helpers. Adding a function switches to function discovery.
For function files, omit COMMAND to list commands. --preview reviews source without importing.
--explicit requires registered commands. Otherwise new public helpers can become commands.
Run a trusted local Python function or registered command once.
Try hug run calculate_shipping 10 --international
Inspect a library first with hug inspect MODULE.FUNCTION or hug library MODULE.FUNCTION --only.
Try hug run statistics.mean '[10,20,30]'. Use --overload N (starting at 1) or --json.
Installed packages require --trust-library. Both importing and calling can execute code.
Use hug run TARGET --help for the live options. This imports the module."
        }
        "inspect" => {
            "Usage: hug inspect DIRECTORY --discovery [--json] [--explicit] [--depth N | --no-recursive] [--exclude GLOB]...
       hug inspect TARGET [--json] [--examples] [--presentation | --against FILE [--strict]]
       hug inspect FUNCTION --surface [--json]
       hug inspect FUNCTION --effects [--json]
       hug inspect TARGET --types [--json]
       hug inspect FILE.py --layout [--json]
       hug inspect FILE.py --commands [--json]
       hug inspect TARGET --data [--json]
       hug inspect --runtime FILE.py FUNCTION --data [--json]
       hug inspect --runtime FILE.py [FUNCTION] [--json | --openapi]
Use --surface for a portable, inert JSON form without importing the application.
Use --data on a file or function for inputs, field rules and record displays.
Add --runtime only for a trusted file and a named local function. Imports can run code.
Use --commands to read explicit app.include functions and their CLI options from local source.
Use --layout to explain automatic forms, groups and exclusions without running code.
Use --examples to inspect public example inputs and expectations.
Read saved source without importing it. FILE.py shows selection and exclusions for six interfaces. Use . or FILE.py to list definitions.
--runtime imports a trusted application to read registrations. --openapi
exports its JSON routes. Neither option invokes handlers or providers."
        }
        "dev" => {
            r#"Usage: hug dev FILE.py | DIRECTORY [--explicit] [--preview]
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
Flutter desktop is the default with hug[studio]. Use hug design --web TARGET for a browser.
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
            "Usage: hug test TARGET [--interfaces [--json | --plan [--json]] | --example NAME_OR_ID [--json [--show-result]]]
       hug test FUNCTION [ARG ...] --replay FILE.json
Replay executes trusted Python and substitutes recorded managed results.
Use --interfaces --examples all (or cli,http) [--include-failures] [--plan | --json] to replay public returns and optionally hug.InputError assertions.
Use --interfaces --json for a redacted report across declared adapters.
Adapters include python, cli, tui, flutter, flutter_web, http, mcp, browser and native.
Use --interfaces --plan to review checks and reset behavior as JSON without importing the app.
Use --interfaces --case N --adapter NAME --review REVISION --json to run just that check.
Use --example to verify one trusted example without printing its values.
Use --json for a redacted report. Add --show-result only for reviewed public results.
Run doctests and @hug.example assertions for the selected function. --interfaces runs only
explicit adapter fixtures. Use trusted code and disposable data.
Choose native for the Flutter session bridge (no window) or browser for Playwright.
See the interface fixture guide in hug docs --manual.
Exit 0 on success, 1 on failure and 2 for missing examples or usage errors."
        }
        "serve" => {
            "Usage: hug serve TARGET [--example NAME_OR_ID]
       hug serve DIRECTORY [--watch] [--exclude GLOB] [--depth N | --no-recursive] [--explicit] [--preview]
       hug serve FILE.py [--preview] [--explicit] [--port PORT]
       hug serve MODULE.FUNCTION [--overload N] [--preview | --expose-library [--trust-library]]
For scripts, open / for Swagger UI. hello.py uses POST /hello with {}.
Use --read-only for GET /hello only when safe. Use --script FILE.py for helpers.
FILE.py serves registered HTTP routes or infers POST /NAME for public functions.
Review with --preview. Pin registrations with --explicit to avoid exposing new helpers.
Review a single library function with --preview before allowing repeated local requests.
Serve a trusted function locally. POST a JSON object to the printed path.
Read GET /openapi.json for its input schema. Stop with Ctrl+C.
--example publishes one reviewed set of public request inputs in that schema.
Review with hug inspect TARGET --examples. No request is sent."
        }
        "docs" => {
            "Usage: hug docs TARGET
       hug docs FILE.py --commands [--name NAME] [--title TITLE] [--output FILE.md]
       hug docs --manual [--no-open | --build OUTPUT]
       hug docs DIRECTORY [--examples] [--no-open | --explain | --build OUTPUT]
Use hug docs FILE.py for a script or --script FILE.py for plain helpers.
Print Markdown for one function or preview a project without importing it.
Use --examples only to include reviewed public examples in your project site.
Use --commands to document a literal CLI without imports. Output files must be new.
Run hug docs . --examples --explain to list affected functions without printing values.
Guides and docstrings, including doctests, appear even without --examples.
Read the offline Hug guides with hug docs --manual. No project needed.
Try hug docs . --build site to export into a new directory."
        }
        "web" => {
            "Usage: hug web stdlib    Browse Python, then choose a call to run.
       hug web [--html] [--no-open] [--preview | --page /PATH] TARGET
A script offers Run with no inputs. Use --script FILE.py for plain helpers.
Open a trusted Flutter app on loopback with hug[app]. Try hug web calculate_shipping.
Use hug web --html TARGET for server-rendered HTML from the base wheel.
Use --no-open to print the private URL. Stop the server with Ctrl+C.
Use hug web --project-browser . [--package NAME] to review a module before import.
Use hug web . to open local tools or browse modules before choosing one.
Use --page /review FILE.py to select a fixed page and --sign-in for a protected page.
FILE.py --preview lists the selected tools. --explicit requires registered tools or pages.
For a single function --preview shows a source-only HTML sample without importing or submitting.
For a website with mounted assets use hug web --html FILE.py.
Use hug serve for JSON endpoints. This command does not publish your app."
        }
        "tui" => "Usage: hug tui stdlib    Browse Python, then choose a call to run.
A function-free executable FILE.py is a no-input text script. Use --script FILE.py for plain helpers.
Adding a function switches to function discovery. Use --preview before trusting code.
       hug tui [--page /PATH] [--sign-in] [TARGET]
Open a trusted local function, module or page in a terminal. Use --sign-in for a protected page.
Use --project-browser . [--package NAME] for reviewed project discovery.
FILE.py --preview lists tools offline. --explicit requires registered tools or pages.
Try hug tui greeting, hug tui app.py or hug tui . in an interactive terminal.
Tab or arrows move, Enter edits or activates, Esc cancels, q quits.
Opening a trusted app can import Python and run its declared readers.",
        "ui" => {
            "Usage: hug ui stdlib    Browse Python, then choose a call to run.
       hug ui [--page /PATH] [--sign-in] TARGET
A script offers Run with no inputs. Use --script FILE.py for plain helpers.
Open a trusted Flutter desktop application with hug[app]. Try hug ui calculate_shipping.
Use hug web TARGET for a browser. A bare FILE.py opens a declared page app or its public tools.
Use hug ui --project-browser . [--package NAME] to review a module before import.
Use hug ui . to browse local modules, or FILE.py:FUNCTION to select one function.
Try hug ui --page /review --sign-in FILE.py for a protected page.
Use hug web FILE.py for a browser app or hug web --html FILE.py for a website.
FILE.py --preview lists the selected tools. --explicit requires registered tools or pages.
For a single function --preview shows a source-only HTML sample without importing or submitting.
Use hug design . to edit your project or hug library TARGET to inspect a library."
        }
        _ => &super::HELP,
    }
}

#[test]
fn framed_commands_preserve_every_word_at_all_widths() {
    for width in 60..=106 {
        let panel = command_panel(super::COMMANDS, width);
        let lines: Vec<_> = panel.lines().collect();
        assert!(lines.iter().all(|line| line.chars().count() == width));
        let text = lines[1..lines.len() - 1]
            .iter()
            .map(|line| line.trim_matches('│'))
            .collect::<String>();
        assert!(text
            .split_whitespace()
            .eq(super::COMMANDS.split_whitespace()));
    }
}
