//! Only a standalone, explicitly typed file form may accept multipart data.
//! File contents remain separate from text drafts, diagnostics and JSON.
use super::{FormBody, Inputs, Shared, BODY_LIMIT};
use axum::{
    body::Bytes,
    extract::{FromRequest, Multipart, Request},
    http::{header, StatusCode},
    response::{Html, IntoResponse, Response},
};
use hug_core::Kind;
use std::collections::BTreeSet;

pub(crate) struct Upload {
    pub name: String,
    pub bytes: Bytes,
}

pub(super) enum Submitted {
    Text(String),
    Multipart(Inputs, Option<Upload>),
}

impl FromRequest<Shared> for Submitted {
    type Rejection = Response;

    async fn from_request(request: Request, site: &Shared) -> Result<Self, Self::Rejection> {
        let Some(field) = site
            .app
            .plan
            .fields
            .iter()
            .find(|f| matches!(f.kind, Kind::File { .. }))
        else {
            return FormBody::from_request(request, site)
                .await
                .map(|body| Self::Text(body.0));
        };
        let mut types = request.headers().get_all(header::CONTENT_TYPE).iter();
        let mime = types
            .next()
            .and_then(|t| t.to_str().ok())
            .and_then(|s| s.split(';').next());
        if types.next().is_some() || mime != Some("multipart/form-data") {
            return Err(StatusCode::UNSUPPORTED_MEDIA_TYPE.into_response());
        }
        // Bound the entire body, including any epilogue past the final
        // delimiter. A streaming parser can stop at that delimiter.
        let content_type = request.headers()[header::CONTENT_TYPE].clone();
        let body = Bytes::from_request(request, site).await.map_err(|error| {
            if error.status() == StatusCode::PAYLOAD_TOO_LARGE {
                (error.status(), Html(hug_render::form_too_large(BODY_LIMIT))).into_response()
            } else {
                StatusCode::BAD_REQUEST.into_response()
            }
        })?;
        let mut request = Request::new(body.into());
        request
            .headers_mut()
            .insert(header::CONTENT_TYPE, content_type);
        let form = Multipart::from_request(request, site)
            .await
            .map_err(|_| StatusCode::BAD_REQUEST.into_response())?;
        parts(form, &field.name)
            .await
            .map_err(IntoResponse::into_response)
    }
}

async fn parts(mut form: Multipart, file: &str) -> Result<Submitted, StatusCode> {
    let mut seen = BTreeSet::new();
    let mut values = Inputs::new();
    let mut upload = None;
    const BAD: StatusCode = StatusCode::BAD_REQUEST;
    while let Some(part) = form.next_field().await.map_err(|e| e.status())? {
        let name = part.name().ok_or(BAD)?.to_owned();
        if !seen.insert(name.clone()) {
            return Err(BAD);
        }
        if name == file {
            let selected = !part.file_name().ok_or(BAD)?.is_empty();
            let bytes = part.bytes().await.map_err(|e| e.status())?;
            if selected {
                upload = Some(Upload { name, bytes });
            } else if !bytes.is_empty() {
                return Err(BAD);
            }
        } else {
            if part.file_name().is_some() {
                return Err(BAD);
            }
            let bytes = part.bytes().await.map_err(|e| e.status())?;
            values.insert(name, std::str::from_utf8(&bytes).map_err(|_| BAD)?.into());
        }
    }
    Ok(Submitted::Multipart(values, upload))
}
