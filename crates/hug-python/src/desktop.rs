//! Local forms use the same compiled plan, binding rules and public projection
//! as browser forms. The Python launcher selects unguarded actions only.
use super::{prepare_form, web, Handler, Outcome, PlanError, PreparedForm};
use hug_core::{Inputs, Kind, Source, MAX_ITEMS};
use pyo3::{
    exceptions::PyPermissionError,
    prelude::*,
    types::{PyDict, PyList},
    IntoPyObjectExt,
};
use serde_json::Value;

#[pyfunction]
pub(super) fn desktop_form(py: Python<'_>, handler: Handler) -> PyResult<PreparedForm> {
    let form = prepare_form(py, handler)?;
    form.check_desktop()?;
    Ok(form)
}

impl PreparedForm {
    fn check_desktop(&self) -> PyResult<()> {
        if self.0.form_identity.is_some()
            || self
                .0
                .plan
                .fields
                .iter()
                .any(|f| f.name.split('.').any(|part| part.starts_with('_')))
        {
            return Err(PlanError::new_err(
                "Desktop forms require public inputs and an unguarded action.",
            ));
        }
        if self
            .0
            .plan
            .fields
            .iter()
            .any(|f| matches!(f.kind, Kind::File { .. }))
        {
            return Err(PlanError::new_err("File inputs require a browser form."));
        }
        Ok(())
    }
}

#[pyfunction]
#[pyo3(signature = (prepared, values, *, validate_only=false))]
pub(super) fn desktop_submit<'py>(
    prepared: &PreparedForm,
    values: &Bound<'py, PyDict>,
    validate_only: bool,
) -> PyResult<Bound<'py, PyDict>> {
    prepared.submit(values, validate_only)
}

// Preserve projected scalar types, list order and public record fields without
// a JSON text round trip or returning application objects to the UI.
fn output(py: Python<'_>, value: Value) -> PyResult<Bound<'_, PyAny>> {
    match value {
        Value::Null => Ok(py.None().into_bound(py)),
        Value::Bool(v) => v.into_bound_py_any(py),
        Value::Number(v) if v.is_i64() => v.as_i64().into_bound_py_any(py),
        Value::Number(v) => v.as_f64().into_bound_py_any(py),
        Value::String(v) => v.into_bound_py_any(py),
        Value::Array(items) => {
            let list = PyList::empty(py);
            for item in items {
                list.append(output(py, item)?)?;
            }
            Ok(list.into_any())
        }
        Value::Object(items) => {
            let dict = PyDict::new(py);
            for (key, item) in items {
                dict.set_item(key, output(py, item)?)?;
            }
            Ok(dict.into_any())
        }
    }
}

fn input(value: &Bound<'_, PyAny>) -> Option<Value> {
    if let Ok(list) = value.cast::<PyList>() {
        if list.len() > MAX_ITEMS {
            return None;
        }
        list.iter()
            .map(|item| item.extract::<String>().ok().map(Value::String))
            .collect::<Option<Vec<_>>>()
            .map(Value::Array)
    } else {
        value.extract::<String>().ok().map(Value::String)
    }
}

#[pymethods]
impl PreparedForm {
    #[pyo3(signature = (values, *, validate_only=false))]
    fn submit<'py>(
        &self,
        values: &Bound<'py, PyDict>,
        validate_only: bool,
    ) -> PyResult<Bound<'py, PyDict>> {
        self.check_desktop()?;
        let py = values.py();
        let response = PyDict::new(py);
        let errors = PyDict::new(py);
        let invalid = || -> PyResult<_> {
            response.set_item("status", "invalid")?;
            response.set_item("errors", &errors)?;
            Ok(response.clone())
        };
        let mut fields = Inputs::new();
        for (key, raw) in values.iter() {
            let name = key.extract::<String>()?;
            let Some(value) = input(&raw) else {
                errors.set_item(name, "Expected text or up to 128 text values.")?;
                return invalid();
            };
            fields.insert(name, value);
        }
        let app = &self.0;
        if web::fields::normalize(&app.plan, &mut fields, true).is_err() {
            errors.set_item("", "Check repeated values and list selections.")?;
            return invalid();
        }
        let args = match app.plan.bind(&fields, Source::Form) {
            Ok(args) => args,
            Err(issues) => {
                for issue in issues {
                    errors.set_item(issue.field, issue.message)?;
                }
                return invalid();
            }
        };
        let status = if validate_only {
            response.set_item("value", py.None())?;
            "ok"
        } else {
            match app.call(py, args, None) {
                Ok(Outcome::Success(value)) => {
                    response.set_item("value", output(py, value)?)?;
                    "ok"
                }
                Ok(Outcome::Rejected(issue)) => {
                    errors.set_item(issue.field, issue.message)?;
                    return invalid();
                }
                Ok(Outcome::Busy) => "busy",
                Err(e) if e.is_instance_of::<PyPermissionError>(py) => "denied",
                Err(_) => "failed",
            }
        };
        response.set_item("status", status)?;
        Ok(response)
    }
}
