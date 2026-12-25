//! The extension owns live references and calls the selected function in-process.
mod api;
mod web;

use hug_core::{Field, Inputs, Kind, Plan};
use pyo3::{
    exceptions::PyValueError,
    prelude::*,
    types::{PyBool, PyDict, PyFloat, PyInt, PyList},
};
use serde_json::Value;

#[pyfunction]
fn version() -> &'static str {
    env!("CARGO_PKG_VERSION")
}

type Description = (String, String, Vec<String>, Option<Py<PyAny>>, bool);

fn scalar(value: &Bound<'_, PyAny>) -> PyResult<Value> {
    if value.is_none() {
        Ok(Value::Null)
    } else if value.is_instance_of::<PyBool>() {
        Ok(value.extract::<bool>()?.into())
    } else if value.is_instance_of::<PyInt>() {
        Ok(value.extract::<i64>()?.into())
    } else if value.is_instance_of::<PyFloat>() {
        let n = value.extract::<f64>()?;
        if !n.is_finite() {
            return Err(PyValueError::new_err("Expected a finite number"));
        }
        Ok(n.into())
    } else {
        Ok(value.extract::<String>()?.into())
    }
}

// Only accept the builtin data tree produced by the worker's public projection.
fn projected(value: &Bound<'_, PyAny>) -> PyResult<Value> {
    if let Ok(items) = value.cast::<PyList>() {
        return items
            .iter()
            .map(|v| projected(&v))
            .collect::<PyResult<Vec<_>>>()
            .map(Value::Array);
    }
    if let Ok(items) = value.cast::<PyDict>() {
        let mut output = serde_json::Map::with_capacity(items.len());
        for (key, item) in items.iter() {
            output.insert(key.extract::<String>()?, projected(&item)?);
        }
        return Ok(Value::Object(output));
    }
    scalar(value)
}

struct App {
    plan: Plan,
    function: Py<PyAny>,
}

impl App {
    fn call(&self, py: Python<'_>, args: Inputs) -> PyResult<Value> {
        let kwargs = PyDict::new(py);
        for (name, v) in args {
            match v {
                Value::Bool(x) => kwargs.set_item(name, x)?,
                Value::Number(n) if n.is_i64() => kwargs.set_item(name, n.as_i64())?,
                Value::Number(n) => kwargs.set_item(name, n.as_f64())?,
                Value::String(x) => kwargs.set_item(name, x)?,
                _ => return Err(PyValueError::new_err("Unsupported argument type")),
            }
        }
        let result = self.function.bind(py).call((), Some(&kwargs))?;
        projected(&result)
    }
}

fn display(value: Value) -> String {
    match value {
        Value::String(s) => s,
        v => v.to_string(),
    }
}

#[pyfunction]
fn execute(
    py: Python<'_>,
    action: &str,
    function: Py<PyAny>,
    name: String,
    doc: String,
    fields: Vec<Description>,
    args: Vec<String>,
) -> PyResult<u8> {
    let fields = fields
        .into_iter()
        .map(|(name, ty, choices, default, keyword_only)| {
            let kind = match ty.as_str() {
                "int" => Kind::Integer,
                "float" => Kind::Float,
                "bool" => Kind::Boolean,
                "str" if !choices.is_empty() => Kind::Choices(choices),
                "str" => Kind::Text,
                _ => {
                    return Err(PyValueError::new_err(format!(
                        "Unsupported type for {name}"
                    )))
                }
            };
            let default = default.map(|x| scalar(x.bind(py))).transpose()?;
            Ok(Field {
                name,
                kind,
                keyword_only,
                default,
            })
        })
        .collect::<PyResult<_>>()?;
    let app = App {
        plan: Plan { name, doc, fields },
        function,
    };
    match action {
        "run" => {
            if let Err(error) = app.plan.check_flags() {
                eprintln!("{error}");
                return Ok(2);
            }
            if args == ["--help"] {
                println!("{}\n{}", app.plan.name, app.plan.doc);
                for field in &app.plan.fields {
                    let flag = if field.named() {
                        format!("--{}", field.name.replace('_', "-"))
                    } else {
                        field.name.clone()
                    };
                    match &field.kind {
                        Kind::Choices(values) => println!("  {flag} {{{}}}", values.join(",")),
                        Kind::Boolean if field.default.is_some() => {
                            println!("  {flag} / --no-{}", field.name.replace('_', "-"))
                        }
                        kind => println!("  {flag}  {kind:?}"),
                    }
                }
                return Ok(0);
            }
            match app.plan.command(&args) {
                Ok(inputs) => println!("{}", display(app.call(py, inputs)?)),
                Err(error) => {
                    eprintln!("{}: {error}", app.plan.name);
                    return Ok(2);
                }
            }
        }
        "ui" => py.detach(move || web::serve(app, false, args.is_empty()))?,
        "serve" => py.detach(move || web::serve(app, true, false))?,
        _ => return Err(PyValueError::new_err("Unknown action")),
    }
    Ok(0)
}

#[pymodule]
fn _native(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(version, module)?)?;
    module.add_function(wrap_pyfunction!(execute, module)?)
}
