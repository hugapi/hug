//! What a script needs from Hug at run time: read a saved command, bind its
//! words, answer help, version and mistakes, or import and call the function.
//! Nothing here imports the application before its arguments are valid.
mod bind;
mod command;
mod help;

use command::{Bound as Given, Command, Outcome, Problem, Scalar, Span};
use pyo3::exceptions::{PySystemExit, PyTypeError, PyValueError};
use pyo3::prelude::*;
use pyo3::types::{PyBool, PyDict, PyInt, PyList, PySlice, PyString};
use serde_json::Value;

type Words<'py> = [Bound<'py, PyString>];

fn slice<'py>(words: &Words<'py>, span: Span) -> PyResult<Bound<'py, PyAny>> {
    let word = &words[span.index];
    let after =
        |start: usize| word.get_item(PySlice::new(word.py(), start as isize, isize::MAX, 1));
    if span.shift + span.start == 0 {
        return Ok(word.clone().into_any());
    }
    if span.start == 0 {
        // The rest of a cluster, with its dash restored.
        return PyString::new(word.py(), "-").add(after(span.shift + 1)?);
    }
    after(span.shift + span.start)
}

fn declared<'py>(py: Python<'py>, value: &Value) -> PyResult<Bound<'py, PyAny>> {
    Ok(match value {
        Value::Bool(v) => PyBool::new(py, *v).to_owned().into_any(),
        Value::Number(v) if v.is_i64() => v.as_i64().into_pyobject(py)?,
        Value::Number(v) => py.get_type::<PyInt>().call1((v.to_string(),))?,
        Value::String(v) => PyString::new(py, v).into_any(),
        _ => return Err(PyTypeError::new_err("Unsupported declared value.")),
    })
}

fn python<'py>(
    py: Python<'py>,
    words: &Words<'py>,
    kind: Scalar,
    given: &Given,
) -> PyResult<Bound<'py, PyAny>> {
    match given {
        Given::Bool(value) => Ok(PyBool::new(py, *value).to_owned().into_any()),
        Given::Int(Value::String(digits)) => py.get_type::<PyInt>().call1((digits,)),
        Given::Int(value) | Given::Declared(value) => declared(py, value),
        Given::Text(span) => {
            let text = slice(words, *span)?;
            if kind == Scalar::Path {
                return py.import("pathlib")?.getattr("Path")?.call1((text,));
            }
            Ok(text)
        }
    }
}

fn values<'py>(
    py: Python<'py>,
    command: &Command,
    words: &Words<'py>,
    given: Vec<(usize, Vec<Given>)>,
) -> PyResult<Bound<'py, PyDict>> {
    let result = PyDict::new(py);
    for (index, found) in given {
        let item = &command.items[index];
        let mut found = found
            .iter()
            .map(|value| python(py, words, item.kind, value));
        if item.many {
            let all = found.collect::<PyResult<Vec<_>>>()?;
            result.set_item(&item.name, PyList::new(py, all)?)?;
        } else if let Some(value) = found.next() {
            result.set_item(&item.name, value?)?;
        }
    }
    Ok(result)
}

/// Messages are joined in Python, because a word may not be valid UTF-8.
fn explain<'py>(
    py: Python<'py>,
    words: &Words<'py>,
    problem: Problem,
) -> PyResult<Bound<'py, PyAny>> {
    let plain = |text: String| PyString::new(py, &text).into_any();
    let argument = |label: String, text: &str, value: Bound<'py, PyAny>| -> PyResult<_> {
        plain(format!("argument {label}: {text}: ")).add(value.repr()?)
    };
    Ok(match problem {
        Problem::Explicit(label, span) => {
            let value = slice(words, span)?.repr()?;
            plain(format!("argument {label}: ignored explicit argument ")).add(value)?
        }
        Problem::Expected(label) => plain(format!("argument {label}: expected one argument")),
        Problem::Integer(label, span) => argument(label, "invalid int value", slice(words, span)?)?,
        Problem::Choice(label, value, choices) => {
            let value = python(py, words, Scalar::Str, &value)?;
            argument(label, "invalid choice", value)?
                .add(plain(format!(" (choose from {choices})")))?
        }
        Problem::Ambiguous(span, matches) => plain("ambiguous option: ".into())
            .add(slice(words, span)?)?
            .add(plain(format!(" could match {matches}")))?,
        Problem::Conflict(label, other) => plain(format!(
            "argument {label}: not allowed with argument {other}"
        )),
        Problem::Repeated(label) => plain(format!("argument {label}: specified more than once")),
        Problem::Missing(names) => plain(format!("the following arguments are required: {names}")),
        Problem::Unknown(spans) => {
            let mut message = plain("unrecognized arguments:".into());
            for span in spans {
                message = message.add(" ")?.add(slice(words, span)?)?;
            }
            message
        }
    })
}

/// Quote terminal control characters, as every Hug diagnostic does.
fn diagnostic<'py>(text: &Bound<'py, PyAny>) -> PyResult<Bound<'py, PyAny>> {
    let table = PyDict::new(text.py());
    for c in (0..=0x1f).chain(0x7f..=0x9f) {
        table.set_item(c, format!("\\x{c:02x}"))?;
    }
    table.set_item(0x2028, "\\u2028")?;
    table.set_item(0x2029, "\\u2029")?;
    text.call_method1("translate", (table,))
}

/// shutil.get_terminal_size().columns, without importing shutil.
fn columns(py: Python<'_>) -> PyResult<usize> {
    let set = std::env::var("COLUMNS").ok().and_then(|v| v.parse().ok());
    if let Some(columns) = set.filter(|c| *c > 0) {
        return Ok(columns);
    }
    let size = || -> PyResult<usize> {
        let out = py.import("sys")?.getattr("__stdout__")?;
        py.import("os")?
            .call_method1("get_terminal_size", (out.call_method0("fileno")?,))?
            .getattr("columns")?
            .extract()
    };
    Ok(size().ok().filter(|c| *c > 0).unwrap_or(80))
}

/// Write one line the way print does, so redirected streams still work.
fn write(py: Python<'_>, stream: &str, text: Bound<'_, PyAny>) -> PyResult<()> {
    let stream = py.import("sys")?.getattr(stream)?;
    if !stream.is_none() {
        stream.call_method1("write", (text.add("\n")?,))?;
    }
    Ok(())
}

fn load(plan: &[u8]) -> PyResult<Command> {
    Command::load(plan).map_err(PyValueError::new_err)
}

/// Check a plan and return its saved form.
#[pyfunction]
fn save(plan: &[u8]) -> PyResult<String> {
    let command = load(plan)?;
    command.check().map_err(PyValueError::new_err)?;
    serde_json::to_string(&command).map_err(|e| PyValueError::new_err(e.to_string()))
}

#[pyfunction]
fn format_help(plan: &[u8], prog: &str, columns: usize) -> PyResult<String> {
    Ok(help::render(&load(plan)?, prog, columns))
}

/// Python's textwrap.wrap, exposed so the comparison can test it alone.
#[pyfunction]
fn wrap(text: &str, width: usize) -> Vec<String> {
    help::wrap(text, width)
}

fn bind<'py>(
    py: Python<'py>,
    command: &Command,
    words: &Words<'py>,
    prog: &Bound<'py, PyString>,
) -> PyResult<Bound<'py, PyDict>> {
    let plain = |text: &str| PyString::new(py, text).into_any();
    let text = words
        .iter()
        .map(|word| word.to_string_lossy().into_owned())
        .collect();
    let stop = |status: i32| Err(PySystemExit::new_err(status));
    match command.parse(text) {
        Ok(Outcome::Values(given)) => values(py, command, words, given),
        Ok(Outcome::Help) => {
            let page = help::render(command, &prog.to_string_lossy(), columns(py)?);
            write(py, "stdout", plain(&page))?;
            stop(0)
        }
        Ok(Outcome::Version) => {
            write(
                py,
                "stdout",
                plain(command.version.as_deref().unwrap_or("")),
            )?;
            stop(0)
        }
        Err(problem) => {
            let message = diagnostic(&explain(py, words, problem)?)?;
            let prog = diagnostic(prog)?;
            let usage = help::usage(
                command,
                &prog.str()?.to_string_lossy(),
                help::page_width(columns(py)?),
            );
            let named = PyDict::new(py);
            named.set_item("prog", prog)?;
            named.set_item("message", message)?;
            let error = PyString::new(py, &command.error_format);
            let error = error.call_method("format", (), Some(&named))?;
            write(py, "stderr", plain(&usage))?;
            write(py, "stderr", error)?;
            stop(2)
        }
    }
}

/// Bind words without calling anything.
#[pyfunction]
fn parse<'py>(
    py: Python<'py>,
    plan: &[u8],
    words: Vec<Bound<'py, PyString>>,
    prog: &Bound<'py, PyString>,
) -> PyResult<Bound<'py, PyDict>> {
    bind(py, &load(plan)?, &words, prog)
}

/// The whole console script. The application loads only for valid input.
#[pyfunction]
fn launch(py: Python<'_>, plan: &[u8]) -> PyResult<i32> {
    let command = load(plan)?;
    let mut words: Vec<Bound<PyString>> = py.import("sys")?.getattr("argv")?.extract()?;
    let program = words.remove(0);
    let path = py.import("os")?.getattr("path")?;
    let prog = path.call_method1("basename", (program,))?;
    let given = bind(py, &command, &words, prog.cast()?)?;
    let (module, name) = command
        .handler
        .split_once(':')
        .ok_or_else(|| PyValueError::new_err("Name the handler as module:function."))?;
    let status = py.import(module)?.getattr(name)?.call((), Some(&given))?;
    if status.is_none() {
        return Ok(0);
    }
    let plain = status.is_exact_instance_of::<PyInt>();
    match status.extract::<i32>() {
        Ok(code @ 0..=255) if plain => Ok(code),
        _ => Err(PyTypeError::new_err(
            "Console handlers must return None or an exit status (0..255).",
        )),
    }
}

#[pymodule]
fn _core(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add("PLAN", command::VERSION)?;
    module.add_class::<bind::Binder>()?;
    module.add_function(wrap_pyfunction!(save, module)?)?;
    module.add_function(wrap_pyfunction!(format_help, module)?)?;
    module.add_function(wrap_pyfunction!(wrap, module)?)?;
    module.add_function(wrap_pyfunction!(parse, module)?)?;
    module.add_function(wrap_pyfunction!(launch, module)?)?;
    Ok(())
}
