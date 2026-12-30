//! Request-local observation. Only a registered path, a normalized method,
//! timings, status, outcome labels and a bounded trace parent cross into Python.
use super::{Context, Response};
use pyo3::{prelude::*, sync::PyOnceLock};
use std::{
    future::Future,
    sync::{Arc, OnceLock},
    time::{Duration, Instant},
};
use tokio::sync::{Semaphore, SemaphorePermit};

tokio::task_local! {
    static CURRENT: Arc<Trace>;
}

// Do not queue unbounded work or compete for application admission when a
// processor falls behind. A missing trace never prevents dispatch.
static SLOTS: Semaphore = Semaphore::const_new(64);

pub(super) struct Trace {
    _permit: SemaphorePermit<'static>,
    hook: Context,
    method: &'static str,
    path: String,
    parent: Option<String>,
    start: Instant,
    wait: OnceLock<Option<Duration>>,
    outcome: OnceLock<&'static str>,
    span: PyOnceLock<Option<Py<PyAny>>>,
}

pub(super) fn admitted() -> Option<Arc<Trace>> {
    CURRENT
        .try_with(|trace| {
            // A second admission to schedule background work is separate.
            let _ = trace.wait.set(None);
            trace.clone()
        })
        .ok()
}

pub(super) fn queue_wait(wait: Duration) {
    let _ = CURRENT.try_with(|trace| trace.wait.set(Some(wait)));
}

pub(super) fn outcome(label: &'static str) {
    let _ = CURRENT.try_with(|trace| trace.outcome.set(label));
}

impl Trace {
    // A pre-dispatch rejection has no callback. A 504 can race its callback
    // for interpreter access. In both cases start just one server span.
    fn span(&self, py: Python<'_>) -> Option<&Py<PyAny>> {
        self.span
            .get_or_init(py, || {
                self.hook
                    .call_method1(
                        py,
                        "start",
                        (
                            self.method,
                            &self.path,
                            self.start.elapsed().as_nanos(),
                            self.parent.as_deref(),
                        ),
                    )
                    .ok()
            })
            .as_ref()
    }

    pub(super) fn enter<'py>(&self, py: Python<'py>) -> Option<Scope<'py>> {
        self.span(py)?
            .bind(py)
            .call_method0("enter")
            .ok()
            .map(Scope)
    }
}

pub(super) struct Scope<'py>(Bound<'py, PyAny>);
impl Drop for Scope<'_> {
    fn drop(&mut self) {
        let _ = self.0.call0();
    }
}

#[derive(Clone)]
pub(super) struct Completed {
    trace: Arc<Trace>,
    status: Option<u16>,
    elapsed: Duration,
}

impl Completed {
    pub(super) fn finish(&self, py: Python<'_>) {
        if let Some(span) = self.trace.span(py) {
            let wait = self
                .trace
                .wait
                .get()
                .and_then(Option::as_ref)
                .map(Duration::as_nanos);
            let outcome = self.trace.outcome.get().copied();
            let _ = span.call_method1(
                py,
                "finish",
                (self.status, self.elapsed.as_nanos(), wait, outcome),
            );
        }
    }
}

struct ResponseGuard(Option<Arc<Trace>>, Option<u16>);
impl Drop for ResponseGuard {
    fn drop(&mut self) {
        // Never wait on Python on the HTTP thread, including on a timeout
        // or dropped response. A dropped response has no status.
        if let (Some(trace), Ok(runtime)) = (self.0.take(), tokio::runtime::Handle::try_current()) {
            let completed = Completed {
                elapsed: trace.start.elapsed(),
                trace,
                status: self.1,
            };
            runtime.spawn_blocking(move || Python::attach(|py| completed.finish(py)));
        }
    }
}

pub(super) async fn observe(
    hook: &Context,
    method: &'static str,
    path: &str,
    parent: Option<String>,
    request: impl Future<Output = Response>,
) -> Response {
    let Ok(permit) = SLOTS.try_acquire() else {
        return request.await;
    };
    let trace = Arc::new(Trace {
        _permit: permit,
        hook: hook.clone(),
        method,
        path: path.to_owned(),
        parent,
        start: Instant::now(),
        wait: OnceLock::new(),
        outcome: OnceLock::new(),
        span: PyOnceLock::new(),
    });
    let mut guard = ResponseGuard(Some(trace.clone()), None);
    let mut response = CURRENT.scope(trace, request).await;
    guard.1 = Some(response.status().as_u16());
    // A one-shot runtime can discard queued tasks when it closes. Hand the
    // observation back to the Python caller already collecting this result.
    if super::fixture::in_process() {
        if let Some(trace) = guard.0.take() {
            response.extensions_mut().insert(Completed {
                elapsed: trace.start.elapsed(),
                trace,
                status: guard.1,
            });
        }
    }
    response
}
