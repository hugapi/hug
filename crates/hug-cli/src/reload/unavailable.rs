//! Answer on the development socket while no application worker can serve it.

use axum::{
    body::{to_bytes, Body},
    http::{header, Method, Request, StatusCode},
    response::{IntoResponse, Response},
};
use hyper::{body::Incoming, server::conn::http1, service::service_fn};
use hyper_util::rt::TokioIo;
use std::{
    convert::Infallible,
    io,
    net::{SocketAddr, TcpListener},
    time::Duration,
};
use tokio::{
    sync::Semaphore,
    task::JoinHandle,
    time::{sleep, timeout_at, Instant},
};

// Old connections can outlive their accept loop. Keep one bound across reloads.
static CONNECTIONS: Semaphore = Semaphore::const_new(32);
const DEADLINE: Duration = Duration::from_millis(500);
const BODY_LIMIT: usize = 64 * 1024;

pub(super) fn serve(listener: &TcpListener) -> io::Result<JoinHandle<()>> {
    let addr = listener.local_addr()?;
    let socket = listener.try_clone()?;
    socket.set_nonblocking(true)?;
    let listener = tokio::net::TcpListener::from_std(socket)?;
    Ok(tokio::spawn(async move {
        loop {
            let Ok((stream, _)) = listener.accept().await else {
                // Avoid a tight retry loop on resource exhaustion.
                sleep(Duration::from_millis(50)).await;
                continue;
            };
            let deadline = Instant::now() + DEADLINE;
            let Ok(permit) = CONNECTIONS.try_acquire() else {
                // Never queue this accepted request for a replacement worker.
                continue;
            };
            // Aborting the accept loop must not cancel responses in progress.
            tokio::spawn(async move {
                let _permit = permit;
                let service = service_fn(move |request: Request<Incoming>| {
                    respond(request.map(Body::new), addr)
                });
                let connection = http1::Builder::new()
                    .keep_alive(false)
                    .max_buf_size(16 * 1024)
                    .serve_connection(TokioIo::new(stream), service);
                let _ = timeout_at(deadline, connection).await;
            });
        }
    }))
}

async fn respond(request: Request<Body>, addr: SocketAddr) -> Result<Response, Infallible> {
    let host = addr.to_string();
    let headers = request.headers();
    let allowed = headers.get_all(header::HOST).iter().eq([host.as_str()])
        && (!headers.contains_key(header::ORIGIN)
            || headers
                .get_all(header::ORIGIN)
                .iter()
                .eq([format!("http://{host}").as_str()]))
        && request
            .uri()
            .authority()
            .is_none_or(|value| value.as_str() == host);

    // Read small bodies before closing the socket so a POST can receive the
    // status. No request data is forwarded, logged or retained for replay.
    let is_get = request.method() == Method::GET;
    let body = to_bytes(request.into_body(), BODY_LIMIT).await;
    let (status, message) = if !allowed {
        (StatusCode::FORBIDDEN, "Forbidden.")
    } else if body.is_err() {
        (
            StatusCode::PAYLOAD_TOO_LARGE,
            "Cannot read this request during reload.",
        )
    } else {
        (
            StatusCode::SERVICE_UNAVAILABLE,
            if is_get {
                "Hug is unavailable during reload. This request did not run. \
                 Refresh after startup. If this continues, check the terminal running hug dev."
            } else {
                "Hug is unavailable during reload. This request did not run."
            },
        )
    };
    Ok((
        status,
        [
            (header::CACHE_CONTROL, "no-store"),
            (header::CONNECTION, "close"),
        ],
        message,
    )
        .into_response())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[tokio::test]
    async fn only_get_suggests_a_manual_refresh() {
        let addr: SocketAddr = "127.0.0.1:8000".parse().unwrap();
        for method in [Method::GET, Method::POST, Method::PATCH, Method::DELETE] {
            let request = Request::builder()
                .method(&method)
                .header(header::HOST, addr.to_string())
                .body(Body::empty())
                .unwrap();
            let response = respond(request, addr).await.unwrap();
            assert_eq!(response.status(), StatusCode::SERVICE_UNAVAILABLE);
            for key in ["retry-after", "refresh", "location"] {
                assert!(!response.headers().contains_key(key));
            }
            let body = to_bytes(response.into_body(), 512).await.unwrap();
            let text = std::str::from_utf8(&body).unwrap();
            if method == Method::GET {
                assert!(text.contains("Refresh after startup"));
                assert!(text.contains("terminal running hug dev"));
            } else {
                assert_eq!(
                    text,
                    "Hug is unavailable during reload. This request did not run."
                );
            }
        }
    }

    #[tokio::test]
    async fn only_local_requests_get_the_unavailable_response() {
        let host = "127.0.0.1:8000";
        let origin = "http://127.0.0.1:8000";
        let addr = host.parse().unwrap();
        let local = || Request::post("/write").header(header::HOST, host);
        for builder in [local(), local().header(header::ORIGIN, origin)] {
            let request = builder.body(Body::from(vec![0; BODY_LIMIT])).unwrap();
            let response = respond(request, addr).await.unwrap();
            assert_eq!(response.status(), StatusCode::SERVICE_UNAVAILABLE);
            assert_eq!(response.headers()[header::CACHE_CONTROL], "no-store");
            assert_eq!(response.headers()[header::CONNECTION], "close");
        }
        for builder in [
            Request::get("/"),
            Request::get("/").header(header::HOST, "localhost:8000"),
            local().header(header::HOST, host),
            local().header(header::ORIGIN, "null"),
            local().header(header::ORIGIN, "http://127.0.0.1:8001"),
            local()
                .header(header::ORIGIN, origin)
                .header(header::ORIGIN, origin),
        ] {
            let request = builder.body(Body::empty()).unwrap();
            let response = respond(request, addr).await.unwrap();
            assert_eq!(response.status(), StatusCode::FORBIDDEN);
        }
        let large = local().body(Body::from(vec![0; BODY_LIMIT + 1])).unwrap();
        assert_eq!(
            respond(large, addr).await.unwrap().status(),
            StatusCode::PAYLOAD_TOO_LARGE
        );
    }
}
