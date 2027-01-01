//! Only explicitly registered generators can send a response incrementally.
use super::{application_error, cancel, credential, fields, Shared};
use crate::{projected, App};
use axum::{
    body::{Body, Bytes},
    extract::{FromRequest, RawQuery, State},
    http::{header, HeaderMap, StatusCode},
    response::{IntoResponse, Response},
};
use futures_core::Stream;
use hug_core::Source;
use pyo3::{
    exceptions::{PyBrokenPipeError, PyValueError},
    prelude::*,
    types::{PyBytes, PyTuple},
};
use std::{
    future::{poll_fn, Future},
    io::{self, Write},
    pin::Pin,
    sync::atomic::Ordering,
    task::{Context, Poll},
    time::Duration,
};
use tokio::{sync::mpsc, task::JoinHandle, time};

const MAX_RECORD: usize = 64 * 1024;

#[derive(Clone, Copy, Default)]
pub(crate) enum Format {
    #[default]
    Ndjson,
    Sse(Option<Duration>),
    Binary,
}

impl Format {
    pub(crate) fn read(handler: &Bound<'_, PyAny>) -> PyResult<Self> {
        let (mode, heartbeat): (String, Option<f64>) =
            handler.getattr("__hug_stream__")?.extract()?;
        match (mode.as_str(), heartbeat) {
            ("ndjson", None) => Ok(Self::Ndjson),
            ("binary", None) => Ok(Self::Binary),
            ("sse", None) => Ok(Self::Sse(None)),
            ("sse", Some(seconds)) if (0.001..=86400.).contains(&seconds) => {
                Ok(Self::Sse(Some(Duration::from_secs_f64(seconds))))
            }
            _ => Err(PyValueError::new_err("Invalid stream format or heartbeat.")),
        }
    }
}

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
    format: Format,
    tx: mpsc::Sender<Bytes>,
    shutdown: cancel::Flag,
    runtime: tokio::runtime::Handle,
}

fn encode(format: Format, item: &Bound<'_, PyAny>) -> PyResult<Bytes> {
    let too_large = || PyValueError::new_err("Stream record exceeds 64 KiB");
    if matches!(format, Format::Binary) {
        let bytes = item.cast_exact::<PyBytes>()?.as_bytes();
        if bytes.len() > MAX_RECORD {
            return Err(too_large());
        }
        return Ok(Bytes::copy_from_slice(bytes));
    }
    let mut record = Record(Vec::new());
    let sse = matches!(format, Format::Sse(_));
    // Ordinary projections use lists for tuples. Only a validated SSE
    // envelope carries metadata, and only its data goes through JSON.
    let value = if sse && item.is_exact_instance_of::<PyTuple>() {
        let (data, event, id, retry): (
            Bound<'_, PyAny>,
            Option<String>,
            Option<String>,
            Option<u32>,
        ) = item.extract()?;
        if let Some(event) = event {
            writeln!(record, "event: {event}").map_err(|_| too_large())?;
        }
        if let Some(id) = id {
            writeln!(record, "id: {id}").map_err(|_| too_large())?;
        }
        if let Some(retry) = retry {
            writeln!(record, "retry: {retry}").map_err(|_| too_large())?;
        }
        projected(&data)?
    } else {
        projected(item)?
    };
    // Compact JSON escapes CR and LF, so values cannot introduce SSE fields.
    if sse {
        record.write_all(b"data: ").map_err(|_| too_large())?;
    }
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
                    slot.send(encode(self.format, item)?);
                    return Ok(true);
                }
                Err(mpsc::error::TrySendError::Full(())) => return Ok(false),
                Err(mpsc::error::TrySendError::Closed(())) => {}
            }
        }
        Err(PyBrokenPipeError::new_err("Stream closed"))
    }

    fn __call__(&self, py: Python<'_>, item: &Bound<'_, PyAny>) -> PyResult<()> {
        let mut data = encode(self.format, item)?;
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
    heartbeat: Option<time::Interval>,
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
            Poll::Ready(Ok(record)) => {
                if let Some(timer) = &mut self.heartbeat {
                    timer.reset();
                }
                Poll::Ready(record.map(Ok))
            }
            Poll::Pending
                if self
                    .heartbeat
                    .as_mut()
                    .is_some_and(|timer| timer.poll_tick(cx).is_ready()) =>
            {
                Poll::Ready(Some(Ok(Bytes::from_static(b": keep-alive\n\n"))))
            }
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

pub(super) async fn serve(
    State(site): State<Shared>,
    headers: HeaderMap,
    uri: axum::http::Uri,
    RawQuery(raw): RawQuery,
    context: Option<axum::Extension<super::Context>>,
    verb: axum::http::Method,
    request: axum::extract::Request,
) -> Result<Response, StatusCode> {
    let caller = credential(&site, &headers, uri.path(), context)?;
    let mut input = fields::decode(raw.as_deref().unwrap_or_default())?;
    let mut captures = super::paths::values(&site.path, uri.path())?;
    let method = super::profile::method_key(verb.as_str());
    let payload = if method == "POST" {
        let body = Bytes::from_request(request, &())
            .await
            .map_err(|e| e.status())?;
        match super::body::parse(&site.app, &headers, body).await {
            Ok((args, source, None, raw)) => Some((args, source, raw)),
            Ok(_) => return Err(StatusCode::UNSUPPORTED_MEDIA_TYPE),
            Err(response) => return Ok(response),
        }
    } else {
        None
    };
    if let Err(issue) = super::collect_http(
        &site,
        &headers,
        &mut input,
        payload.as_ref().map(|p| &p.0),
        &mut captures,
    ) {
        return super::rejected_input(
            &site,
            method,
            caller,
            vec![issue],
            &input.into_keys().collect::<Vec<_>>(),
        )
        .await;
    }
    let (input, source, raw) = if let Some(payload) = payload {
        payload
    } else {
        (input, Source::Query, None)
    };
    let gathered_query = site.gathered_query(&captures);
    let args = match site.measure(method, "binding", || {
        site.app.bind_http(
            input,
            source,
            captures,
            raw.as_deref(),
            site.app.http_inputs.body.as_deref(),
        )
    }) {
        Ok(args) => args,
        Err(errors) => {
            return super::rejected_input(&site, method, caller, errors, &gathered_query).await
        }
    };
    let (permit, waiting) = site.admit(method).await?;
    let (tx, rx) = mpsc::channel(2);
    let format = site.app.stream;
    let emit = Emit {
        format,
        tx,
        shutdown: site.shutdown.clone(),
        runtime: tokio::runtime::Handle::current(),
    };
    let trace = super::telemetry::admitted();
    let (guard, task) = cancel::start(site.shutdown.clone(), move || {
        let _permit = permit;
        site.measure(method, "callback", || {
            Python::attach(|py| {
                let _scope = trace.as_ref().and_then(|trace| trace.enter(py));
                let result = App::kwargs(py, args, &site.app.plan.fields).and_then(|kwargs| {
                    let function = site.app.function.bind(py);
                    if let Some((path, headers, context)) = caller.request {
                        function.call(
                            (
                                caller.authorization,
                                path,
                                headers,
                                context.as_deref(),
                                emit,
                            ),
                            Some(&kwargs),
                        )
                    } else {
                        function.call((caller.authorization, emit), Some(&kwargs))
                    }
                });
                // The producer returns None. A credential challenge arrives
                // before the first record and uses the ordinary HTTP encoding.
                let reply = result.and_then(|value| {
                    if value.is_none() {
                        Ok(Ok(()))
                    } else {
                        Ok(Err(super::response::decode(&value)?.0.into_response()))
                    }
                });
                reply.map_err(|e| match site.app.rejection(py, &e) {
                    Some(issues) => site.binding_errors(method, issues, &gathered_query),
                    None => application_error(py, e, site.quiet_errors()).into_response(),
                })?
            })
        })
    });
    let mut records = Records {
        _guard: guard,
        waiting,
        rx,
        task,
        first: None,
        heartbeat: None,
        interrupted: false,
        end: None,
    };
    // Resolve authorization and the first projection before committing status.
    records.first = match poll_fn(|cx| records.next_record(cx)).await {
        Ok(first) => first,
        Err(response) => return Ok(response),
    };
    let media = match format {
        Format::Ndjson => "application/x-ndjson",
        Format::Binary => "application/octet-stream",
        Format::Sse(heartbeat) => {
            // The first record resets the interval. Never send a comment
            // while waiting for authorization or the first projection.
            records.heartbeat = heartbeat.map(|period| {
                let mut timer = time::interval(period);
                timer.set_missed_tick_behavior(time::MissedTickBehavior::Delay);
                timer
            });
            "text/event-stream"
        }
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
