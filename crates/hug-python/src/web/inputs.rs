//! Explicit HTTP input locations. Keep values request-local and let the
//! shared plan parse all text inputs, including those mixed with JSON.
use super::{header, App, HeaderMap, Inputs};
use crate::PlanError;
use hug_core::{FieldError, Kind};
use pyo3::prelude::*;
use serde_json::Value;
use std::collections::{BTreeMap, BTreeSet};

#[derive(Default)]
pub(crate) struct Locations(BTreeMap<String, Location>);

enum Location {
    Header(header::HeaderName),
    Cookie(String),
    Query(String),
}

impl App {
    pub(crate) fn configure_route(
        &mut self,
        py: Python<'_>,
        kind: &str,
        path: &str,
    ) -> PyResult<()> {
        self.plan.validate_route(path).map_err(PlanError::new_err)?;
        let function = self.function.bind(py);
        let Some(declared) = function.getattr_opt("__hug_http_inputs__")? else {
            return Ok(());
        };
        let declared = declared.extract::<BTreeMap<String, (String, String)>>()?;
        let captures = hug_core::route::parameters(path).map_err(PlanError::new_err)?;
        let mut seen = BTreeSet::new();
        for (name, (source, wire)) in declared {
            if !matches!(
                kind,
                "get" | "post" | "put" | "patch" | "delete" | "head" | "options" | "stream" | "sse"
            ) || name.starts_with('_')
                || name.contains('.')
                || captures.contains(&name.as_str())
                || !self.plan.fields.iter().any(|field| {
                    field.name == name
                        && !matches!(
                            field.kind,
                            Kind::Records(_) | Kind::File { .. } | Kind::Strings
                        )
                })
                || self.operands.contains_key(&name)
            {
                return Err(PlanError::new_err(format!(
                    "{name}: choose a public scalar HTTP parameter outside the path."
                )));
            }
            let location = match source.as_str() {
                "header" => {
                    let key = header::HeaderName::from_bytes(wire.as_bytes())
                        .map_err(|_| PlanError::new_err(format!("{name}: invalid header name.")))?;
                    Location::Header(key)
                }
                "cookie" if header::HeaderName::from_bytes(wire.as_bytes()).is_ok() => {
                    Location::Cookie(wire.clone())
                }
                "query"
                    if !wire.is_empty()
                        && !wire.starts_with('_')
                        && !self
                            .plan
                            .fields
                            .iter()
                            .any(|f| f.name == wire && f.name != name) =>
                {
                    Location::Query(wire.clone())
                }
                _ => {
                    return Err(PlanError::new_err(format!(
                        "{name}: invalid or conflicting HTTP input source."
                    )))
                }
            };
            let key = match &location {
                Location::Header(header) => header.to_string(),
                _ => wire,
            };
            if !seen.insert((source, key)) {
                return Err(PlanError::new_err(format!(
                    "{name}: duplicate HTTP input source."
                )));
            }
            self.http_inputs.0.insert(name, location);
        }
        Ok(())
    }
}

impl Locations {
    pub(super) fn is_empty(&self) -> bool {
        self.0.is_empty()
    }

    /// Remove explicitly mapped query values before checking for undeclared
    /// query keys. Never let a missing header fall back to a body/query value.
    pub(super) fn collect(
        &self,
        headers: &HeaderMap,
        query: &mut Inputs,
        body: Option<&Inputs>,
        captures: &mut Inputs,
    ) -> Result<(), FieldError> {
        for (name, location) in &self.0 {
            let error = |code, message: &str| FieldError {
                field: name.clone(),
                code,
                message: message.into(),
            };
            let duplicate = || {
                error(
                    "duplicate_source",
                    "Supply this parameter once in its declared location.",
                )
            };
            let invalid = || error("invalid_input", "Expected a valid HTTP field value.");
            let value = match location {
                Location::Query(key) => match query.remove(key) {
                    Some(Value::String(value)) => Some(value),
                    Some(_) => return Err(duplicate()),
                    None => None,
                },
                Location::Header(key) => {
                    let mut values = headers.get_all(key).iter();
                    let value = values.next();
                    if values.next().is_some() {
                        return Err(duplicate());
                    }
                    value
                        .map(|value| value.to_str().map(str::to_owned).map_err(|_| invalid()))
                        .transpose()?
                }
                Location::Cookie(key) => {
                    let mut value = None;
                    for header in headers.get_all(header::COOKIE) {
                        for pair in header.to_str().map_err(|_| invalid())?.split(';') {
                            let Some((cookie, raw)) = pair.trim().split_once('=') else {
                                continue;
                            };
                            if cookie != key {
                                continue;
                            }
                            if value.is_some() {
                                return Err(duplicate());
                            }
                            let raw = raw
                                .strip_prefix('"')
                                .and_then(|v| v.strip_suffix('"'))
                                .unwrap_or(raw);
                            if !raw
                                .bytes()
                                .all(|b| b.is_ascii_graphic() && !b"\";,\\".contains(&b))
                            {
                                return Err(invalid());
                            }
                            value = Some(raw.to_owned());
                        }
                    }
                    value
                }
            };
            if query.contains_key(name) || body.is_some_and(|input| input.contains_key(name)) {
                return Err(if value.is_some() {
                    duplicate()
                } else {
                    error("unexpected_source", "Use the declared HTTP input location.")
                });
            }
            if let Some(value) = value {
                captures.insert(name.clone(), Value::String(value));
            }
        }
        Ok(())
    }
}
