//! The same router and request middleware as local serving, without a socket.
use super::{build_router, header, header_value, io, App, Router};
use axum::{
    body::{to_bytes, Body, Bytes},
    extract::MatchedPath,
    http::{response::Parts, Request},
};
use pyo3::prelude::*;
use std::sync::{
    atomic::{AtomicBool, Ordering},
    RwLock,
};
use tokio::runtime::{Builder, Runtime};
use tower::ServiceExt;

const HOST: &str = "127.0.0.1:0";

// Only the synchronous compatibility tester opts in. This flag belongs
// to one dispatch, even when timed routes share a client runtime.
tokio::task_local! {
    static CALLER_THREAD: bool;
}

pub(super) fn caller_thread() -> bool {
    CALLER_THREAD.try_with(|flag| *flag).unwrap_or(false)
}

pub(super) fn in_process() -> bool {
    CALLER_THREAD.try_with(|_| ()).is_ok()
}

fn outside_fixture() -> io::Result<()> {
    if in_process() {
        return Err(io::Error::other(
            "Cannot start a second fixture on the same runtime thread. Use a separate thread for a nested client.",
        ));
    }
    Ok(())
}

fn dispatch(
    router: Router,
    request: Request<Body>,
    limit: usize,
    send: Option<Py<PyAny>>,
    caller_thread: bool,
    runtime: Option<&Runtime>,
) -> io::Result<(Parts, Bytes)> {
    outside_fixture()?;
    let local;
    let runtime = match runtime {
        Some(runtime) => runtime,
        None => {
            local = Builder::new_current_thread().enable_all().build()?;
            &local
        }
    };
    runtime.block_on(CALLER_THREAD.scope(caller_thread && send.is_none(), async {
        let pending = router.oneshot(request);
        tokio::pin!(pending);
        let response = if let Some(callback) = &send {
            // A producer may be awaiting its first item when the peer leaves.
            loop {
                match tokio::time::timeout(std::time::Duration::from_millis(200), &mut pending)
                    .await
                {
                    Ok(reply) => break reply,
                    Err(_) => {
                        Python::attach(|py| callback.call1(py, (py.None(),)))
                            .map_err(io::Error::other)?;
                    }
                }
            }
        } else {
            pending.await
        }
        .expect("infallible router");
        let (parts, body) = response.into_parts();
        if let Some(send) =
            send.filter(|_| parts.extensions.get::<super::stream::Streaming>().is_some())
        {
            use futures_core::Stream;
            use std::{future::poll_fn, pin::Pin};
            let mut stream = body.into_data_stream();
            let fields: Headers = parts
                .headers
                .iter()
                .map(|(key, v)| {
                    (
                        key.to_string(),
                        v.as_bytes().iter().copied().map(char::from).collect(),
                    )
                })
                .collect();
            Python::attach(|py| send.call1(py, (fields,))).map_err(io::Error::other)?;
            loop {
                let next = poll_fn(|cx| Pin::new(&mut stream).poll_next(cx));
                let item =
                    match tokio::time::timeout(std::time::Duration::from_millis(200), next).await {
                        Ok(Some(item)) => item,
                        Ok(None) => break,
                        Err(_) => {
                            Python::attach(|py| send.call1(py, (py.None(),)))
                                .map_err(io::Error::other)?;
                            continue;
                        }
                    };
                let chunk = item.map_err(io::Error::other)?;
                Python::attach(|py| send.call1(py, (pyo3::types::PyBytes::new(py, &chunk),)))
                    .map_err(io::Error::other)?;
            }
            return Ok((parts, Bytes::new()));
        }
        let bytes = to_bytes(body, limit).await.map_err(io::Error::other)?;
        Ok((parts, bytes))
    }))
}

#[pyclass]
pub struct Client {
    router: Router,
    path: String,
    api: bool,
    cookie: Option<String>,
}

impl Client {
    pub(crate) fn new(app: App, kind: &str) -> io::Result<Self> {
        let api = kind == "post";
        let path = if api {
            format!("/{}", app.plan.name.replace('_', "-"))
        } else {
            "/".into()
        };
        let router = build_router(
            vec![(kind.into(), path.clone(), app)],
            api,
            vec![],
            super::Origin::local(HOST.into()),
            0,
            None,
            Default::default(),
        )?;
        Ok(Self {
            router,
            path,
            api,
            cookie: None,
        })
    }
    pub fn send(&mut self, body: Option<String>) -> io::Result<(u16, String, String)> {
        let mut request = match &body {
            None => Request::get(&self.path),
            Some(_) => Request::post(&self.path).header(
                header::CONTENT_TYPE,
                if self.api {
                    "application/json"
                } else {
                    "application/x-www-form-urlencoded"
                },
            ),
        }
        .header(header::HOST, HOST);
        if let Some(cookie) = &self.cookie {
            request = request.header(header::COOKIE, cookie);
        }
        let request = request
            .body(Body::from(body.unwrap_or_default()))
            .map_err(io::Error::other)?;
        let (response, bytes) =
            dispatch(self.router.clone(), request, 1024 * 1024, None, false, None)?;
        if let Some(value) = header_value(&response.headers, "set-cookie") {
            self.cookie = value.split(';').next().map(str::to_owned);
        }
        let status = response.status.as_u16();
        if status == 303 && header_value(&response.headers, "location") != Some(&self.path) {
            return Err(io::Error::other("Unexpected fixture redirect"));
        }
        let media = header_value(&response.headers, "content-type")
            .unwrap_or_default()
            .to_owned();
        Ok((
            status,
            media,
            String::from_utf8(bytes.to_vec()).map_err(io::Error::other)?,
        ))
    }
}

#[pymethods]
impl Client {
    #[pyo3(signature = (body=None))]
    fn __call__(&mut self, py: Python<'_>, body: Option<String>) -> PyResult<(u16, String)> {
        let (status, _, text) = py.detach(move || self.send(body))?;
        Ok((status, text))
    }
}

/// A complete registered application. Cookie policy and redirect handling
/// belong to the caller. Preserve repeated headers and arbitrary body bytes.
#[pyclass(frozen)]
pub struct HttpClient {
    router: Router,
    // A read guard covers dispatch and a write guard drains all dispatches.
    runtime: RwLock<Option<Runtime>>,
    closing: AtomicBool,
}

impl Drop for HttpClient {
    fn drop(&mut self) {
        // Explicit close drains before lifespan teardown. A Python finalizer
        // must never wait for a callback that needs the interpreter lock.
        if let Some(runtime) = self
            .runtime
            .get_mut()
            .unwrap_or_else(|err| err.into_inner())
            .take()
        {
            runtime.shutdown_background();
        }
    }
}

impl HttpClient {
    pub(crate) fn new(
        routes: Vec<(String, String, App)>,
        assets: Vec<(String, std::path::PathBuf)>,
        defer_cleanup: bool,
    ) -> io::Result<Self> {
        outside_fixture()?;
        let timed = defer_cleanup && routes.iter().any(|(_, _, app)| app.timeout.is_some());
        let router = build_router(
            routes,
            false,
            assets,
            super::Origin::local(HOST.into()),
            0,
            None,
            Default::default(),
        )?;
        // Response middleware needs the actual route template, including
        // captures. Never run a second matcher in the Python adapter.
        let router = if defer_cleanup {
            router
        } else {
            router.layer(axum::middleware::from_fn(capture_route))
        };
        // A per-request runtime joins blocking tasks on drop and would
        // withhold a 504 until a timed-out synchronous callback finishes.
        let runtime = if timed {
            Some(
                Builder::new_multi_thread()
                    .worker_threads(1)
                    .enable_all()
                    .build()?,
            )
        } else {
            None
        };
        Ok(Self {
            router,
            runtime: RwLock::new(runtime),
            closing: AtomicBool::new(false),
        })
    }
}

async fn capture_route(
    request: Request<Body>,
    next: axum::middleware::Next,
) -> axum::response::Response {
    let matched = request.extensions().get::<MatchedPath>().cloned();
    let mut response = next.run(request).await;
    if let Some(path) = matched {
        response.extensions_mut().insert(path);
    }
    response
}

type Headers = Vec<(String, String)>;
type DispatchResult = (u16, Headers, Py<pyo3::types::PyBytes>, bool, Option<String>);

#[pymethods]
impl HttpClient {
    fn close(&self, py: Python<'_>) -> io::Result<()> {
        outside_fixture()?;
        py.detach(|| {
            let busy = || io::Error::other("Close the client outside its callbacks.");
            let current = tokio::runtime::Handle::try_current().ok();
            // A worker must never wait for its own dispatch or join itself.
            if let Some(current) = current {
                let state = self.runtime.try_write().map_err(|_| busy())?;
                if state
                    .as_ref()
                    .is_some_and(|rt| rt.handle().id() == current.id())
                {
                    return Err(busy());
                }
            }
            if self.closing.swap(true, Ordering::AcqRel) {
                return Err(io::Error::other("Client is closing."));
            }
            let runtime = self
                .runtime
                .write()
                .unwrap_or_else(|err| err.into_inner())
                .take();
            drop(runtime);
            Ok(())
        })
    }

    fn request(
        &self,
        py: Python<'_>,
        method: &str,
        target: &str,
        headers: Headers,
        body: Vec<u8>,
    ) -> PyResult<(u16, Headers, Py<pyo3::types::PyBytes>)> {
        let (status, fields, data, _, _) =
            self.dispatch(py, method, target, headers, body, None, None, false)?;
        Ok((status, fields, data))
    }

    #[pyo3(signature=(method,target,headers,body,send=None,context=None,caller_thread=false))]
    #[allow(clippy::too_many_arguments)]
    fn dispatch(
        &self,
        py: Python<'_>,
        method: &str,
        target: &str,
        headers: Headers,
        body: Vec<u8>,
        send: Option<Py<PyAny>>,
        context: Option<Py<PyAny>>,
        caller_thread: bool,
    ) -> PyResult<DispatchResult> {
        let mut request = Request::builder().method(method).uri(target);
        if !headers
            .iter()
            .any(|(name, _)| name.eq_ignore_ascii_case("host"))
        {
            request = request.header(header::HOST, HOST);
        }
        for (name, value) in headers {
            request = request.header(name, value);
        }
        if let Some(value) = context {
            request = request.extension(std::sync::Arc::new(value));
        }
        let request = request.body(Body::from(body)).map_err(io::Error::other)?;
        let (parts, bytes) = py.detach(move || {
            let closed = || io::Error::other("Client is closing.");
            let state = self.runtime.try_read().map_err(|_| closed())?;
            if self.closing.load(Ordering::Acquire) {
                return Err(closed());
            }
            // A disconnected stream holds its ASGI pool slot until the
            // producer exits, even if another route has a deadline.
            let runtime = if send.is_some() { None } else { state.as_ref() };
            dispatch(
                self.router.clone(),
                request,
                16 * 1024 * 1024,
                send,
                caller_thread,
                runtime,
            )
        })?;
        if let Some(trace) = parts.extensions.get::<super::telemetry::Completed>() {
            trace.finish(py);
        }
        let headers = parts
            .headers
            .iter()
            .map(|(name, value)| {
                let value = value.as_bytes().iter().copied().map(char::from).collect();
                (name.to_string(), value)
            })
            .collect();
        Ok((
            parts.status.as_u16(),
            headers,
            pyo3::types::PyBytes::new(py, &bytes).unbind(),
            parts.extensions.get::<super::Unmatched>().is_some(),
            parts
                .extensions
                .get::<MatchedPath>()
                .map(|path| path.as_str().to_owned()),
        ))
    }
}
