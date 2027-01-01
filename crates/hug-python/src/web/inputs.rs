//! Explicit HTTP input locations. Keep values request-local and let the
//! shared plan parse all text inputs, including those mixed with JSON.
use super::{header, App, HeaderMap, Inputs};
use crate::PlanError;
use hug_core::{FieldError, Kind};
use pyo3::prelude::*;
use serde_json::Value;
use std::collections::{BTreeMap, BTreeSet};

#[derive(Default)]
pub(crate) struct Locations {
    pub(super) max_body_size: Option<usize>,
    pub(super) body_fields: BTreeMap<String, String>,
    pub(super) redirect_prefix: Option<String>,
    validation_detail: bool,
    pub(super) external_host: Option<String>,
    flexible: BTreeSet<String>,
    json_fields: BTreeSet<String>,
    strict_sources: BTreeSet<String>,
    pub(super) form_only: bool,
    pub(super) form_model: Option<String>,
    pub(super) bodyless: bool,
    pub(super) navigation: Option<super::docs::Navigation>,
    pub(super) api_key: bool,
    pub(super) request: bool,
    pub(super) accept_only: bool,
    pub(super) check_invalid: Option<std::sync::Arc<Py<PyAny>>>,
    pub(super) version: Option<String>,
    fields: BTreeMap<String, Location>,
    repeated: BTreeSet<String>,
    pub(super) body: Option<String>,
}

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
        self.http_inputs.max_body_size = function
            .getattr_opt("__hug_max_body_size__")?
            .map(|value| value.extract())
            .transpose()?;
        if let Some(fields) = function.getattr_opt("__hug_body__")? {
            self.http_inputs.body_fields = fields.extract()?;
        }
        self.http_inputs.version = function
            .getattr_opt("__hug_version__")?
            .map(|version| version.extract())
            .transpose()?;
        self.http_inputs.form_model = function
            .getattr_opt("__hug_form_model__")?
            .map(|v| v.extract())
            .transpose()?;
        self.http_inputs.validation_detail = function.hasattr("__hug_validation_detail__")?;
        self.http_inputs.redirect_prefix = function
            .getattr_opt("__hug_redirect_prefix__")?
            .map(|v| v.extract())
            .transpose()?;
        self.http_inputs.external_host = function
            .getattr_opt("__hug_external_host__")?
            .map(|v| v.extract())
            .transpose()?;
        if let Some(names) = function.getattr_opt("__hug_flexible__")? {
            self.http_inputs.flexible = names.extract()?;
            for field in &self.plan.fields {
                if field.kind.repeated() && self.http_inputs.flexible.contains(&field.name) {
                    self.http_inputs.repeated.insert(field.name.clone());
                }
            }
        }
        if let Some(names) = function.getattr_opt("__hug_json_fields__")? {
            self.http_inputs.json_fields = names.extract()?;
        }
        if let Some(strict) = function.getattr_opt("__hug_strict_sources__")? {
            self.http_inputs.strict_sources =
                strict.extract::<Vec<String>>()?.into_iter().collect();
        }
        self.http_inputs.form_only = function.hasattr("__hug_form_only__")?;
        self.http_inputs.bodyless = function.hasattr("__hug_bodyless__")?;
        if let Some(config) = function.getattr_opt("__hug_navigation__")? {
            let (root, missing, schema) = config.extract()?;
            self.http_inputs.navigation = Some(super::docs::Navigation {
                root,
                missing,
                schema,
            });
        }
        self.http_inputs.request = function.hasattr("__hug_request__")?;
        self.http_inputs.accept_only = function.hasattr("__hug_accept_only__")?;
        self.http_inputs.api_key = function.hasattr("__hug_api_key__")?;
        self.http_inputs.check_invalid = function
            .getattr_opt("__hug_check_invalid__")?
            .map(|check| std::sync::Arc::new(check.unbind()));
        let Some(declared) = function.getattr_opt("__hug_http_inputs__")? else {
            return Ok(());
        };
        let declared = declared.extract::<BTreeMap<String, (String, String)>>()?;
        let captures = hug_core::route::parameters(path).map_err(PlanError::new_err)?;
        let mut seen = BTreeSet::new();
        for (name, (source, wire)) in declared {
            if source == "body" {
                // Dataclass plans expand public properties to dotted names.
                // The existing JSON binder consumes the nested object once.
                let record = self.plan.fields.iter().any(|field| {
                    field
                        .name
                        .split_once('.')
                        .is_some_and(|(root, _)| root == name)
                        || (field.name == name
                            && (matches!(field.kind, Kind::Records(_)) || field.kind.repeated()))
                });
                if !matches!(kind, "post" | "put" | "patch")
                    || !wire.is_empty()
                    || captures.contains(&name.as_str())
                    || !(record || self.operands.contains_key(&name))
                    || self.http_inputs.body.is_some()
                {
                    return Err(PlanError::new_err(format!(
                        "{name}: choose one model or list outside the path for the whole JSON body."
                    )));
                }
                self.http_inputs.body = Some(name);
                continue;
            }
            let field = self.plan.fields.iter().find(|f| f.name == name);
            let repeated = field.is_some_and(|f| f.kind.repeated());
            if !matches!(
                kind,
                "get" | "post" | "put" | "patch" | "delete" | "head" | "options" | "stream" | "sse"
            ) || name.starts_with('_')
                || name.contains('.')
                || captures.contains(&name.as_str())
                || field.is_none_or(|f| matches!(f.kind, Kind::Records(_) | Kind::File { .. }))
                || (repeated && source == "cookie")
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
                    if repeated
                        && matches!(
                            key.as_str(),
                            "authorization"
                                | "proxy-authorization"
                                | "cookie"
                                | "host"
                                | "origin"
                                | "x-api-key"
                                | "x-api-version"
                                | "content-length"
                                | "content-type"
                                | "transfer-encoding"
                                | "access-control-request-method"
                                | "access-control-request-headers"
                        )
                    {
                        return Err(PlanError::new_err(format!(
                            "{name}: use a single value for this HTTP header."
                        )));
                    }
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
            if repeated {
                self.http_inputs.repeated.insert(name.clone());
            }
            self.http_inputs.fields.insert(name, location);
        }
        if let Some(body) = &self.http_inputs.body {
            for field in &self.plan.fields {
                if field.name != *body
                    && !field
                        .name
                        .split_once('.')
                        .is_some_and(|(root, _)| root == body)
                    && !captures.contains(&field.name.as_str())
                    && !self.http_inputs.fields.contains_key(&field.name)
                {
                    return Err(PlanError::new_err(format!(
                        "{}: {body} consumes the whole JSON body. Choose a path, query, header or cookie input.",
                        field.name
                    )));
                }
            }
        }
        Ok(())
    }
}

impl Locations {
    pub(super) fn repeated_header(&self, key: &header::HeaderName) -> bool {
        self.repeated.iter().any(
            |field| matches!(self.fields.get(field), Some(Location::Header(name)) if name == key),
        )
    }

    pub(super) fn is_empty(&self) -> bool {
        self.fields.is_empty() && self.body.is_none()
    }

    /// Keep one canonical argument map for source checks and binding.
    pub(super) fn parse_body(&self, bytes: &[u8]) -> serde_json::Result<Inputs> {
        match &self.body {
            Some(name) => Ok(Inputs::from([(
                name.clone(),
                hug_core::unique_json(bytes)?,
            )])),
            None => crate::api::parse(bytes),
        }
    }

    pub(super) fn allows_form(&self, values: &Inputs) -> bool {
        !values.keys().any(|name| self.json_fields.contains(name))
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
        // Check names only. Never include untrusted field names or values in errors.
        let extra = |source: &str| hug_core::FieldError {
            field: source.to_owned(),
            code: "extra_forbidden",
            message: format!("Remove unexpected {source} fields."),
        };
        if self.strict_sources.contains("header") {
            for key in headers.keys() {
                // Transport and credential headers do not become model fields.
                if !matches!(
                    key.as_str(),
                    "host"
                        | "content-length"
                        | "content-type"
                        | "content-encoding"
                        | "transfer-encoding"
                        | "connection"
                        | "accept"
                        | "accept-encoding"
                        | "accept-language"
                        | "user-agent"
                        | "origin"
                        | "referer"
                        | "authorization"
                        | "x-api-key"
                        | "cookie"
                        | "cache-control"
                        | "pragma"
                        | "priority"
                        | "upgrade-insecure-requests"
                        | "x-api-version"
                        | "forwarded"
                        | "via"
                        | "x-real-ip"
                        | "traceparent"
                        | "tracestate"
                        | "baggage"
                        | "x-request-id"
                        | "x-correlation-id"
                        | "te"
                        | "trailer"
                        | "keep-alive"
                        | "upgrade"
                        | "proxy-authorization"
                        | "proxy-connection"
                        | "range"
                        | "if-range"
                        | "if-match"
                        | "if-none-match"
                        | "if-modified-since"
                        | "if-unmodified-since"
                        | "dnt"
                        | "sec-gpc"
                        | "accept-charset"
                        | "last-event-id"
                        | "cdn-loop"
                        | "x-original-forwarded-for"
                        | "x-scheme"
                        | "x-azure-ref"
                        | "sentry-trace"
                        | "save-data"
                        | "dpr"
                        | "true-client-ip"
                        | "x-amzn-trace-id"
                        | "x-cloud-trace-context"
                        | "x-b3-traceid"
                        | "x-b3-spanid"
                        | "x-b3-parentspanid"
                        | "x-b3-sampled"
                        | "x-b3-flags"
                        | "b3"
                        | "expect"
                ) && ![
                    "x-forwarded-",
                    "cf-",
                    "x-amz-cf-",
                    "cloudfront-",
                    "x-envoy-",
                    "sec-",
                ]
                .iter()
                .any(|prefix| key.as_str().starts_with(prefix))
                    && !self
                        .fields
                        .values()
                        .any(|loc| matches!(loc,Location::Header(h) if h==key))
                {
                    return Err(extra("header"));
                }
            }
        }
        if self.strict_sources.contains("cookie") {
            for line in headers.get_all(header::COOKIE) {
                for part in line.to_str().map_err(|_| extra("cookie"))?.split(';') {
                    let (key, _) = part.trim().split_once('=').ok_or_else(|| extra("cookie"))?;
                    if !self
                        .fields
                        .values()
                        .any(|loc| matches!(loc,Location::Cookie(k) if k==key))
                    {
                        return Err(extra("cookie"));
                    }
                }
            }
        }
        for (name, location) in &self.fields {
            let repeated = self.repeated.contains(name);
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
                    Some(value @ Value::String(_)) if repeated => Some(Value::Array(vec![value])),
                    Some(value @ Value::String(_)) => Some(value),
                    Some(value @ Value::Array(_)) if repeated => Some(value),
                    Some(_) => return Err(duplicate()),
                    None => None,
                },
                // The ASGI adapter already checked this configured authority.
                // Leave the internal Host unchanged for the native origin gate.
                Location::Header(key) if key == header::HOST && self.external_host.is_some() => {
                    self.external_host.clone().map(Value::String)
                }
                Location::Header(key) if repeated => {
                    let mut values = Vec::new();
                    // Browsers and intermediaries may combine repeated field
                    // lines. OpenAPI's simple array serialization uses commas.
                    for line in headers.get_all(key) {
                        for value in line.to_str().map_err(|_| invalid())?.split(',') {
                            if values.len() >= hug_core::MAX_ITEMS {
                                return Err(invalid());
                            }
                            values.push(Value::String(value.trim().into()));
                        }
                    }
                    (!values.is_empty()).then_some(Value::Array(values))
                }
                Location::Header(key) => {
                    let mut values = headers.get_all(key).iter();
                    let value = values.next();
                    if values.next().is_some() {
                        return Err(duplicate());
                    }
                    value
                        .map(|value| {
                            value
                                .to_str()
                                .map(|v| Value::String(v.into()))
                                .map_err(|_| invalid())
                        })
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
                            value = Some(Value::String(raw.to_owned()));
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
                captures.insert(name.clone(), value);
            }
        }
        if let Some(body) = body {
            for name in &self.flexible {
                if let Some(value) = query.remove(name) {
                    let repeated = self.repeated.contains(name);
                    if body.contains_key(name)
                        || captures.contains_key(name)
                        || (value.is_array() && !repeated)
                    {
                        query.insert(name.clone(), value);
                        return Err(FieldError {
                            field: name.clone(),
                            code: "duplicate_source",
                            message: "Supply this value in only one location.".into(),
                        });
                    }
                    let value = if repeated && value.is_string() {
                        Value::Array(vec![value])
                    } else {
                        value
                    };
                    captures.insert(name.clone(), value);
                }
            }
        }
        Ok(())
    }
}

impl super::Site {
    pub(super) fn gathered_query(&self, captures: &Inputs) -> Vec<String> {
        let locations = &self.app.http_inputs;
        if locations.flexible.is_empty() {
            return Vec::new();
        }
        captures
            .keys()
            .filter(|name| locations.flexible.contains(*name))
            .cloned()
            .collect()
    }

    pub(super) fn binding_errors(
        &self,
        method: &str,
        issues: hug_core::Errors,
        query: &[String],
    ) -> super::Response {
        use axum::{http::StatusCode, response::IntoResponse, Json};
        use serde_json::json;
        let locations = &self.app.http_inputs;
        let status = if locations.validation_detail {
            StatusCode::UNPROCESSABLE_ENTITY
        } else {
            StatusCode::BAD_REQUEST
        };
        let errors: Vec<_> = issues
            .into_iter()
            .map(|issue| {
                let name = issue.field.as_str();
                let root = name.split(['.', '[']).next().unwrap_or(name);
                let source = match locations.fields.get(root) {
                    _ if issue.code == "extra_forbidden" => name,
                    _ if query.iter().any(|key| key == name) => "query",
                    Some(Location::Query(_)) => "query",
                    Some(Location::Header(_)) => "header",
                    Some(Location::Cookie(_)) => "cookie",
                    None if self.path.contains(&format!("{{{root}}}")) => "path",
                    None if query.iter().any(|key| key == root) => "query",
                    None if matches!(method, "POST" | "PUT" | "PATCH") => "body",
                    None => "query",
                };
                // Identify the source before redacting private parameter names.
                let name = public_field(name);
                json!({"source":source,"field":name,"code":issue.code,"message":issue.message})
            })
            .collect();
        (status, Json(json!({"errors":errors}))).into_response()
    }
}

pub(super) fn public_field(name: &str) -> &str {
    if name.starts_with('_') {
        return "";
    }
    name.match_indices(['.', '['])
        .find(|(index, _)| name[index + 1..].starts_with('_'))
        .map_or(name, |(index, _)| &name[..index])
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn whole_body_keeps_one_argument_and_checks_nested_keys() {
        let locations = Locations {
            body: Some("order".into()),
            ..Default::default()
        };
        for bytes in [br#"{"id":1}"#.as_slice(), br#"[{"id":1}]"#, b"null"] {
            let input = locations.parse_body(bytes).unwrap();
            assert_eq!(
                json!(input),
                json!({"order":hug_core::unique_json(bytes).unwrap()})
            );
        }
        for bytes in [
            br#"[{"id":1,"id":2}]"#.as_slice(),
            br#"{"line.id":1}"#,
            b"{}{}",
        ] {
            assert!(locations.parse_body(bytes).is_err());
        }
        let named = Locations::default();
        assert_eq!(
            json!(named.parse_body(br#"{"id":1}"#).unwrap()),
            json!({"id":1})
        );
        assert!(named.parse_body(b"[]").is_err());
    }
}
