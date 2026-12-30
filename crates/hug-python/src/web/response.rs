//! Separate the HTTP adapter's envelope from ordinary projected JSON data.
use axum::{
    body::{Body, Bytes},
    http::{header, HeaderMap, HeaderName, HeaderValue, Method, StatusCode},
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
    File(Bytes),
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
    let (status, entries, encoding, body): (u16, Vec<(String, String)>, String, Bound<'_, PyAny>) =
        value.extract()?;
    let status = StatusCode::from_u16(status).map_err(|_| invalid())?;
    let mut headers = HeaderMap::new();
    for (name, text) in entries {
        let name = HeaderName::try_from(name).map_err(|_| invalid())?;
        let value = HeaderValue::try_from(text).map_err(|_| invalid())?;
        headers.try_append(name, value).map_err(|_| invalid())?;
    }
    let payload = match encoding.as_str() {
        "json" => Payload::Json(crate::projected(&body)?),
        "bytes" => Payload::Bytes(body.extract()?),
        "file" => Payload::File(Bytes::from(body.extract::<Vec<u8>>()?)),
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
                    Payload::File(data) => {
                        let mut response = data.clone().into_response();
                        response.extensions_mut().insert(Download(data));
                        response
                    }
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

// Only an actual FileResponse carries this marker. Hold a cheap reference to
// its already checked bytes until we know whether the GET requests a range.
#[derive(Clone)]
struct Download(Bytes);

pub(super) fn file_range(method: &Method, request: &HeaderMap, response: &mut Response) {
    let Some(Download(data)) = response.extensions_mut().remove::<Download>() else {
        return;
    };
    if response.status() != StatusCode::OK || !matches!(*method, Method::GET | Method::HEAD) {
        return;
    }
    response
        .headers_mut()
        .insert(header::ACCEPT_RANGES, HeaderValue::from_static("bytes"));
    if method != Method::GET || request.get_all(header::RANGE).iter().count() != 1 {
        return;
    }
    if let Some(validator) = request.get(header::IF_RANGE) {
        // Dates and weak validators cannot establish byte-for-byte identity.
        let [b'"', tag @ .., b'"'] = validator.as_bytes() else {
            return;
        };
        if request.get_all(header::IF_RANGE).iter().count() != 1
            || tag.iter().any(|&b| b == b'"' || !b.is_ascii_graphic())
            || response.headers().get(header::ETAG) != Some(validator)
        {
            return;
        }
    }
    let Some((unit, spec)) = request[header::RANGE]
        .to_str()
        .ok()
        .and_then(|v| v.split_once('='))
    else {
        return;
    };
    if !unit.eq_ignore_ascii_case("bytes") || spec.contains(',') {
        return;
    }
    let len = data.len();
    let content_range = match byte_range(spec, len) {
        Ok(Some((first, last))) => {
            *response.status_mut() = StatusCode::PARTIAL_CONTENT;
            *response.body_mut() = Body::from(data.slice(first..=last));
            format!("bytes {first}-{last}/{len}")
        }
        Err(()) => return,
        Ok(None) => {
            *response.status_mut() = StatusCode::RANGE_NOT_SATISFIABLE;
            *response.body_mut() = Body::empty();
            response.headers_mut().remove(header::CONTENT_DISPOSITION);
            response.headers_mut().remove(header::CONTENT_TYPE);
            format!("bytes */{len}")
        }
    };
    response.headers_mut().insert(
        header::CONTENT_RANGE,
        HeaderValue::try_from(content_range).expect("ASCII range"),
    );
}

// Invalid syntax leaves the complete response intact. Only a valid range
// with no overlap returns 416.
fn byte_range(spec: &str, len: usize) -> Result<Option<(usize, usize)>, ()> {
    fn number(value: &str) -> Result<usize, ()> {
        if value.is_empty() || !value.bytes().all(|b| b.is_ascii_digit()) {
            return Err(());
        }
        Ok(value.parse().unwrap_or(usize::MAX))
    }
    let (start, end) = spec.split_once('-').ok_or(())?;
    let (first, last) = if start.is_empty() {
        (len.saturating_sub(number(end)?), usize::MAX)
    } else {
        let first = number(start)?;
        let last = if end.is_empty() {
            usize::MAX
        } else {
            number(end)?
        };
        if last < first {
            return Err(());
        }
        (first, last)
    };
    Ok((first < len).then(|| (first, last.min(len - 1))))
}
