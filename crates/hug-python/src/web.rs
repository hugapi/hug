//! One loopback listener for the selected function. Never expose sibling routes.
mod admission;
pub(crate) mod assets;
mod body;
pub(crate) use body::Payload;
mod cancel;
#[cfg_attr(windows, path = "web/windows_control.rs")]
mod control;
mod docs;
mod drain;
pub(super) mod fields;
pub(crate) use cancel::cancelled;
pub(crate) use control::prepare_dev;
pub(crate) mod inputs;
mod origin;
use origin::Origin;
#[cfg(unix)]
pub(crate) mod socket;
#[cfg(unix)]
mod start;
#[cfg(unix)]
pub(crate) use start::start;
mod pages;
mod paths;
pub(crate) mod profile;
pub(crate) mod pwa;
mod response;
pub(crate) mod stream;
mod telemetry;
mod upload;
pub(crate) mod websocket;
use super::{projected, App};
use admission::Capacity;
use axum::{
    extract::{DefaultBodyLimit, FromRequest, Request, State},
    http::{header, HeaderMap, StatusCode},
    middleware::{self, Next},
    response::{Html, IntoResponse, Response},
    routing::{self, get, MethodRouter},
    Router,
};
use hug_core::{Inputs, Source};
use hug_render::{expired, presented_form, FormState};
use pyo3::Python;
use std::{
    collections::BTreeMap,
    io::{self, Write},
    sync::{atomic::Ordering, Arc, Mutex},
    time::{Duration, Instant},
};
use subtle::ConstantTimeEq;
use upload::Submitted;
pub(crate) use upload::Upload;

const BODY_LIMIT: usize = 64 * 1024;
const DOCUMENT_POLICY: &str = "default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'";
type Fields = BTreeMap<String, String>;
type Shared = Arc<Site>;
struct Session {
    created: Instant,
    token: String,
    page: pages::State,
    form_actor: Option<String>,
}
struct Site {
    patterns: Arc<[String]>,
    asset_prefixes: Arc<[String]>,
    page_paths: Arc<std::collections::BTreeSet<String>>,
    app: App,
    origin: Origin,
    path: String,
    cookie: String,
    sessions: Mutex<BTreeMap<String, Session>>,
    capacity: Arc<Capacity>,
    profile: Option<Arc<profile::Route>>,
    shutdown: cancel::Flag,
}

type Slot = (Option<profile::Active>, tokio::sync::OwnedSemaphorePermit);

impl Site {
    fn quiet_errors(&self) -> bool {
        // File decoders can put samples of the uploaded bytes in an
        // exception message. Do not print those messages even on loopback.
        self.origin.secure
            || !self.app.http_inputs.is_empty()
            || !self.app.http_inputs.body_fields.is_empty()
            || self.app.form_identity.is_some()
            || self.path.contains('{')
            || self.profile.is_some()
            || self.app.telemetry.is_some()
            || self
                .app
                .plan
                .fields
                .iter()
                .any(|f| matches!(f.kind, hug_core::Kind::File { .. }))
    }

    fn session_cookie(&self, id: &str) -> String {
        let secure = if self.origin.secure { "; Secure" } else { "" };
        format!(
            "{}{id}; Path=/; HttpOnly; SameSite=Strict{secure}",
            self.cookie
        )
    }

    fn measure<T>(&self, method: &str, stage: &'static str, operation: impl FnOnce() -> T) -> T {
        let Some(profile) = &self.profile else {
            return operation();
        };
        let start = Instant::now();
        let result = operation();
        profile.sample(method, stage, start.elapsed());
        result
    }
}

fn nonce() -> io::Result<String> {
    let mut bytes = [0_u8; 32];
    getrandom::fill(&mut bytes).map_err(|e| io::Error::other(e.to_string()))?;
    Ok(bytes.iter().map(|byte| format!("{byte:02x}")).collect())
}

fn header_value<'a>(headers: &'a HeaderMap, name: &str) -> Option<&'a str> {
    headers.get(name)?.to_str().ok()
}

pub(super) type Context = Arc<pyo3::Py<pyo3::PyAny>>;
pub(super) type RequestData = (String, Vec<(String, String)>, Option<Context>);
struct Caller {
    authorization: Option<String>,
    request: Option<RequestData>,
}
impl From<Option<String>> for Caller {
    fn from(authorization: Option<String>) -> Self {
        Self {
            authorization,
            request: None,
        }
    }
}
fn credential(
    site: &Site,
    headers: &HeaderMap,
    path: &str,
    context: Option<axum::Extension<Context>>,
) -> Result<Caller, StatusCode> {
    if let Some(version) = &site.app.http_inputs.version {
        if headers
            .get_all("x-api-version")
            .iter()
            .any(|value| value.as_bytes() != version.as_bytes())
        {
            return Err(StatusCode::BAD_REQUEST);
        }
    }
    let mut caller = Caller::from(authorization(headers)?);
    if site.app.http_inputs.request {
        let mut fields = Vec::new();
        for name in headers.keys() {
            // Negotiation alone must not change validation of unrelated headers.
            if site.app.http_inputs.accept_only && name != header::ACCEPT {
                continue;
            }
            let mut values = headers.get_all(name).iter();
            let mut combined = values
                .next()
                .ok_or(StatusCode::BAD_REQUEST)?
                .to_str()
                .map_err(|_| StatusCode::BAD_REQUEST)?
                .to_owned();
            for value in values {
                if name != header::ACCEPT && !site.app.http_inputs.repeated_header(name) {
                    return Err(StatusCode::BAD_REQUEST);
                }
                combined.push_str(", ");
                combined.push_str(value.to_str().map_err(|_| StatusCode::BAD_REQUEST)?);
            }
            fields.push((name.to_string(), combined));
        }
        caller.request = Some((path.to_owned(), fields, context.map(|ext| ext.0)));
    }
    if site.app.http_inputs.api_key && caller.authorization.is_some() {
        return Err(StatusCode::BAD_REQUEST);
    }
    Ok(caller)
}

fn authorization(headers: &HeaderMap) -> Result<Option<String>, StatusCode> {
    if headers.get_all(header::AUTHORIZATION).iter().count() > 1 {
        return Err(StatusCode::BAD_REQUEST);
    }
    headers
        .get(header::AUTHORIZATION)
        .map(|h| {
            h.to_str()
                .map(str::to_owned)
                .map_err(|_| StatusCode::BAD_REQUEST)
        })
        .transpose()
}

fn application_error(py: Python<'_>, error: pyo3::PyErr, quiet: bool) -> StatusCode {
    if cancelled() {
        return StatusCode::REQUEST_TIMEOUT;
    }
    if error.is_instance_of::<pyo3::exceptions::PyPermissionError>(py) {
        StatusCode::FORBIDDEN
    } else {
        // PyErr::print delegates to CPython, which exits the process for
        // SystemExit. An exception from a callback must stay request-local.
        if quiet
            || error.is_instance_of::<pyo3::exceptions::PySystemExit>(py)
            || error.is_instance_of::<pyo3::exceptions::PyKeyboardInterrupt>(py)
        {
            eprintln!("Hug: application callback failed.");
        } else {
            error.print(py);
        }
        StatusCode::INTERNAL_SERVER_ERROR
    }
}

// Windows may reset a connection closed with unread request data. Drain
// small rejected bodies without parsing them or waiting indefinitely.
async fn drain_rejected(request: axum::extract::Request) {
    let _ = tokio::time::timeout(
        Duration::from_millis(500),
        axum::body::to_bytes(request.into_body(), BODY_LIMIT),
    )
    .await;
}

#[derive(Clone)]
struct Unmatched;

async fn unknown_route(
    request: axum::extract::Request,
    origin: Origin,
    navigation: Option<Arc<docs::Navigation>>,
    redirects: Arc<Vec<(String, String)>>,
) -> Response {
    let path = request.uri().path();
    if path != "/" && !path.contains("//") && !path.contains('\\') && !redirects.is_empty() {
        let other = path
            .strip_suffix('/')
            .map(str::to_owned)
            .unwrap_or_else(|| format!("{path}/"));
        if let Some((_, prefix)) = redirects.iter().find(|(template, _)| {
            template == &other
                || (template.contains('{') && paths::values(template, &other).is_ok())
        }) {
            let accepted = origin.accepts(request.headers());
            let query = request
                .uri()
                .query()
                .map(|q| format!("?{q}"))
                .unwrap_or_default();
            let location = format!("{prefix}{other}{query}");
            drain_rejected(request).await;
            if !accepted {
                return StatusCode::FORBIDDEN.into_response();
            }
            return axum::response::Redirect::temporary(&location).into_response();
        }
    }
    let page = navigation
        .as_ref()
        .and_then(|nav| nav.response(&request, &origin));
    drain_rejected(request).await;
    let mut response = page.unwrap_or_else(|| StatusCode::NOT_FOUND.into_response());
    if response.status() == StatusCode::NOT_FOUND {
        response.extensions_mut().insert(Unmatched);
    }
    response
}

#[derive(Clone, Copy)]
struct BeforeRouting(Instant);

async fn protect(
    State(site): State<Shared>,
    request: axum::extract::Request,
    next: Next,
) -> Response {
    if !site.origin.accepts(request.headers()) {
        drain_rejected(request).await;
        return StatusCode::FORBIDDEN.into_response();
    }
    if paths::shadows_literal(&site.path, request.uri().path(), &site.patterns) {
        drain_rejected(request).await;
        return StatusCode::BAD_REQUEST.into_response();
    }
    let sample = site.profile.as_ref().map(|p| {
        let routing = request.extensions().get::<BeforeRouting>().copied();
        let now = Instant::now();
        let start = routing.map_or(now, |stamp| stamp.0);
        if routing.is_some() {
            p.sample(
                request.method().as_str(),
                "routing",
                now.duration_since(start),
            );
        }
        (p, request.method().clone(), start)
    });
    let head = request.method() == axum::http::Method::HEAD;
    let mut response = if let Some(hook) = &site.app.telemetry {
        let method = profile::method_key(request.method().as_str());
        let parent = request
            .headers()
            .get("traceparent")
            .and_then(|v| v.to_str().ok())
            .filter(|s| s.len() == 55)
            .map(str::to_owned);
        telemetry::observe(hook, method, &site.path, parent, next.run(request)).await
    } else {
        next.run(request).await
    };
    if let Some((profile, method, started)) = sample {
        profile.finish(
            method.as_str(),
            response.status().as_u16(),
            started.elapsed(),
        );
    }
    // Decoding can fail before binding. Keep these errors readable by generated clients.
    if !head
        && response.status() == StatusCode::BAD_REQUEST
        && !response.headers().contains_key(header::CONTENT_TYPE)
        && axum::body::HttpBody::is_end_stream(response.body())
    {
        *response.body_mut() = axum::body::Body::from(
            r#"{"errors":[{"source":"request","field":"","code":"invalid_request","message":"Invalid request arguments."}]}"#,
        );
        response.headers_mut().remove(header::CONTENT_LENGTH);
        response.headers_mut().insert(
            header::CONTENT_TYPE,
            header::HeaderValue::from_static("application/json"),
        );
    }
    let headers = response.headers_mut();
    headers.insert(
        header::CACHE_CONTROL,
        header::HeaderValue::from_static("no-store"),
    );
    headers
        .entry(header::CONTENT_SECURITY_POLICY)
        .or_insert(header::HeaderValue::from_static(DOCUMENT_POLICY));
    response
}

fn session_id<'a>(headers: &'a HeaderMap, cookie: &str) -> Option<&'a str> {
    header_value(headers, "cookie")?
        .split(';')
        .find_map(|v| v.trim().strip_prefix(cookie))
}
const LIFETIME: Duration = Duration::from_secs(1800);
const SESSION_LIMIT: usize = 512;

fn wants_html(headers: &HeaderMap) -> bool {
    header_value(headers, "accept")
        .and_then(|value| value.split(',').next())
        .is_some_and(|media| {
            let mut parts = media.split(';');
            parts
                .next()
                .is_some_and(|mime| mime.trim().eq_ignore_ascii_case("text/html"))
                && parts
                    .filter_map(|p| p.trim().split_once('='))
                    .all(|(k, v)| {
                        !k.trim().eq_ignore_ascii_case("q")
                            || v.trim().parse::<f32>().is_ok_and(|q| q > 0. && q <= 1.)
                    })
        })
}

fn session_failure(headers: &HeaderMap, status: StatusCode) -> Result<Response, StatusCode> {
    if status == StatusCode::SERVICE_UNAVAILABLE && wants_html(headers) {
        Ok((status, Html(hug_render::page_unavailable())).into_response())
    } else {
        Err(status)
    }
}

// Document navigation can recover via a fresh GET. Machine requests and
// partial updates keep their status-only response.
fn document_failure(headers: &HeaderMap, status: StatusCode) -> Result<Response, StatusCode> {
    if !wants_html(headers)
        || headers.contains_key("x-hug-table")
        || headers.contains_key("x-hug-form")
    {
        return Err(status);
    }
    let html = match status {
        StatusCode::FORBIDDEN => hug_render::page_access_required(),
        StatusCode::CONFLICT => hug_render::page_changed(),
        _ => return Err(status),
    };
    Ok((status, Html(html)).into_response())
}

fn session(
    site: &Site,
    headers: &HeaderMap,
    actor: Option<String>,
) -> Result<(String, String), StatusCode> {
    let mut sessions = site
        .sessions
        .lock()
        .map_err(|_| StatusCode::INTERNAL_SERVER_ERROR)?;
    sessions.retain(|_, session| {
        session.page.expire();
        session.created.elapsed() < LIFETIME
    });
    let id = match session_id(headers, &site.cookie).filter(|id| sessions.contains_key(*id)) {
        Some(id) => id.to_owned(),
        None => {
            if sessions.len() >= SESSION_LIMIT {
                return Err(StatusCode::SERVICE_UNAVAILABLE);
            }
            let id = nonce().map_err(|_| StatusCode::INTERNAL_SERVER_ERROR)?;
            let token = nonce().map_err(|_| StatusCode::INTERNAL_SERVER_ERROR)?;
            sessions.insert(
                id.clone(),
                Session {
                    created: Instant::now(),
                    token,
                    page: pages::State::default(),
                    form_actor: actor.clone(),
                },
            );
            id
        }
    };
    let current = sessions.get_mut(&id).ok_or(StatusCode::FORBIDDEN)?;
    if current.form_actor != actor {
        current.token = nonce().map_err(|_| StatusCode::INTERNAL_SERVER_ERROR)?;
        current.form_actor = actor;
    }
    let token = current.token.clone();
    Ok((id, token))
}

// Authenticate before showing any field, validation message or draft.
// Never hold the session lock while running application code.
async fn form_actor(
    site: &Shared,
    headers: &HeaderMap,
    method: &'static str,
) -> Result<Option<String>, StatusCode> {
    if site.app.form_identity.is_none() {
        return Ok(None);
    }
    let auth = authorization(headers)?;
    site.clone()
        .blocking(method, "identity", move |worker| {
            let provider = worker
                .app
                .form_identity
                .as_ref()
                .ok_or(StatusCode::FORBIDDEN)?;
            Python::attach(|py| {
                provider
                    .call1(py, (auth,))
                    .and_then(|actor| actor.extract::<String>(py))
                    .map(Some)
                    .map_err(|error| application_error(py, error, true))
            })
        })
        .await
}

fn access_required(site: &Site) -> Response {
    (
        StatusCode::FORBIDDEN,
        Html(hug_render::access_required(&site.path)),
    )
        .into_response()
}

async fn show(
    State(site): State<Shared>,
    headers: HeaderMap,
    uri: axum::http::Uri,
) -> Result<Response, StatusCode> {
    let actor = match form_actor(&site, &headers, "GET").await {
        Err(StatusCode::FORBIDDEN) => return Ok(access_required(&site)),
        result => result?,
    };
    let values = match uri.query().and_then(|s| s.strip_prefix("example=")) {
        None => Inputs::new(),
        Some(raw) => raw
            .parse::<usize>()
            .ok()
            .and_then(|n| site.app.presentation.example_inputs(n))
            .ok_or(StatusCode::NOT_FOUND)?,
    };
    let (id, token) = match session(&site, &headers, actor) {
        Ok(pair) => pair,
        Err(status) => return session_failure(&headers, status),
    };
    let html = site.measure("GET", "render", || {
        presented_form(
            &site.app.plan,
            &FormState {
                token: &token,
                values: &values,
                edit: None,
                errors: &Fields::new(),
                codes: &BTreeMap::new(),
                result: None,
            },
            &site.path,
            &site.app.presentation,
            None,
        )
    });
    Ok(([(header::SET_COOKIE, site.session_cookie(&id))], Html(html)).into_response())
}

fn submission(
    site: &Site,
    headers: &HeaderMap,
    body: &str,
) -> Result<(String, String, Inputs), StatusCode> {
    let mime = header_value(headers, "content-type")
        .unwrap_or("")
        .split(';')
        .next()
        .unwrap_or("");
    if mime != "application/x-www-form-urlencoded" {
        return Err(StatusCode::UNSUPPORTED_MEDIA_TYPE);
    }
    verify_form(site, headers, fields::decode(body)?)
}

fn verify_form(
    site: &Site,
    headers: &HeaderMap,
    mut values: Inputs,
) -> Result<(String, String, Inputs), StatusCode> {
    let Some(serde_json::Value::String(token)) = values.remove("_hug_csrf") else {
        return Err(StatusCode::FORBIDDEN);
    };
    let id = session_id(headers, &site.cookie).unwrap_or_default();
    let valid = site
        .sessions
        .lock()
        .map_err(|_| StatusCode::INTERNAL_SERVER_ERROR)?
        .get(id)
        .is_some_and(|session| {
            session.created.elapsed() < LIFETIME
                && bool::from(session.token.as_bytes().ct_eq(token.as_bytes()))
        });
    if !valid {
        return Err(StatusCode::FORBIDDEN);
    }
    Ok((id.to_owned(), token, values))
}

// Keep Axum's bounded extraction. Only form routes add browser recovery
// to a size rejection, before decoding values or calling Python.
struct FormBody(String);

impl FromRequest<Shared> for FormBody {
    type Rejection = Response;

    async fn from_request(request: Request, site: &Shared) -> Result<Self, Self::Rejection> {
        match String::from_request(request, site).await {
            Ok(body) => Ok(Self(body)),
            Err(error) if error.status() == StatusCode::PAYLOAD_TOO_LARGE => {
                Err((error.status(), Html(hug_render::form_too_large(BODY_LIMIT))).into_response())
            }
            Err(error) => Err(error.into_response()),
        }
    }
}

async fn submit(
    State(site): State<Shared>,
    headers: HeaderMap,
    body: Submitted,
) -> Result<Response, StatusCode> {
    let (submitted, upload) = match body {
        Submitted::Text(body) => (submission(&site, &headers, &body), None),
        Submitted::Multipart(values, upload) => (verify_form(&site, &headers, values), upload),
    };
    let (id, token, mut values) = match submitted {
        Ok(valid) => valid,
        Err(StatusCode::FORBIDDEN) => {
            return Ok((StatusCode::FORBIDDEN, Html(expired(&site.path))).into_response())
        }
        Err(error) => return Err(error),
    };
    let actor = match form_actor(&site, &headers, "POST").await {
        Err(StatusCode::FORBIDDEN) => return Ok(access_required(&site)),
        result => result?,
    };
    if actor.is_some() {
        // A concurrent GET may rotate the token during the identity check.
        let current = site
            .sessions
            .lock()
            .map_err(|_| StatusCode::INTERNAL_SERVER_ERROR)?
            .get(&id)
            .filter(|entry| entry.token == token && entry.created.elapsed() < LIFETIME)
            .map(|entry| entry.form_actor == actor);
        match current {
            Some(true) => {}
            Some(false) => return Ok(access_required(&site)),
            None => return Ok((StatusCode::FORBIDDEN, Html(expired(&site.path))).into_response()),
        }
    }
    let edit = fields::edit(&site.app.plan, &mut values)?;
    let bound = edit.is_none().then(|| {
        site.measure("POST", "binding", || {
            site.app.plan.bind_with_file(
                &values,
                Source::Form,
                upload.as_ref().map(|f| (f.name.as_str(), f.bytes.len())),
            )
        })
    });
    let mut codes = BTreeMap::new();
    let (status, errors, result) = match bound {
        None => (StatusCode::OK, Fields::new(), None),
        Some(Err(errors)) => {
            codes = errors.iter().map(|e| (e.field.clone(), e.code)).collect();
            (
                StatusCode::BAD_REQUEST,
                errors.into_iter().map(|e| (e.field, e.message)).collect(),
                None,
            )
        }
        Some(Ok(args)) => {
            match invoke(
                &site,
                args,
                actor.into(),
                "POST",
                upload.map(Payload::Standalone),
                projected,
            )
            .await
            {
                Ok(crate::Outcome::IncompleteLibraryResult) => {
                    return Err(StatusCode::INTERNAL_SERVER_ERROR)
                }
                Ok(crate::Outcome::Busy) => {
                    codes.insert(String::new(), "busy");
                    (
                        StatusCode::SERVICE_UNAVAILABLE,
                        Fields::from([(String::new(), crate::BUSY_MESSAGE.to_owned())]),
                        None,
                    )
                }
                Ok(crate::Outcome::Rejected(errors)) => {
                    let mut messages = Fields::new();
                    for error in errors {
                        codes.insert(error.field.clone(), error.code);
                        messages.insert(error.field, error.message);
                    }
                    (StatusCode::BAD_REQUEST, messages, None)
                }
                Ok(crate::Outcome::Success(value)) => {
                    let output = match value {
                        serde_json::Value::Array(_) | serde_json::Value::Object(_) => {
                            format!("{value:#}")
                        }
                        _ => super::display(value),
                    };
                    (StatusCode::OK, Fields::new(), Some(output))
                }
                Err(StatusCode::FORBIDDEN) => {
                    return document_failure(&headers, StatusCode::FORBIDDEN)
                }
                Err(status) => {
                    let message = if status == StatusCode::SERVICE_UNAVAILABLE {
                        "Hug is busy. This call did not start. Wait a moment before submitting again."
                    } else if site.quiet_errors() {
                        "No result was available. Verify any changes before submitting again."
                    } else {
                        "No result was available. Check the terminal for details and verify any changes before submitting again."
                    };
                    (
                        status,
                        Fields::from([(String::new(), message.to_owned())]),
                        None,
                    )
                }
            }
        }
    };
    // Give only field-correction responses a focus helper. If randomness
    // is unavailable, retain the script-free form and original policy.
    let focus_nonce = (status == StatusCode::BAD_REQUEST
        && site
            .app
            .plan
            .fields
            .iter()
            .any(|field| errors.contains_key(&field.name)))
    .then(nonce)
    .and_then(Result::ok);
    let html = site.measure("POST", "render", || {
        presented_form(
            &site.app.plan,
            &FormState {
                token: &token,
                values: &values,
                edit: edit.as_ref(),
                errors: &errors,
                codes: &codes,
                result: result.as_deref(),
            },
            &site.path,
            &site.app.presentation,
            focus_nonce.as_deref(),
        )
    });
    if let Some(nonce) = focus_nonce {
        let policy = format!("{DOCUMENT_POLICY}; script-src 'nonce-{nonce}'");
        return Ok((
            status,
            [(header::CONTENT_SECURITY_POLICY, policy)],
            Html(html),
        )
            .into_response());
    }
    Ok((status, Html(html)).into_response())
}

async fn invoke<T: Send + 'static>(
    site: &Shared,
    args: Inputs,
    auth: Caller,
    method: &'static str,
    upload: Option<Payload>,
    decode: fn(&pyo3::Bound<'_, pyo3::PyAny>) -> pyo3::PyResult<T>,
) -> Result<crate::Outcome<T>, StatusCode> {
    run_callback(site, method, move |py, app| {
        app.call_with_file(
            py,
            args,
            auth.authorization.as_deref(),
            auth.request,
            upload,
            decode,
        )
    })
    .await
}

// Both normal calls and requirements on rejected inputs own one slot
// through cleanup. The synchronous tester retains its thread-affinity option.
async fn run_callback<T: Send + 'static>(
    site: &Shared,
    method: &'static str,
    callback: impl FnOnce(Python<'_>, &App) -> pyo3::PyResult<T> + Send + 'static,
) -> Result<T, StatusCode> {
    let (permit, waiting) = site.admit(method).await.inspect_err(|_| {
        if !site.shutdown.load(Ordering::Acquire) {
            telemetry::outcome("capacity_refused");
        }
    })?;
    let trace = site
        .app
        .telemetry
        .as_ref()
        .and_then(|_| telemetry::admitted());
    let worker = site.clone();
    let deadline = site.app.timeout.map(|budget| Instant::now() + budget);
    let work = move || {
        let _permit = permit;
        worker.measure(method, "callback", || {
            Python::attach(|py| {
                let _scope = trace.as_ref().and_then(|trace| trace.enter(py));
                // A busy interpreter may outlive the budget before this task
                // gets the GIL. Do not start expired work after a timeout.
                if deadline.is_some_and(|end| Instant::now() >= end) {
                    return Err(StatusCode::GATEWAY_TIMEOUT);
                }
                callback(py, &worker.app)
                    .map_err(|e| application_error(py, e, worker.quiet_errors()))
            })
        })
    };
    // Preserve thread-bound fixture resources (for example SQLite memory
    // databases) after normal admission and binding. Timed operations always
    // need a separate worker to keep their deadline independently observable.
    if deadline.is_none() && fixture::caller_thread() {
        let result = work();
        if let Some(observation) = waiting {
            observation.finish(false);
        }
        return result;
    }
    let callback = cancel::blocking(site.shutdown.clone(), work);
    let result = if let Some(end) = deadline {
        match tokio::time::timeout_at(end.into(), callback).await {
            Ok(value) if Instant::now() < end => value,
            _ => Ok(Err(StatusCode::GATEWAY_TIMEOUT)),
        }
    } else {
        callback.await
    };
    let expired = matches!(result, Ok(Err(StatusCode::GATEWAY_TIMEOUT)));
    if expired {
        telemetry::outcome("deadline");
    }
    if let Some(observation) = waiting {
        observation.finish(expired);
    }
    result.map_err(|_| StatusCode::INTERNAL_SERVER_ERROR)?
}

pub fn serve(app: App, api: bool, open: bool, marker: Option<&str>) -> io::Result<()> {
    let (kind, path) = if api {
        ("post", format!("/{}", app.plan.name.replace('_', "-")))
    } else {
        ("ui", "/".into())
    };
    listen(
        vec![(kind.into(), path, app)],
        api,
        (open, "/".into(), 0),
        vec![],
        None,
        marker,
        BTreeMap::new(),
    )
}

pub fn listen(
    routes: Vec<(String, String, App)>,
    api: bool,
    (open, path, listen_port): (bool, String, u16),
    mounts: Vec<(String, std::path::PathBuf)>,
    profile: Option<profile::Output>,
    marker: Option<&str>,
    sockets: BTreeMap<String, pyo3::Py<pyo3::PyAny>>,
) -> io::Result<()> {
    tokio::runtime::Builder::new_current_thread()
        .enable_all()
        .build()?
        .block_on(async move {
            let port = std::env::var("HUG_INTERNAL_PORT")
                .ok()
                .map(|v| v.parse::<u16>())
                .transpose()
                .map_err(io::Error::other)?;
            #[cfg(unix)]
            let (listener, channel) = match control::take(port)? {
                Some((listener, channel)) => (listener, Some(channel)),
                None => (
                    tokio::net::TcpListener::bind(("127.0.0.1", listen_port)).await?,
                    None,
                ),
            };
            #[cfg(windows)]
            let (listener, channel) = control::take(port, listen_port).await?;
            let host = listener.local_addr()?.to_string();
            if !hug_core::route::parameters(&path).is_ok_and(|args| args.is_empty()) {
                return Err(io::Error::new(
                    io::ErrorKind::InvalidInput,
                    "Expected a fixed local page path.",
                ));
            }
            let url = format!("http://{host}{path}");
            let start = profile.is_some().then(Instant::now);
            let shutdown = cancel::Flag::default();
            let origin = Origin::local(host);
            let router = build_router(
                routes,
                api,
                mounts,
                origin.clone(),
                listener.local_addr()?.port(),
                profile.clone(),
                shutdown.clone(),
            )?;
            let router = websocket::mount(router, sockets, origin, shutdown.clone());
            if let Some(start) = start {
                eprintln!(
                    "hug profile startup router={}us",
                    start.elapsed().as_micros()
                );
            }
            #[cfg(unix)]
            let channel = channel.map(control::ready).transpose()?;
            if let Some(marker) = marker {
                // Separate even an unterminated import banner from readiness.
                println!("\n{marker}{url}");
            } else {
                println!("{url}");
            }
            io::stdout().flush()?;
            if open {
                hug_launch::open_local_page(listener.local_addr()?.port(), &path);
            }
            let stop = async move {
                if let Some(channel) = channel {
                    control::wait_for_close(channel).await;
                } else {
                    let _ = tokio::signal::ctrl_c().await;
                }
                shutdown.store(true, Ordering::Release);
            };
            if profile.is_some() {
                // Router layers run after dispatch. Stamp at the service entrance.
                use axum::ServiceExt;
                let measured = tower::ServiceBuilder::new()
                    .map_request(|mut request: axum::extract::Request| {
                        request
                            .extensions_mut()
                            .insert(BeforeRouting(Instant::now()));
                        request
                    })
                    .service(router);
                drain::serve(stop, |closed| {
                    axum::serve(listener, measured.into_make_service())
                        .with_graceful_shutdown(closed)
                })
                .await
            } else {
                drain::serve(stop, |closed| {
                    axum::serve(listener, router).with_graceful_shutdown(closed)
                })
                .await
            }
        })
}

fn collect_http(
    site: &Site,
    headers: &HeaderMap,
    query: &mut Inputs,
    body: Option<&Inputs>,
    captures: &mut Inputs,
) -> Result<(), hug_core::FieldError> {
    site.app
        .http_inputs
        .collect(headers, query, body, captures)?;
    let Some(input) = body else {
        return fields::normalize(&site.app.plan, query, false).map_err(|_| hug_core::FieldError {
            field: String::new(),
            code: "duplicate_source",
            message: "Supply scalar query parameters once.".into(),
        });
    };
    if let Some(key) = query.keys().next() {
        let code = if input.contains_key(key) || captures.contains_key(key) {
            "duplicate_source"
        } else {
            "unexpected_source"
        };
        let message = if captures.contains_key(key) {
            "Supply this value only in the path."
        } else {
            "Use a declared request parameter."
        };
        return Err(hug_core::FieldError {
            field: key.clone(),
            code,
            message: message.into(),
        });
    }
    Ok(())
}

async fn operation(
    context: Option<axum::Extension<Context>>,
    method: axum::http::Method,
    State(site): State<Shared>,
    uri: axum::http::Uri,
    headers: HeaderMap,
    axum::extract::RawQuery(raw): axum::extract::RawQuery,
    body: Result<axum::body::Bytes, axum::extract::rejection::BytesRejection>,
) -> Result<Response, StatusCode> {
    let body = body.map_err(|error| error.status())?;
    let parsed = match body::parse(&site.app, &headers, body).await {
        Ok(parsed) => parsed,
        Err(response) => return Ok(response),
    };
    let mut captures = paths::values(&site.path, uri.path())?;
    let mut query = fields::decode(raw.as_deref().unwrap_or_default())?;
    let auth = credential(&site, &headers, uri.path(), context)?;
    if let Err(issue) = collect_http(&site, &headers, &mut query, Some(&parsed.0), &mut captures) {
        return rejected_input(
            &site,
            profile::method_key(method.as_str()),
            auth,
            vec![issue],
            &query.into_keys().collect::<Vec<_>>(),
        )
        .await;
    }
    json_response(
        profile::method_key(method.as_str()),
        site,
        parsed,
        auth,
        captures,
    )
    .await
}

async fn query(
    context: Option<axum::Extension<Context>>,
    method: axum::http::Method,
    State(site): State<Shared>,
    uri: axum::http::Uri,
    headers: HeaderMap,
    axum::extract::RawQuery(raw): axum::extract::RawQuery,
    body: axum::body::Bytes,
) -> Result<Response, StatusCode> {
    if !body.is_empty() {
        return Err(StatusCode::BAD_REQUEST);
    }
    let mut input = fields::decode(raw.as_deref().unwrap_or_default())?;
    let mut captures = paths::values(&site.path, uri.path())?;
    let auth = credential(&site, &headers, uri.path(), context)?;
    if let Err(issue) = collect_http(&site, &headers, &mut input, None, &mut captures) {
        return rejected_input(
            &site,
            profile::method_key(method.as_str()),
            auth,
            vec![issue],
            &[],
        )
        .await;
    }
    let mut result = json_response(
        profile::method_key(method.as_str()),
        site,
        (input, Source::Query, None, None),
        auth,
        captures,
    )
    .await?;
    response::file_range(&method, &headers, &mut result);
    Ok(result)
}

fn query_values(site: &Site, raw: Option<String>) -> Result<Inputs, StatusCode> {
    let mut input = fields::decode(raw.as_deref().unwrap_or_default())?;
    fields::normalize(&site.app.plan, &mut input, false)?;
    Ok(input)
}

async fn template(
    State(site): State<Shared>,
    uri: axum::http::Uri,
    headers: HeaderMap,
    axum::extract::RawQuery(raw): axum::extract::RawQuery,
) -> Result<Response, StatusCode> {
    let input = query_values(&site, raw)?;
    let captures = paths::values(&site.path, uri.path())?;
    let bound = site
        .measure("GET", "binding", || {
            site.app.plan.bind_http(input, Source::Query, captures)
        })
        .map_err(|_| StatusCode::BAD_REQUEST)?;
    match invoke(&site,bound,authorization(&headers)?.into(),"GET",None,projected).await? {
        crate::Outcome::Rejected(_) => Err(StatusCode::BAD_REQUEST),
        crate::Outcome::Success(serde_json::Value::String(document))=>Ok(([(header::CONTENT_SECURITY_POLICY,"default-src 'none'; style-src 'self'; img-src 'self'; font-src 'self'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'")],Html(document)).into_response()),
        _=>Err(StatusCode::INTERNAL_SERVER_ERROR),
    }
}

fn callback_failure(status: StatusCode) -> Result<Response, StatusCode> {
    let message = match status {
        StatusCode::GATEWAY_TIMEOUT => {
            "Callback deadline expired. The outcome is unknown. Verify changes before retrying."
        }
        StatusCode::SERVICE_UNAVAILABLE => "Hug is busy. This call did not start.",
        _ => return Err(status),
    };
    Ok((status, axum::Json(serde_json::json!({"error":message}))).into_response())
}

async fn json_response(
    method: &'static str,
    site: Shared,
    (input, source, payload, raw): body::Parsed,
    auth: Caller,
    captures: Inputs,
) -> Result<Response, StatusCode> {
    let gathered_query = site.gathered_query(&captures);
    match site.measure(method, "binding", || {
        site.app.bind_http(
            input,
            source,
            captures,
            raw.as_deref(),
            site.app.http_inputs.body.as_deref(),
        )
    }) {
        Ok(args) => {
            let (result, schedule) =
                match invoke(&site, args, auth, method, payload, response::decode).await {
                    Ok(crate::Outcome::IncompleteLibraryResult) => {
                        return Ok((
                            StatusCode::INTERNAL_SERVER_ERROR,
                            axum::Json(crate::incomplete_library_result()),
                        )
                            .into_response())
                    }
                    Ok(crate::Outcome::Busy) => {
                        return Ok((
                            StatusCode::SERVICE_UNAVAILABLE,
                            axum::Json(
                                serde_json::json!({"code":"busy", "error":crate::BUSY_MESSAGE}),
                            ),
                        )
                            .into_response())
                    }
                    Ok(crate::Outcome::Success(value)) => value,
                    Ok(crate::Outcome::Rejected(errors)) => {
                        return Ok(site.binding_errors(method, errors, &gathered_query))
                    }
                    Err(status) => return callback_failure(status),
                };
            let response = site.measure(method, "serialization", || result.into_response());
            if let Some(schedule) = schedule.filter(|_| response.status().is_success()) {
                // Never acquire the GIL on a runtime thread. A missed admission
                // or scheduling failure cannot change a completed response.
                let accepted = site
                    .blocking(method, "background", move |_| {
                        Python::attach(|py| {
                            schedule
                                .call0(py)
                                .and_then(|value| value.extract::<bool>(py))
                                .map_err(|_| StatusCode::INTERNAL_SERVER_ERROR)
                        })
                    })
                    .await;
                if !matches!(accepted, Ok(true)) {
                    eprintln!("Hug background callback skipped: unavailable or at capacity.");
                }
            }
            Ok(response)
        }
        Err(errors) => rejected_input(&site, method, auth, errors, &gathered_query).await,
    }
}

async fn rejected_input(
    site: &Shared,
    method: &'static str,
    auth: Caller,
    errors: hug_core::Errors,
    gathered_query: &[String],
) -> Result<Response, StatusCode> {
    let errors = if let Some(check) = site.app.http_inputs.check_invalid.clone() {
        let (path, headers, context) = auth.request.ok_or(StatusCode::FORBIDDEN)?;
        match run_callback(site, method, move |py, _| {
            let issues: Vec<_> = errors
                .iter()
                .map(|e| (inputs::public_field(&e.field), &e.message))
                .collect();
            let reply = check.call1(py, (path, headers, context.as_deref(), issues))?;
            if reply.is_none(py) {
                Ok(Ok(errors))
            } else {
                Ok(Err(response::decode(reply.bind(py))?.0))
            }
        })
        .await
        {
            Ok(Ok(errors)) => errors,
            Ok(Err(challenge)) => return Ok(challenge.into_response()),
            Err(status) => return callback_failure(status),
        }
    } else {
        errors
    };
    Ok(site.binding_errors(method, errors, gathered_query))
}

fn endpoint(kind: &str) -> io::Result<(&'static [&'static str], MethodRouter<Shared>)> {
    Ok(match kind {
        "template" => (&["GET"], get(template)),
        "docs" => (&["GET"], get(docs::page)),
        "schema" => (&["GET"], get(docs::schema)),
        "stream" => (&["GET"], get(stream::serve)),
        "stream_post" => (&["POST"], routing::post(stream::serve)),
        "page" => (&["GET", "POST"], get(pages::get).post(pages::post)),
        "ui" => (&["GET", "POST"], get(show).post(submit)),
        "get" => (&["GET"], get(query)),
        "post" => (&["POST"], routing::post(operation)),
        "put" => (&["PUT"], routing::put(operation)),
        "patch" => (&["PATCH"], routing::patch(operation)),
        "delete" => (&["DELETE"], routing::delete(query)),
        "head" => (&["HEAD"], routing::head(query)),
        "options" => (&["OPTIONS"], routing::options(query)),
        _ => return Err(io::Error::other("Unrecognized binding")),
    })
}

fn build_router(
    routes: Vec<(String, String, App)>,
    api: bool,
    mounts: Vec<(String, std::path::PathBuf)>,
    origin: Origin,
    port: u16,
    profile: Option<profile::Output>,
    shutdown: cancel::Flag,
) -> io::Result<Router> {
    let mut router = Router::new();
    let capacity = Arc::new(Capacity::worker());
    if let Some(install) = routes.iter().find_map(|(_, _, app)| app.install.as_ref()) {
        router = pwa::mount(router, &origin, install, &routes, &mounts)?;
    }
    let mounts = assets::open_mounts(mounts, routes.iter().map(|(_, path, _)| path.as_str()))?;
    let asset_prefixes: Arc<[String]> = mounts.iter().map(|(prefix, _)| prefix.clone()).collect();
    for (prefix, directory) in mounts {
        router = assets::mount(router, &origin, &prefix, directory);
        eprintln!("Assets {prefix}");
    }
    let page_paths = Arc::new(
        routes
            .iter()
            .filter(|(kind, path, _)| kind == "page" || (kind == "template" && !path.contains('{')))
            .map(|(_, path, _)| path.clone())
            .collect::<std::collections::BTreeSet<_>>(),
    );
    // Plan before merging Axum routes so duplicate methods are a registration
    // error and every path has exactly one fallback, independent of order.
    let mut allowed = BTreeMap::<String, std::collections::BTreeSet<&str>>::new();
    let mut endpoints = Vec::with_capacity(routes.len());
    for (index, (kind, path, _)) in routes.iter().enumerate() {
        let (methods, endpoint) = endpoint(kind)?;
        // Different capture names still occupy the same Axum path. Reject
        // ambiguous patterns even for clients constructed without a registry.
        if let Some((_, previous, _)) = routes[..index].iter().find(|(other, previous, _)| {
            previous != path
                && (previous.contains('{') || path.contains('{'))
                && hug_core::route::conflicts(previous, other, path, kind)
        }) {
            return Err(io::Error::other(format!(
                "Overlapping routes: {previous} and {path}"
            )));
        }
        let registered = allowed.entry(path.clone()).or_default();
        for &method in methods {
            if !registered.insert(method) {
                return Err(io::Error::other(format!("Duplicate {method} {path}")));
            }
        }
        endpoints.push((methods, endpoint));
    }
    let patterns: Arc<[String]> = allowed.keys().cloned().collect();
    let redirects = Arc::new(
        routes
            .iter()
            .filter_map(|(_, path, app)| {
                app.http_inputs
                    .redirect_prefix
                    .as_ref()
                    .map(|prefix| (path.clone(), prefix.clone()))
            })
            .collect(),
    );
    let mut navigation = None;
    // ASGI admits streams in its own bounded pool (up to 64). Long-lived
    // streams must not hold the permits used by ordinary HTTP callbacks.
    let native_streams = Arc::new(Capacity::worker());
    let asgi_streams = Arc::new(Capacity::with_limit(64));
    for (index, ((kind, path, mut app), (methods, mut endpoint))) in
        routes.into_iter().zip(endpoints).enumerate()
    {
        if let Some(config) = app.http_inputs.navigation.take() {
            navigation = Some(Arc::new(config));
        }
        let pool = match kind.as_str() {
            "stream" | "stream_post" if app.http_inputs.external_host.is_some() => &asgi_streams,
            "stream" | "stream_post" => &native_streams,
            _ => &capacity,
        };
        let site = Arc::new(Site {
            patterns: patterns.clone(),
            page_paths: page_paths.clone(),
            asset_prefixes: asset_prefixes.clone(),
            app,
            cookie: if origin.secure {
                format!("__Host-hug_session_{index}=")
            } else {
                format!("hug_session_{port}_{index}=")
            },
            origin: origin.clone(),
            path: path.clone(),
            sessions: Mutex::new(BTreeMap::new()),
            capacity: pool.clone(),
            shutdown: shutdown.clone(),
            profile: profile
                .as_ref()
                .map(|output| Arc::new(profile::Route::new(path.clone(), output.clone()))),
        });
        if let Some(registered) = allowed.remove(&path) {
            let allow = registered.iter().copied().collect::<Vec<_>>().join(", ");
            let rejected = move |request| {
                let allow = allow.clone();
                async move {
                    drain_rejected(request).await;
                    (StatusCode::METHOD_NOT_ALLOWED, [(header::ALLOW, allow)])
                }
            };
            // Axum's implicit HEAD would otherwise invoke the GET callback.
            if registered.contains("GET") && !registered.contains("HEAD") {
                endpoint = endpoint.head(rejected.clone());
            }
            endpoint = endpoint.fallback(rejected);
        }
        eprintln!("{} {path}", methods.join(" "));
        router = router.route(
            &path,
            endpoint
                .layer(DefaultBodyLimit::max(
                    site.app.http_inputs.max_body_size.unwrap_or(BODY_LIMIT),
                ))
                .layer(middleware::from_fn_with_state(site.clone(), protect))
                .with_state(site.clone()),
        );
        if api {
            let schema = axum::Json(super::api::schema(
                &site.app.plan,
                &site.app.operands,
                &path,
                site.app.response_schema.clone(),
                site.app.request_example.as_ref(),
            ));
            navigation = Some(Arc::new(docs::Navigation {
                root: Some(("swagger".into(), String::new())),
                missing: Some(("swagger".into(), String::new())),
                schema: schema.0.to_string(),
            }));
            eprintln!("GET /openapi.json");
            router = router.route(
                "/openapi.json",
                get(move || async move { schema })
                    .layer(middleware::from_fn_with_state(site, protect)),
            );
        }
    }
    if let Some(nav) = &navigation {
        for (path, media, content) in nav.assets() {
            if allowed.contains_key(path)
                || asset_prefixes
                    .iter()
                    .any(|prefix| path.starts_with(&format!("{prefix}/")))
            {
                return Err(io::Error::other(format!(
                    "Swagger asset conflicts with {path}"
                )));
            }
            let authority = origin.clone();
            router = router.route(
                path,
                get(move |headers: HeaderMap| async move {
                    if !authority.accepts(&headers) {
                        return StatusCode::FORBIDDEN.into_response();
                    }
                    (
                        [
                            (header::CONTENT_TYPE, media),
                            (header::CACHE_CONTROL, "public, max-age=31536000, immutable"),
                            (header::X_CONTENT_TYPE_OPTIONS, "nosniff"),
                        ],
                        content,
                    )
                        .into_response()
                }),
            );
        }
    }
    Ok(router
        .fallback(move |request| unknown_route(request, origin, navigation, redirects))
        .layer(DefaultBodyLimit::max(BODY_LIMIT)))
}

mod fixture;
pub(super) use fixture::{Client, HttpClient};
