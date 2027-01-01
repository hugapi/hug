//! Values checked by hug-core, as HTTP does today, for the Rust or Python
//! comparison. The plan is read once. Each call starts from JSON or a dict.
use hug_core::{Bounds, Field, Inputs, Kind, Plan, Source};
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use pyo3::types::{PyBool, PyDict, PyFloat, PyInt, PyList, PyString};
use serde_json::Value;

#[pyclass(frozen)]
pub struct Binder(Plan);

/// Straight to Python objects, with no JSON tree in between.
fn admit(kind: &Kind, value: &Bound<'_, PyAny>) -> bool {
    match kind {
        Kind::Bounded(rule) => match rule.scalar {
            "int" => {
                value.is_exact_instance_of::<PyInt>()
                    && value
                        .extract::<i64>()
                        .is_ok_and(|n| rule.accepts(&n.into()))
            }
            _ => value
                .extract::<f64>()
                .is_ok_and(|n| rule.accepts(&n.into())),
        },
        Kind::Text => value.is_exact_instance_of::<PyString>(),
        Kind::Integer => value.is_exact_instance_of::<PyInt>() && value.extract::<i64>().is_ok(),
        Kind::Float => value.is_exact_instance_of::<PyFloat>(),
        Kind::Boolean => value.is_exact_instance_of::<PyBool>(),
        Kind::Strings => value.cast_exact::<PyList>().is_ok_and(|items| {
            items
                .iter()
                .all(|item| item.is_exact_instance_of::<PyString>())
        }),
        _ => false,
    }
}

fn python<'py>(py: Python<'py>, value: &Value) -> PyResult<Bound<'py, PyAny>> {
    Ok(match value {
        Value::Null => py.None().into_bound(py),
        Value::Bool(v) => PyBool::new(py, *v).to_owned().into_any(),
        Value::Number(v) => match v.as_i64() {
            Some(v) => v.into_pyobject(py)?.into_any(),
            None => v.as_f64().into_pyobject(py)?,
        },
        Value::String(v) => PyString::new(py, v).into_any(),
        Value::Array(v) => {
            let items = v
                .iter()
                .map(|v| python(py, v))
                .collect::<PyResult<Vec<_>>>()?;
            PyList::new(py, items)?.into_any()
        }
        Value::Object(_) => return Err(PyValueError::new_err("Unexpected object.")),
    })
}

impl Binder {
    fn row<'py>(&self, py: Python<'py>, value: Value) -> PyResult<Bound<'py, PyDict>> {
        let Value::Object(fields) = value else {
            return Err(PyValueError::new_err("Expected an object."));
        };
        let input: Inputs = fields.into_iter().collect();
        let bound = self
            .0
            .bind(&input, Source::Json)
            .map_err(|e| PyValueError::new_err(e[0].message.clone()))?;
        let result = PyDict::new(py);
        for (name, value) in &bound {
            result.set_item(name, python(py, value)?)?;
        }
        Ok(result)
    }
}

#[pymethods]
impl Binder {
    /// Fields as (name, kind, limits), where limits is JSON or empty.
    #[new]
    fn new(fields: Vec<(String, String, String)>) -> PyResult<Self> {
        let fields = fields
            .into_iter()
            .map(|(name, kind, limits)| {
                let bounded = |scalar| -> PyResult<Kind> {
                    let limits = serde_json::from_str(&limits)
                        .map_err(|e| PyValueError::new_err(e.to_string()))?;
                    let rule = Bounds::new(scalar, limits).map_err(PyValueError::new_err)?;
                    Ok(Kind::Bounded(Box::new(rule)))
                };
                let kind = match (kind.as_str(), limits.is_empty()) {
                    ("int", true) => Kind::Integer,
                    ("int", false) => bounded("int")?,
                    ("float", true) => Kind::Float,
                    ("float", false) => bounded("float")?,
                    ("bool", _) => Kind::Boolean,
                    ("list", _) => Kind::Strings,
                    _ => Kind::Text,
                };
                Ok(Field {
                    name,
                    kind,
                    keyword_only: true,
                    nullable: false,
                    omit_if_missing: false,
                    default: None,
                })
            })
            .collect::<PyResult<Vec<_>>>()?;
        Ok(Self(Plan {
            name: String::new(),
            doc: String::new(),
            fields,
        }))
    }

    /// One JSON object to keyword arguments, through hug-core's own binder.
    fn json<'py>(&self, py: Python<'py>, data: &[u8]) -> PyResult<Bound<'py, PyDict>> {
        let value =
            hug_core::unique_json(data).map_err(|e| PyValueError::new_err(e.to_string()))?;
        self.row(py, value)
    }

    fn json_rows<'py>(&self, py: Python<'py>, data: &[u8]) -> PyResult<Vec<Bound<'py, PyDict>>> {
        let value =
            hug_core::unique_json(data).map_err(|e| PyValueError::new_err(e.to_string()))?;
        let Value::Array(rows) = value else {
            return Err(PyValueError::new_err("Expected rows."));
        };
        rows.into_iter().map(|row| self.row(py, row)).collect()
    }

    /// Check Python values in place, the least work Rust can do for a local call.
    fn check(&self, values: &Bound<'_, PyDict>) -> PyResult<()> {
        if values.len() != self.0.fields.len() {
            return Err(PyValueError::new_err("Unexpected argument."));
        }
        for field in &self.0.fields {
            let valid = values
                .get_item(field.name.as_str())?
                .is_some_and(|value| admit(&field.kind, &value));
            if !valid {
                return Err(PyValueError::new_err(field.name.clone()));
            }
        }
        Ok(())
    }

    fn check_rows(&self, rows: &Bound<'_, PyList>) -> PyResult<()> {
        rows.iter().try_for_each(|row| self.check(row.cast()?))
    }
}
