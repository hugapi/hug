//! Reverse a registered page pattern with the same scalar checks as an incoming URL.
use crate::{compile, scalar, Handler, Inputs, PlanError};
use hug_core::{route, Source};
use percent_encoding::{utf8_percent_encode, AsciiSet, NON_ALPHANUMERIC};
use pyo3::{prelude::*, types::PyDict};

const SEGMENT: &AsciiSet = &NON_ALPHANUMERIC
    .remove(b'-')
    .remove(b'.')
    .remove(b'_')
    .remove(b'~');
const INVALID: &str = "hug.link: supply exactly the typed path arguments of the selected page.";

#[pyfunction]
pub(crate) fn page_address(
    py: Python<'_>,
    pattern: &str,
    handler: Handler,
    values: &Bound<'_, PyDict>,
) -> PyResult<String> {
    let plan = compile(py, handler)?.plan;
    plan.validate_route(pattern).map_err(PlanError::new_err)?;
    let names = route::parameters(pattern).map_err(PlanError::new_err)?;
    if names.len() != values.len() || names.len() != plan.fields.len() {
        return Err(PlanError::new_err(INVALID));
    }
    let mut url = String::new();
    let mut args = Inputs::new();
    let mut captures = Inputs::new();
    for part in pattern.split('/').skip(1) {
        url.push('/');
        if let Some(name) = part.strip_prefix('{').and_then(|s| s.strip_suffix('}')) {
            let value = values
                .get_item(name)?
                .ok_or_else(|| PlanError::new_err(INVALID))?;
            let arg = scalar(&value).map_err(|_| PlanError::new_err(INVALID))?;
            let text = arg.as_str().map_or_else(|| arg.to_string(), str::to_owned);
            if !route::valid_segment(&text) {
                return Err(PlanError::new_err(INVALID));
            }
            url.extend(utf8_percent_encode(&text, SEGMENT));
            args.insert(name.into(), arg);
            captures.insert(name.into(), text.into());
        } else {
            url.push_str(part);
        }
    }
    // Reject type changes (including e.g. the string "7" becoming integer 7).
    if plan
        .bind_http(Inputs::new(), Source::Query, captures)
        .ok()
        .as_ref()
        != Some(&args)
    {
        return Err(PlanError::new_err(INVALID));
    }
    Ok(url)
}
