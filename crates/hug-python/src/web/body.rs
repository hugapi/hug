//! HTTP operations share the same bounded body extractor on every host.
//! Keep binary values out of JSON, validation errors and the text binder.
use super::{fields, header, App, HeaderMap, Inputs, Source, StatusCode, Upload};
use axum::{
    body::{Body, Bytes},
    response::{IntoResponse, Response},
};
use pyo3::{
    prelude::*,
    types::{PyBytes, PyDict, PyList},
};
use std::collections::BTreeMap;

const BAD: StatusCode = StatusCode::BAD_REQUEST;
const UNSUPPORTED: StatusCode = StatusCode::UNSUPPORTED_MEDIA_TYPE;

pub(crate) struct File {
    name: String,
    mime: Option<String>,
    data: Bytes,
}

pub(crate) enum Payload {
    Standalone(Upload),
    Raw(Bytes),
    Document(Bytes),
    Mapping(BTreeMap<String, Bytes>, Inputs),
    Files(BTreeMap<String, Vec<File>>),
}

impl Payload {
    /// Only replace the presence markers after the normal binder validates
    /// required fields, path parameters and declared input locations.
    pub(crate) fn supply(self, kwargs: &Bound<'_, PyDict>) -> PyResult<()> {
        let py = kwargs.py();
        match self {
            Self::Standalone(file) => kwargs.set_item(file.name, PyBytes::new(py, &file.bytes)),
            // Decode the original validated tokens. serde_json::Value would
            // round integers outside its signed/unsigned 64-bit range.
            Self::Document(bytes) => {
                let value = py
                    .import("json")?
                    .call_method1("loads", (PyBytes::new(py, &bytes),))?;
                kwargs.set_item("body", value)
            }
            Self::Raw(bytes) => kwargs.set_item("body", PyBytes::new(py, &bytes)),
            Self::Mapping(files, text) => {
                // No binder read these words. The application's model does.
                let body = App::kwargs(py, text, &[])?;
                for (name, bytes) in files {
                    body.set_item(name, PyBytes::new(py, &bytes))?;
                }
                kwargs.set_item("body", body)
            }
            Self::Files(fields) => {
                for (name, files) in fields {
                    let items = PyList::empty(py);
                    for part in files {
                        items.append((part.name, part.mime, PyBytes::new(py, &part.data)))?;
                    }
                    kwargs.set_item(name, items)?;
                }
                Ok(())
            }
        }
    }
}

pub(super) type Parsed = (Inputs, Source, Option<Payload>, Option<Bytes>);

pub(super) async fn parse(app: &App, headers: &HeaderMap, body: Bytes) -> Result<Parsed, Response> {
    let locations = &app.http_inputs;
    let mut types = headers.get_all(header::CONTENT_TYPE).iter();
    let content = types
        .next()
        .and_then(|v| v.to_str().ok())
        .unwrap_or_default();
    if types.next().is_some() {
        return Err(UNSUPPORTED.into_response());
    }
    if body.is_empty()
        && (locations.bodyless
            || !matches!(
                locations.body_fields.get("body").map(String::as_str),
                Some("raw" | "document")
            ))
    {
        return Ok((Inputs::new(), Source::Json, None, None));
    }
    let media = content.split(';').next().unwrap_or_default().trim();
    let mode = locations.body_fields.get("body").map(String::as_str);
    if mode == Some("raw") {
        if body.is_empty()
            && !headers.contains_key(header::CONTENT_TYPE)
            && app
                .plan
                .fields
                .iter()
                .any(|f| f.name == "body" && !f.required())
        {
            return Ok((Inputs::new(), Source::Json, None, None));
        }
        return Ok(whole(Payload::Raw(body)));
    }
    if media.eq_ignore_ascii_case("multipart/form-data") && !locations.body_fields.is_empty() {
        let parsed = multipart(app, content, body)
            .await
            .map_err(IntoResponse::into_response)?;
        return Ok(parsed);
    }
    if !locations.body_fields.is_empty() && mode != Some("document") {
        return Err(UNSUPPORTED.into_response());
    }
    if media.eq_ignore_ascii_case("application/x-www-form-urlencoded")
        && locations.max_body_size.is_some()
        && (locations.body_fields.is_empty() || mode == Some("document"))
        && (locations.form_model.is_some() || (locations.body.is_none() && app.operands.is_empty()))
    {
        let text = std::str::from_utf8(&body).map_err(|_| BAD.into_response())?;
        if percent_encoding::percent_decode_str(text)
            .decode_utf8()
            .is_err()
            || !text.is_empty()
                && text
                    .split('&')
                    .enumerate()
                    .any(|(i, pair)| i >= 64 || !pair.contains('='))
        {
            return Err(BAD.into_response());
        }
        let mut values = fields::decode(text).map_err(IntoResponse::into_response)?;
        if mode == Some("document") {
            if values.values().any(|v| !v.is_string()) {
                return Err(BAD.into_response());
            }
            return Ok(whole(Payload::Mapping(BTreeMap::new(), values)));
        }
        if !locations.allows_form(&values) {
            return Err(UNSUPPORTED.into_response());
        }
        if let Some(name) = &locations.form_model {
            let props = &app.operands[name]
                .record
                .as_ref()
                .ok_or_else(|| BAD.into_response())?["properties"];
            for (field, value) in &mut values {
                let repeated = props[field]["type"] == "array"
                    || props[field]["anyOf"]
                        .as_array()
                        .is_some_and(|cases| cases.iter().any(|case| case["type"] == "array"));
                if repeated && value.is_string() {
                    *value = serde_json::Value::Array(vec![value.take()]);
                } else if value.is_array() && !repeated {
                    return Err(BAD.into_response());
                }
            }
            return Ok((
                Inputs::from([(name.clone(), serde_json::json!(values))]),
                Source::Json,
                None,
                None,
            ));
        }
        fields::normalize(&app.plan, &mut values, false).map_err(IntoResponse::into_response)?;
        // Only URL-encoded forms treat an empty scalar checkbox as false.
        for field in &app.plan.fields {
            if field.kind == hug_core::Kind::Boolean
                && values.get(&field.name).and_then(serde_json::Value::as_str) == Some("")
            {
                values.insert(field.name.clone(), false.into());
            }
        }
        return Ok((values, Source::Query, None, None));
    }
    let json = media.eq_ignore_ascii_case("application/json")
        || media
            .to_ascii_lowercase()
            .strip_prefix("application/")
            .is_some_and(|suffix| suffix.ends_with("+json") && suffix.len() > 5);
    if locations.form_only || !json {
        return Err(UNSUPPORTED.into_response());
    }
    if mode == Some("document") {
        hug_core::unique_document(&body).map_err(|_| BAD.into_response())?;
        return Ok(whole(Payload::Document(body)));
    }
    locations.parse_body(&body)
        .map(|input| (input, Source::Json, None, (!app.operands.is_empty()).then_some(body)))
        .map_err(|error| {
            let expected = if locations.body.is_some() { "value" } else { "object" };
            let message = if error.to_string().starts_with("number out of range") {
                "JSON number is outside the supported range.".to_owned()
            } else {
                format!("Expected one JSON {expected} with unique field names. Use nested objects instead of dotted keys.")
            };
            (BAD, axum::Json(
                serde_json::json!({"errors":[{"source":"body","field":"","code":"invalid_json","message":message}]})
            )).into_response()
        })
}

fn whole(payload: Payload) -> Parsed {
    (
        Inputs::from([("body".into(), "".into())]),
        Source::Query,
        Some(payload),
        None,
    )
}

async fn multipart(app: &App, content: &str, body: Bytes) -> Result<Parsed, StatusCode> {
    let locations = &app.http_inputs;
    if content.len() > 256 {
        return Err(BAD);
    }
    let boundary = multer::parse_boundary(content).map_err(|_| BAD)?;
    if boundary.is_empty() || boundary.len() > 70 {
        return Err(BAD);
    }
    // Bytes was read with the route's limit, including multipart headers and
    // any epilogue a streaming parser would leave unread.
    let mut parts = multer::Multipart::new(Body::from(body).into_data_stream(), boundary);
    let mapping = matches!(
        locations.body_fields.get("body").map(String::as_str),
        Some("document")
    );
    let mut values = Inputs::new();
    let mut files: BTreeMap<String, Vec<File>> = BTreeMap::new();
    let mut binary = BTreeMap::new();
    let mut count = 0;
    while let Some(part) = parts.next_field().await.map_err(|_| BAD)? {
        count += 1;
        let name = part.name().filter(|s| !s.is_empty()).ok_or(BAD)?.to_owned();
        let headers = part.headers();
        if count > 32
            || headers.contains_key("content-transfer-encoding")
            || headers.get_all(header::CONTENT_TYPE).iter().count() > 1
            || headers.get_all(header::CONTENT_DISPOSITION).iter().count() != 1
            || !headers[header::CONTENT_DISPOSITION]
                .as_bytes()
                .split(|b| *b == b';')
                .next()
                .is_some_and(|s| s.trim_ascii().eq_ignore_ascii_case(b"form-data"))
            || part
                .content_type()
                .is_some_and(|mime| mime.type_() == "multipart")
        {
            return Err(BAD);
        }
        let kind = locations.body_fields.get(&name).map(String::as_str);
        if mapping && (values.contains_key(&name) || binary.contains_key(&name)) {
            return Err(BAD);
        }
        if let Some(filename) = part.file_name().map(str::to_owned) {
            if mapping {
                binary.insert(name, part.bytes().await.map_err(|_| BAD)?);
                continue;
            }
            if !matches!(kind, Some("file" | "files" | "bytes" | "byte_list"))
                || (matches!(kind, Some("file" | "bytes")) && files.contains_key(&name))
            {
                return Err(BAD);
            }
            let mime = part.content_type().map(ToString::to_string);
            let data = part.bytes().await.map_err(|_| BAD)?;
            if filename.is_empty() {
                if data.is_empty() {
                    continue;
                }
                return Err(BAD);
            }
            values.insert(name.clone(), "".into());
            files.entry(name).or_default().push(File {
                name: filename,
                mime,
                data,
            });
        } else {
            if !mapping && kind.is_some() {
                return Err(BAD);
            }
            let data = part.bytes().await.map_err(|_| BAD)?;
            let text = std::str::from_utf8(&data).map_err(|_| BAD)?;
            fields::append(&mut values, name, text.to_owned())?;
        }
    }
    if mapping {
        Ok(whole(Payload::Mapping(binary, values)))
    } else {
        fields::normalize(&app.plan, &mut values, false)?;
        Ok((values, Source::Query, Some(Payload::Files(files)), None))
    }
}
