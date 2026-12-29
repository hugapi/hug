//! Separate the HTTP adapter's envelope from ordinary projected JSON data.
use axum::{
    http::{HeaderMap, HeaderName, HeaderValue, StatusCode},
    response::{IntoResponse, Response},
    Json,
};
use pyo3::{exceptions::PyValueError, prelude::*, types::PyTuple};

pub(super) enum Output {
    Json(serde_json::Value),
    Envelope(StatusCode, HeaderMap, Payload),
}

pub(super) enum Payload {
    Json(serde_json::Value),
    Text(String),
    Bytes(Vec<u8>),
    Empty,
}

pub(super) fn decode(value: &Bound<'_, PyAny>) -> PyResult<(Output, Option<Py<PyAny>>)> {
    // Only the HTTP adapter can emit tuples. Keep the scheduler out of
    // serde and defer it until the request future accepts the result.
    if let Ok(pair) = value.cast_exact::<PyTuple>() {
        if pair.len() == 2 {
            let (envelope, schedule): (Bound<'_, PyTuple>, Py<PyAny>) = pair.extract()?;
            return Ok((decode_body(&envelope)?, Some(schedule)));
        }
    }
    Ok((decode_body(value)?, None))
}

fn decode_body(value: &Bound<'_, PyAny>) -> PyResult<Output> {
    if !value.is_exact_instance_of::<PyTuple>() {
        return crate::projected(value).map(Output::Json);
    }
    let invalid = || PyValueError::new_err("Invalid HTTP response metadata.");
    let (status, entries, encoding, body): (
        u16,
        std::collections::HashMap<String, String>,
        String,
        Bound<'_, PyAny>,
    ) = value.extract()?;
    let status = StatusCode::from_u16(status).map_err(|_| invalid())?;
    let mut headers = HeaderMap::new();
    for (name, text) in entries {
        let name = HeaderName::try_from(name).map_err(|_| invalid())?;
        let value = HeaderValue::try_from(text).map_err(|_| invalid())?;
        headers.try_insert(name, value).map_err(|_| invalid())?;
    }
    let payload = match encoding.as_str() {
        "json" => Payload::Json(crate::projected(&body)?),
        "bytes" => Payload::Bytes(body.extract()?),
        "text" => Payload::Text(body.extract()?),
        "empty" => Payload::Empty,
        _ => return Err(invalid()),
    };
    Ok(Output::Envelope(status, headers, payload))
}

impl IntoResponse for Output {
    fn into_response(self) -> Response {
        match self {
            Self::Json(value) => Json(value).into_response(),
            Self::Envelope(status, headers, payload) => {
                let mut result = match payload {
                    Payload::Json(value) => Json(value).into_response(),
                    Payload::Bytes(data) => data.into_response(),
                    Payload::Text(text) => text.into_response(),
                    Payload::Empty => ().into_response(),
                };
                *result.status_mut() = status;
                result.headers_mut().extend(headers);
                result
            }
        }
    }
}
