//! Select one reviewed example before starting the trusted worker.
use crate::{command, interpreter};
use hug_source::{read_examples, resolve, Example, ExampleExpectation, Symbol};
use std::io::{Read, Write};
use std::process::Stdio;

// Only named tests can borrow choice evidence. Discovery, editing and
// serving keep their original source-only eligibility.
fn with_stub_choices(source: Symbol) -> Result<Symbol, String> {
    const HELP: &str = "For bare required inputs, provide one matching adjacent .pyi declaration with string Literal choices, or annotate the Python function.";
    let mut target = hug_source::selected_text(&source);
    if !target.fields.iter().any(|f| f.is_selected_text())
        || target.fields.iter().any(|f| {
            f.control.is_none()
                || f.reference
                || f.has_file_hint()
                || f.name.contains('.')
                || f.inferred_from_default
        })
    {
        return Ok(source);
    }
    let path = target.path.with_extension("pyi");
    const STUB_LIMIT: u64 = 64 * 1024;
    let file = hug_core::companion::open(&path).map_err(|_| HELP)?;
    if !file.metadata().is_ok_and(|m| m.is_file()) {
        return Err(HELP.into());
    }
    let mut text = String::new();
    file.take(STUB_LIMIT + 1)
        .read_to_string(&mut text)
        .map_err(|_| HELP)?;
    if text.len() as u64 > STUB_LIMIT {
        return Err("Use an adjacent UTF-8 stub up to 64 KiB for named replay.".into());
    }
    let mut matches = hug_source::symbols_from_text(&path, &text)?
        .into_iter()
        .filter(|s| s.name == target.name);
    let stub = matches
        .next()
        .filter(|_| matches.next().is_none())
        .ok_or(HELP)?;
    if !stub.library_bindable
        || stub.is_async != target.is_async
        || stub.fields.len() != target.fields.len()
    {
        return Err(HELP.into());
    }
    for (field, typed) in target.fields.iter_mut().zip(stub.fields) {
        if field.name != typed.name
            || field.binding != typed.binding
            || field.required != typed.required
        {
            return Err(HELP.into());
        }
        if field.is_selected_text() {
            if typed.choices.is_empty()
                || typed.control != Some("select")
                || !typed
                    .annotation
                    .as_deref()
                    .is_some_and(|ty| ty.starts_with("Literal["))
            {
                return Err(HELP.into());
            }
            field.choices = typed.choices;
        }
    }
    target.example_eligible = true;
    Ok(target)
}

// Source resolution still selects the handler. Only borrow checked numeric
// inputs for replay. Required text needs the separate live Literal check.
fn replay_target(source: Symbol) -> Result<Symbol, String> {
    if source.example_eligible
        && !source
            .fields
            .iter()
            .any(|field| field.inferred_from_default && field.literal_default == Some("int"))
    {
        return Ok(source);
    }
    let checked = hug_source::inspect_adjacent(source.clone());
    let numeric = if source.example_eligible {
        checked.fields.iter().any(|field| {
            field.type_source == Some("adjacent")
                && field.literal_default == Some("int")
                && field.annotation.as_deref() == Some("float")
        })
    } else {
        let mut required = checked
            .fields
            .iter()
            .filter(|field| field.required && field.type_source == Some("adjacent"))
            .peekable();
        required.peek().is_some()
            && required
                .all(|field| matches!(field.annotation.as_deref(), Some("float" | "int" | "bool")))
    };
    if numeric
        && checked.example_eligible
        && checked.placeholder_line.is_none()
        && checked.warnings.is_empty()
    {
        Ok(checked)
    } else if source.example_eligible {
        Ok(source)
    } else {
        with_stub_choices(source)
    }
}

fn select(
    target: &str,
    replay: bool,
    mut args: impl Iterator<Item = String>,
) -> Result<(Symbol, Example), String> {
    let selector = args
        .next()
        .filter(|s| !s.trim().is_empty() && args.next().is_none())
        .ok_or("Supply one exact name or id after --example.")?;
    let root = std::env::current_dir()
        .and_then(|p| p.canonicalize())
        .map_err(|e| e.to_string())?;
    let word = crate::static_tools::command_word(target).unwrap_or_else(|| "TARGET".into());
    let mut target = resolve(&root, target)?;
    if replay {
        target = replay_target(target)?;
    }
    if !target.example_eligible || !target.authored_surfaces.is_empty() {
        return Err(
            "Choose an unregistered public function with nonsensitive scalar inputs.".into(),
        );
    }
    let stub_choices = target.fields.iter().any(|f| f.is_selected_text());
    let catalog = read_examples(&target)?;
    if !catalog.issues.is_empty() {
        if stub_choices {
            return Err("Check companion names, required inputs and exact Literal choices in the adjacent stub before replay.".into());
        }
        return Err(format!(
            "Repair example declarations first. Check hug inspect {word} --examples."
        ));
    }
    let mut matches = catalog
        .cases
        .into_iter()
        .filter(|c| c.id == selector || c.example.name.as_ref() == Some(&selector));
    let selected = matches
        .next()
        .filter(|_| matches.next().is_none())
        .ok_or_else(|| {
            if stub_choices {
                return "Choose one exact example name or id from the companion examples file."
                    .into();
            }
            format!("Choose one exact example name or id. Check hug inspect {word} --examples.")
        })?;
    Ok((target, selected.example))
}

pub fn serve(target: &str, args: impl Iterator<Item = String>) -> Result<u8, String> {
    let (target, selected) = select(target, false, args)?;
    if matches!(selected.expectation, ExampleExpectation::Raises(_)) {
        return Err("Choose request inputs without an expected exception.".into());
    }
    let inputs =
        serde_json::to_string(&selected.inputs).map_err(|_| "Cannot encode this example.")?;
    if inputs.len() > 8192 {
        return Err("Choose a request example of at most 8 KiB.".into());
    }
    let mut cmd = command(
        &interpreter()?,
        "serve",
        &target.path,
        &target.name,
        target.script.as_ref(),
    )?;
    cmd.env("HUG_INTERNAL_EXAMPLES", inputs);
    crate::launch(cmd, std::iter::empty())
}

#[derive(serde::Deserialize, serde::Serialize)]
#[serde(
    tag = "kind",
    content = "value",
    rename_all = "lowercase",
    deny_unknown_fields
)]
enum Observed {
    Returns(hug_source::ExampleValue),
    Raises(String),
    Withheld,
}

// Match Python scalar equality without rounding a large integer to f64.
// Exception subclass checks require Python, as do withheld results.
fn consistent(passed: bool, expected: &ExampleExpectation, actual: &Observed) -> bool {
    use hug_source::ExampleValue::{Float, Int};
    let equal = match (expected, actual) {
        (_, Observed::Withheld) | (ExampleExpectation::Raises(_), Observed::Raises(_)) => {
            return true
        }
        (ExampleExpectation::Returns(Int(i)), Observed::Returns(Float(f)))
        | (ExampleExpectation::Returns(Float(f)), Observed::Returns(Int(i))) => {
            f.fract() == 0.0 && *f as i128 == i128::from(*i)
        }
        (ExampleExpectation::Returns(a), Observed::Returns(b)) => a == b,
        _ => false,
    };
    equal == passed
}

pub fn run(target: &str, mut args: impl Iterator<Item = String>) -> Result<u8, String> {
    let id = args.next();
    let (mut json, mut show) = (false, false);
    for flag in args {
        match flag.as_str() {
            "--json" if !json => json = true,
            "--show-result" if !show => show = true,
            _ => return Err("Supply one exact name or id after --example.".into()),
        }
    }
    if show && !json {
        return Err(
            "Use --show-result with --json only after reviewing the possible output.".into(),
        );
    }
    let (target, selected) = select(target, true, id.into_iter())?;
    if matches!(selected.expectation, ExampleExpectation::Unspecified) {
        return Err("Input-only example. Declare an independent return value or expected exception before testing.".into());
    }
    let fields: Vec<_> = target
        .fields
        .iter()
        .map(|f| (&f.name, f.binding, f.required))
        .collect();
    let choices: std::collections::BTreeMap<_, _> = target
        .fields
        .iter()
        .filter(|f| f.is_selected_text())
        .map(|f| (&f.name, &f.choices))
        .collect();
    let fields = if choices.is_empty() {
        serde_json::json!(fields)
    } else {
        serde_json::json!({"fields":fields, "choices":choices, "line":target.line})
    };
    let metadata = serde_json::json!({"typed": selected.typed, "typed_return":selected.typed_return, "correction":selected.correction});
    let body = if show {
        serde_json::to_vec(&(
            fields,
            &selected.inputs,
            &selected.expectation,
            metadata,
            "show-result",
        ))
    } else {
        serde_json::to_vec(&(fields, &selected.inputs, &selected.expectation, metadata))
    }
    .map_err(|_| "Cannot encode this example.")?;
    // No values on the command line. Suppress output from imports, handlers and cleanup.
    let mut child = command(
        &interpreter()?,
        "example",
        &target.path,
        &target.name,
        target.script.as_ref(),
    )?
    .stdin(Stdio::piped())
    .stdout(Stdio::piped())
    .stderr(Stdio::null())
    .spawn()
    .map_err(|e| format!("Cannot start example worker: {e}. Check HUG_PYTHON."))?;
    let sent = child
        .stdin
        .take()
        .is_some_and(|mut pipe| pipe.write_all(&body).is_ok());
    // Accept only a complete, bounded receipt and a clean worker exit.
    let mut reply = Vec::new();
    let received = child.stdout.take().is_some_and(|pipe| {
        pipe.take(if show { 32769 } else { 5 })
            .read_to_end(&mut reply)
            .is_ok()
    });
    let status = child
        .wait()
        .map_err(|_| "Cannot wait for example worker.")?;
    const FAILED: &str = "Cannot verify the selected example. Check the interpreter, imports, signature, stub choices and registrations with hug check --runtime FILE.py.";
    if !sent || !received || !status.success() || reply.len() > 32768 {
        return Err(FAILED.into());
    }
    let (passed, observed) = if show {
        if !hug_source::example_integers_fit(&reply) {
            return Err(FAILED.into());
        }
        let (passed, observed): (bool, Observed) =
            serde_json::from_slice(&reply).map_err(|_| FAILED)?;
        if !consistent(passed, &selected.expectation, &observed) {
            return Err(FAILED.into());
        }
        // Never display previously unreviewed text, including exception messages.
        let observed = match &observed {
            Observed::Returns(value @ hug_source::ExampleValue::Text(_))
                if !passed
                    || selected.expectation != ExampleExpectation::Returns(value.clone()) =>
            {
                Observed::Withheld
            }
            Observed::Raises(name)
                if !matches!(
                    name.as_str(),
                    "ValueError"
                        | "TypeError"
                        | "KeyError"
                        | "IndexError"
                        | "ZeroDivisionError"
                        | "OverflowError"
                        | "RuntimeError"
                        | "AssertionError"
                        | "LookupError"
                        | "ArithmeticError"
                        | "NotImplementedError"
                ) =>
            {
                Observed::Withheld
            }
            _ => observed,
        };
        (passed, observed)
    } else {
        match reply.as_slice() {
            b"PASS" => (true, Observed::Withheld),
            b"FAIL" => (false, Observed::Withheld),
            _ => return Err(FAILED.into()),
        }
    };
    if json {
        println!(
            "{}",
            serde_json::json!({"version":1, "passed": passed, "observed": observed})
        );
    } else if passed {
        println!("Example: PASS");
    } else {
        eprintln!("Example: FAIL. Check the selected assertion against the function.");
    }
    Ok(u8::from(!passed))
}
