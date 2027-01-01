//! Explicit loopback routes. Axum owns the upgrade and frame protocol.
use super::{authorization, cancel, Arc, BTreeMap, Duration, Origin, Python, Router, StatusCode};
use axum::{
    extract::{
        ws::{CloseFrame, Message, WebSocket, WebSocketUpgrade},
        FromRequestParts, Request, State,
    },
    http::header,
    response::{IntoResponse, Response},
    routing::get,
};
use pyo3::{
    exceptions::{PyBrokenPipeError, PyPermissionError, PyRuntimeError, PyTypeError, PyValueError},
    prelude::*,
    types::{PyBytes, PyDict},
};
use tokio::{
    sync::{mpsc, OwnedSemaphorePermit, Semaphore},
    time::{timeout, timeout_at, Instant},
};

const LIMIT: usize = 4096;
const MESSAGES: usize = 64;
const LIFETIME: Duration = Duration::from_secs(60);

// Both hosts match the raw path, decode each capture once and use the
// ordinary HTTP scalar binder. Bad captures never reach a connection check.
#[pyclass(frozen)]
pub(crate) struct WebSocketPath {
    pattern: String,
    plan: hug_core::Plan,
}

#[pymethods]
impl WebSocketPath {
    #[new]
    fn new(py: Python<'_>, path: String, fields: Vec<crate::Description>) -> PyResult<Self> {
        let plan = hug_core::Plan {
            name: "websocket".into(),
            doc: String::new(),
            fields: crate::compile_fields(py, fields, false)?,
        };
        plan.validate_route(&path).map_err(PyValueError::new_err)?;
        if plan.fields.len() != path.matches('{').count() {
            return Err(PyValueError::new_err(
                "After the socket, declare exactly the named path parameters.",
            ));
        }
        Ok(Self {
            pattern: path,
            plan,
        })
    }

    fn __call__<'py>(&self, py: Python<'py>, path: &str) -> PyResult<Option<Bound<'py, PyDict>>> {
        if self.plan.fields.is_empty() && self.pattern != path {
            return Ok(None);
        }
        let Ok(captures) = super::paths::values(&self.pattern, path) else {
            return Ok(None);
        };
        let Ok(values) = self.plan.bind(&captures, hug_core::Source::Query) else {
            return Ok(None);
        };
        crate::App::kwargs(py, values, &self.plan.fields).map(Some)
    }
}

struct Route {
    pattern: String,
    connect: Py<PyAny>,
    origin: Origin,
    slots: Arc<Semaphore>,
    shutdown: cancel::Flag,
}

pub(super) fn mount(
    mut router: Router,
    sockets: BTreeMap<String, Py<PyAny>>,
    origin: Origin,
    shutdown: cancel::Flag,
) -> Router {
    if sockets.is_empty() {
        return router;
    }
    let slots = Arc::new(Semaphore::new(16));
    for (path, connect) in sockets {
        let route = Arc::new(Route {
            pattern: path.clone(),
            connect,
            slots: slots.clone(),
            origin: origin.clone(),
            shutdown: shutdown.clone(),
        });
        eprintln!("WS {path}");
        router = router.route(&path, get(upgrade).with_state(route));
    }
    router
}

// Keep the slot until a cancelled callback actually finishes Python cleanup.
struct Session {
    _slot: OwnedSemaphorePermit,
    path: String,
    shutdown: cancel::Flag,
    end: Instant,
}

impl Session {
    fn callback_error(&self, py: Python<'_>, stage: &str, error: PyErr) -> StatusCode {
        // Custom exception names and messages can contain application data.
        let denied = error.is_instance_of::<PyPermissionError>(py);
        let kind = if denied {
            "PermissionError"
        } else if error.is_instance_of::<PyValueError>(py) {
            "ValueError"
        } else if error.is_instance_of::<PyTypeError>(py) {
            "TypeError"
        } else if error.is_instance_of::<PyRuntimeError>(py) {
            "RuntimeError"
        } else {
            "Exception"
        };
        eprintln!("WS {} {stage} failed ({kind})", self.path);
        if denied {
            StatusCode::FORBIDDEN
        } else {
            StatusCode::INTERNAL_SERVER_ERROR
        }
    }

    async fn call<T: Send + 'static>(
        self: &Arc<Self>,
        stage: &'static str,
        work: impl FnOnce(Python<'_>) -> PyResult<T> + Send + 'static,
    ) -> Result<T, StatusCode> {
        let session = self.clone();
        let job = cancel::blocking(self.shutdown.clone(), move || {
            Python::attach(|py| {
                if cancel::cancelled() || Instant::now() >= session.end {
                    return Err(StatusCode::GATEWAY_TIMEOUT);
                }
                work(py).map_err(|error| {
                    if cancel::cancelled() || Instant::now() >= session.end {
                        return StatusCode::GATEWAY_TIMEOUT;
                    }
                    session.callback_error(py, stage, error)
                })
            })
        });
        timeout_at(self.end, job)
            .await
            .map_err(|_| StatusCode::GATEWAY_TIMEOUT)?
            .map_err(|_| StatusCode::INTERNAL_SERVER_ERROR)?
    }
}

async fn upgrade(
    State(route): State<Arc<Route>>,
    request: Request,
) -> Result<Response, StatusCode> {
    let (mut parts, _) = request.into_parts();
    if !route.origin.accepts(&parts.headers) {
        return Err(StatusCode::FORBIDDEN);
    }
    // A pending HTTP body must not hold an approved upgrade open.
    if parts.headers.contains_key(header::TRANSFER_ENCODING)
        || parts
            .headers
            .get(header::CONTENT_LENGTH)
            .is_some_and(|v| v != "0")
        || parts.uri.scheme().is_some()
        || parts.uri.authority().is_some()
        || parts
            .uri
            .path_and_query()
            .is_none_or(|p| p.as_str().len() > 8192 || p.as_str().contains('#'))
    {
        return Err(StatusCode::BAD_REQUEST);
    }
    if parts.headers.len() > 100
        || parts
            .headers
            .iter()
            .map(|(k, v)| k.as_str().len() + v.len())
            .sum::<usize>()
            > 16384
    {
        return Err(StatusCode::REQUEST_HEADER_FIELDS_TOO_LARGE);
    }
    authorization(&parts.headers)?;
    let ws = match WebSocketUpgrade::from_request_parts(&mut parts, &()).await {
        Ok(ws) => ws,
        Err(rejection) => return Ok(rejection.into_response()),
    };
    let session = Arc::new(Session {
        path: route.pattern.clone(),
        _slot: route
            .slots
            .clone()
            .try_acquire_owned()
            .map_err(|_| StatusCode::SERVICE_UNAVAILABLE)?,
        shutdown: route.shutdown.clone(),
        end: Instant::now() + LIFETIME,
    });
    let headers = parts
        .headers
        .iter()
        .map(|(name, value)| {
            let value = value.to_str().map_err(|_| StatusCode::BAD_REQUEST)?;
            Ok((name.to_string(), value.to_owned()))
        })
        .collect::<Result<Vec<_>, StatusCode>>()?;
    let (handler, feed) = session
        .call("connector", move |py| {
            route
                .connect
                .bind(py)
                .call1((
                    parts.uri.path(),
                    parts.uri.query().unwrap_or_default(),
                    headers,
                ))?
                .extract::<Option<(Py<PyAny>, Option<Py<PyAny>>)>>()
        })
        .await?
        .ok_or(StatusCode::FORBIDDEN)?;
    Ok(ws
        .max_message_size(LIMIT)
        .max_frame_size(LIMIT)
        .on_upgrade(move |mut socket| async move {
            let result = timeout_at(session.end, async {
                if let Some(feed) = feed {
                    duplex(&mut socket, &session, handler, Arc::new(feed)).await
                } else {
                    messages(&mut socket, &session, Arc::new(handler)).await
                }
            })
            .await;
            if let Some(code) = result.unwrap_or(Some(1001)) {
                let close = Message::Close(Some(CloseFrame {
                    code,
                    reason: "".into(),
                }));
                let _ = timeout(Duration::from_secs(1), socket.send(close)).await;
            }
        }))
}

fn close_code(error: axum::Error) -> u16 {
    match error.into_inner().downcast_ref::<tungstenite::Error>() {
        Some(tungstenite::Error::Capacity(_)) => 1009,
        Some(tungstenite::Error::Utf8(_)) => 1007,
        _ => 1002,
    }
}

// Never block the shared Python event loop on a network write. The sender
// awaits an acknowledgement after the frame has been flushed by Axum.
#[pyclass(frozen)]
struct Writer(mpsc::Sender<(Message, Py<PyAny>)>);

#[pymethods]
impl Writer {
    fn __call__(&self, value: &Bound<'_, PyAny>, sent: Py<PyAny>) -> PyResult<()> {
        let too_large = || PyValueError::new_err("WebSocket message exceeds 4096 bytes");
        let message = if let Ok(bytes) = value.cast::<PyBytes>() {
            if bytes.as_bytes().len() > LIMIT {
                return Err(too_large());
            }
            Message::Binary(bytes.as_bytes().to_vec().into())
        } else {
            let text = value.extract::<&str>()?;
            if text.len() > LIMIT {
                return Err(too_large());
            }
            Message::Text(text.to_owned().into())
        };
        self.0
            .try_send((message, sent))
            .map_err(|_| PyBrokenPipeError::new_err("WebSocket closed"))
    }
}

async fn duplex(
    socket: &mut WebSocket,
    session: &Arc<Session>,
    handler: Py<PyAny>,
    feed: Arc<Py<PyAny>>,
) -> Option<u16> {
    let (tx, mut writes) = mpsc::channel(1);
    // Dropping this future signals AsyncBridge to cancel the session and
    // wait for its finally blocks before releasing the connection permit.
    let run = session.call("handler", move |py| {
        handler.bind(py).call1((Writer(tx),))?;
        Ok(())
    });
    tokio::pin!(run);
    let mut incoming = 0;
    let mut outgoing = 0;
    loop {
        tokio::select! {
            result = &mut run => return Some(match result {
                Ok(()) => 1000,
                Err(StatusCode::GATEWAY_TIMEOUT) => 1001,
                Err(_) => 1011,
            }),
            Some((message, sent)) = writes.recv() => {
                if outgoing == MESSAGES {
                    return Some(1000);
                }
                outgoing += 1;
                socket.send(message).await.ok()?;
                if session.call("send", move |py| sent.bind(py).call0().map(drop)).await.is_err() {
                    return Some(1011);
                }
            }
            frame = socket.recv() => {
                let message = match frame? {
                    Ok(Message::Close(_)) => {
                        let _ = socket.recv().await;
                        return None;
                    }
                    Err(error) => return Some(close_code(error)),
                    Ok(message) => message,
                };
                if incoming == MESSAGES {
                    return Some(1000);
                }
                incoming += 1;
                let feed = feed.clone();
                let result = session.call("receive", move |py| {
                    match message {
                        Message::Text(text) => feed.bind(py).call1((text.as_str(),))?,
                        Message::Binary(bytes) => feed.bind(py).call1((PyBytes::new(py, &bytes),))?,
                        _ => return Ok(()),
                    };
                    Ok(())
                }).await;
                if result.is_err() {
                    return Some(1011);
                }
            }
        }
    }
}

async fn messages(
    socket: &mut WebSocket,
    session: &Arc<Session>,
    handler: Arc<Py<PyAny>>,
) -> Option<u16> {
    for _ in 0..MESSAGES {
        let text = match socket.recv().await? {
            Ok(Message::Text(text)) => text,
            Ok(Message::Close(_)) => {
                // Let tungstenite flush its automatic close response.
                let _ = socket.recv().await;
                return None;
            }
            Ok(Message::Ping(_) | Message::Pong(_)) => continue,
            Ok(Message::Binary(_)) => return Some(1003),
            Err(error) => return Some(close_code(error)),
        };
        let handle = handler.clone();
        match session
            .call("handler", move |py| {
                handle
                    .bind(py)
                    .call1((text.as_str(),))?
                    .extract::<Option<String>>()
            })
            .await
        {
            Ok(None) => break,
            Ok(Some(reply)) if reply.len() <= LIMIT => {
                socket.send(Message::Text(reply.into())).await.ok()?;
            }
            Err(StatusCode::GATEWAY_TIMEOUT) => return Some(1001),
            _ => return Some(1011),
        }
    }
    Some(1000)
}
