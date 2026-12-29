//! Only explicitly registered GET generators can send a response incrementally.
use super::{application_error, authorization, cancel, query_values, Shared};
use crate::{projected, App};
use axum::{
    body::{Body, Bytes},
    extract::{RawQuery, State},
    http::{header, HeaderMap, StatusCode},
    response::{IntoResponse, Response},
};
use futures_core::Stream;
use hug_core::Source;
use pyo3::{
    exceptions::{PyBrokenPipeError, PyValueError},
    prelude::*,
};
use std::{
    future::{poll_fn, Future},
    io::{self, Write},
    pin::Pin,
    sync::atomic::Ordering,
    task::{Context, Poll},
    time::Duration,
};
use tokio::{sync::mpsc, task::JoinHandle};

const MAX_RECORD: usize = 64 * 1024;

struct Record(Vec<u8>);

impl Write for Record {
    fn write(&mut self, buf: &[u8]) -> io::Result<usize> {
        if self.0.len() + buf.len() > MAX_RECORD {
            return Err(io::Error::other("Record too large"));
        }
        self.0.extend_from_slice(buf);
        Ok(buf.len())
    }
    fn flush(&mut self) -> io::Result<()> {
        Ok(())
    }
}

#[pyclass(frozen)]
struct Emit {
    sse: bool,
    tx: mpsc::Sender<Bytes>,
    shutdown: cancel::Flag,
    runtime: tokio::runtime::Handle,
}

fn encode(sse: bool, item: &Bound<'_, PyAny>) -> PyResult<Bytes> {
    let value = projected(item)?;
    let mut record = Record(Vec::new());
    // Compact JSON escapes CR and LF, so values cannot introduce SSE fields.
    if sse {
        record.0.extend_from_slice(b"data: ");
    }
    let too_large = || PyValueError::new_err("Stream record exceeds 64 KiB");
    serde_json::to_writer(&mut record, &value).map_err(|_| too_large())?;
    record
        .write_all(if sse { b"\n\n" } else { b"\n" })
        .map_err(|_| too_large())?;
    Ok(Bytes::from(record.0))
}

#[pymethods]
impl Emit {
    // Async producers can usually send immediately. Reserve before encoding
    // so falling back to an executor never encodes a record twice.
    fn try_emit(&self, item: &Bound<'_, PyAny>) -> PyResult<bool> {
        if !self.shutdown.load(Ordering::Acquire) {
            match self.tx.try_reserve() {
                Ok(slot) => {
                    slot.send(encode(self.sse, item)?);
                    return Ok(true);
                }
                Err(mpsc::error::TrySendError::Full(())) => return Ok(false),
                Err(mpsc::error::TrySendError::Closed(())) => {}
            }
        }
        Err(PyBrokenPipeError::new_err("Stream closed"))
    }

    fn __call__(&self, py: Python<'_>, item: &Bound<'_, PyAny>) -> PyResult<()> {
        let mut data = encode(self.sse, item)?;
        py.detach(|| {
            while !self.shutdown.load(Ordering::Acquire) {
                match self.tx.try_send(data) {
                    Ok(()) => return Ok(()),
                    Err(mpsc::error::TrySendError::Closed(_)) => break,
                    Err(mpsc::error::TrySendError::Full(bytes)) => data = bytes,
                }
                // Python calls here only on a blocking worker or executor thread.
                // Recheck shutdown even if a client stops reading without closing.
                match self.runtime.block_on(async {
                    tokio::time::timeout(Duration::from_millis(100), self.tx.reserve()).await
                }) {
                    Ok(Ok(slot)) => {
                        slot.send(data);
                        return Ok(());
                    }
                    Ok(Err(_)) => break,
                    Err(_) => continue,
                }
            }
            Err(PyBrokenPipeError::new_err("Stream closed"))
        })
    }
}

struct Records {
    _guard: cancel::Disconnect,
    waiting: Option<super::profile::Awaiting>,
    rx: mpsc::Receiver<Bytes>,
    task: JoinHandle<Result<(), Response>>,
    first: Option<Bytes>,
    interrupted: bool,
    end: Option<Result<(), Response>>,
}

impl Records {
    fn next_record(&mut self, cx: &mut Context<'_>) -> Poll<Result<Option<Bytes>, Response>> {
        if let Some(first) = self.first.take() {
            return Poll::Ready(Ok(Some(first)));
        }
        if self.end.is_none() {
            if let Poll::Ready(done) = Pin::new(&mut self.task).poll(cx) {
                self.end =
                    Some(done.unwrap_or_else(|_| {
                        Err(StatusCode::INTERNAL_SERVER_ERROR.into_response())
                    }));
                // Tracebacks may retain a sender. Drain only records sent before
                // the task exited, without depending on Python garbage collection.
                self.rx.close();
            }
        }
        match self.rx.poll_recv(cx) {
            Poll::Ready(Some(line)) => Poll::Ready(Ok(Some(line))),
            Poll::Pending => Poll::Pending,
            Poll::Ready(None) => match &mut self.end {
                Some(result) => {
                    if let Some(observation) = self.waiting.take() {
                        observation.finish(false);
                    }
                    Poll::Ready(std::mem::replace(result, Ok(())).map(|_| None))
                }
                None => Poll::Pending,
            },
        }
    }
}

impl Stream for Records {
    type Item = io::Result<Bytes>;
    fn poll_next(mut self: Pin<&mut Self>, cx: &mut Context<'_>) -> Poll<Option<Self::Item>> {
        if std::mem::take(&mut self.interrupted) {
            return Poll::Ready(Some(Err(io::Error::other("Incomplete stream"))));
        }
        match self.next_record(cx) {
            Poll::Ready(Ok(record)) => Poll::Ready(record.map(Ok)),
            Poll::Pending => Poll::Pending,
            Poll::Ready(Err(_)) => {
                // Hyper can poll again before flushing a buffered record. Give
                // it a write opportunity before aborting the body. Pre-header
                // failures are handled separately by serve.
                self.interrupted = true;
                cx.waker().wake_by_ref();
                Poll::Pending
            }
        }
    }
}

#[derive(Clone)]
pub(super) struct Streaming;

pub(super) async fn serve<const SSE: bool>(
    State(site): State<Shared>,
    headers: HeaderMap,
    uri: axum::http::Uri,
    RawQuery(raw): RawQuery,
) -> Result<Response, StatusCode> {
    let auth = authorization(&headers)?;
    let mut input = query_values(&site, raw)?;
    let mut captures = super::paths::values(&site.path, uri.path())?;
    if let Err(issue) = site
        .app
        .http_inputs
        .collect(&headers, &mut input, None, &mut captures)
    {
        return Ok(super::input_error(issue));
    }
    let args = match site.measure("GET", "binding", || {
        site.app.plan.bind_http(input, Source::Query, captures)
    }) {
        Ok(args) => args,
        Err(errors) => {
            return Ok((
                StatusCode::BAD_REQUEST,
                axum::Json(serde_json::json!({"errors":errors})),
            )
                .into_response())
        }
    };
    let (permit, waiting) = site.admit("GET").await?;
    let (tx, rx) = mpsc::channel(2);
    let emit = Emit {
        sse: SSE,
        tx,
        shutdown: site.shutdown.clone(),
        runtime: tokio::runtime::Handle::current(),
    };
    let (guard, task) = cancel::start(site.shutdown.clone(), move || {
        let _permit = permit;
        site.measure("GET", "callback", || {
            Python::attach(|py| {
                let result = App::kwargs(py, args).and_then(|kwargs| {
                    site.app.function.bind(py).call((auth, emit), Some(&kwargs))
                });
                result
                    .map(|_| ())
                    .map_err(|e| match site.app.rejection(py, &e) {
                        Some(issues) => super::input_errors(issues),
                        None => application_error(py, e, site.quiet_errors()).into_response(),
                    })
            })
        })
    });
    let mut records = Records {
        _guard: guard,
        waiting,
        rx,
        task,
        first: None,
        interrupted: false,
        end: None,
    };
    // Resolve authorization and the first projection before committing status.
    records.first = match poll_fn(|cx| records.next_record(cx)).await {
        Ok(first) => first,
        Err(response) => return Ok(response),
    };
    let media = if SSE {
        "text/event-stream"
    } else {
        "application/x-ndjson"
    };
    let mut response = (
        [
            (header::CONTENT_TYPE, media),
            (header::X_CONTENT_TYPE_OPTIONS, "nosniff"),
        ],
        Body::from_stream(records),
    )
        .into_response();
    response.extensions_mut().insert(Streaming);
    Ok(response)
}
