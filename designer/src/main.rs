//! Local editor. The web client can select a discovered target by ID only.
#![forbid(unsafe_code)]

mod editor;
mod history;
mod jump;
mod layout;
mod pages;
mod repair;
mod run;
mod storage;
mod transaction;

use axum::{
    body::Body,
    extract::{DefaultBodyLimit, Request, State},
    http::{header, HeaderValue, StatusCode},
    middleware::{self, Next},
    response::{Html, IntoResponse, Response},
    routing::{get, post},
    Json, Router,
};
use editor::{Action, Project};
use serde_json::json;
use std::{
    env,
    io::{self, Write},
    path::Path,
    process::{Command, ExitCode, Stdio},
    sync::Arc,
};
use tokio::{net::TcpListener, sync::Semaphore};

struct Session {
    host: String,
    token: String,
    project: Project,
    runner: std::sync::Mutex<run::Runner>,
    slots: Arc<Semaphore>,
}

const POLICY: &str = "default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self'; connect-src 'self'; frame-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'";

async fn guard(State(session): State<Arc<Session>>, req: Request, next: Next) -> Response {
    let headers = req.headers();
    let origin = format!("http://{}", session.host);
    let exact = |key: &str, expected: &str| headers.get_all(key).iter().eq([expected]);
    let protected = req.uri().path() == "/api";
    if !exact("host", &session.host)
        || ((protected || headers.contains_key(header::ORIGIN)) && !exact("origin", &origin))
        || (protected && !exact("x-guibuilder", &session.token))
    {
        return StatusCode::FORBIDDEN.into_response();
    }
    let mut res = next.run(req).await;
    for (name, value) in [
        ("cache-control", "no-store"),
        ("referrer-policy", "same-origin"),
        ("content-security-policy", POLICY),
        ("x-content-type-options", "nosniff"),
        ("cross-origin-resource-policy", "same-origin"),
        ("cross-origin-opener-policy", "same-origin"),
    ] {
        res.headers_mut()
            .insert(name, HeaderValue::from_static(value));
    }
    res
}

async fn api(State(session): State<Arc<Session>>, body: axum::body::Bytes) -> Response {
    let Ok(action) = serde_json::from_slice::<Action>(&body) else {
        return (
            StatusCode::BAD_REQUEST,
            Json(json!({"error":"Use a valid GuiBuilder request."})),
        )
            .into_response();
    };
    let Ok(permit) = session.slots.clone().try_acquire_owned() else {
        return StatusCode::TOO_MANY_REQUESTS.into_response();
    };
    match tokio::task::spawn_blocking(move || {
        let _permit = permit;
        session.project.handle(action, &session.runner)
    })
    .await
    {
        Ok(Ok(data)) => Json(data).into_response(),
        Ok(Err(message)) => (StatusCode::CONFLICT, Json(json!({"error":message}))).into_response(),
        Err(_) => StatusCode::INTERNAL_SERVER_ERROR.into_response(),
    }
}

fn asset(kind: &'static str, data: &'static str) -> impl IntoResponse {
    ([(header::CONTENT_TYPE, kind)], Body::from(data))
}

fn router(session: Arc<Session>) -> Router {
    Router::new()
        .route(
            "/",
            get(|| async { Html(include_str!("../static/index.html")) }),
        )
        .route(
            "/editor.js",
            get(|| async { asset("text/javascript", include_str!("../static/editor.js")) }),
        )
        .route(
            "/editor.css",
            get(|| async { asset("text/css", include_str!("../static/editor.css")) }),
        )
        .route(
            "/controls.js",
            get(|| async { asset("text/javascript", include_str!("../static/controls.js")) }),
        )
        .route(
            "/layout.js",
            get(|| async { asset("text/javascript", include_str!("../static/layout.js")) }),
        )
        .route(
            "/compose.js",
            get(|| async { asset("text/javascript", include_str!("../static/compose.js")) }),
        )
        .route(
            "/examples.js",
            get(|| async { asset("text/javascript", include_str!("../static/examples.js")) }),
        )
        .route(
            "/site.js",
            get(|| async { asset("text/javascript", include_str!("../static/site.js")) }),
        )
        .route(
            "/management.js",
            get(|| async { asset("text/javascript", include_str!("../static/management.js")) }),
        )
        .route(
            "/signature.js",
            get(|| async { asset("text/javascript", include_str!("../static/signature.js")) }),
        )
        .route(
            "/functions.js",
            get(|| async { asset("text/javascript", include_str!("../static/functions.js")) }),
        )
        .route(
            "/suggest.js",
            get(|| async { asset("text/javascript", include_str!("../static/suggest.js")) }),
        )
        .route(
            "/insert.js",
            get(|| async { asset("text/javascript", include_str!("../static/insert.js")) }),
        )
        .route(
            "/checks.js",
            get(|| async { asset("text/javascript", include_str!("../static/checks.js")) }),
        )
        .route(
            "/table.js",
            get(|| async { asset("text/javascript", include_str!("../static/table.js")) }),
        )
        .route(
            "/success.js",
            get(|| async { asset("text/javascript", include_str!("../static/success.js")) }),
        )
        .route("/api", post(api))
        .layer(DefaultBodyLimit::max(256 * 1024))
        .layer(middleware::from_fn_with_state(session.clone(), guard))
        .with_state(session)
}

fn open_editor(url: String) {
    #[cfg(windows)]
    let launcher = "explorer.exe";
    #[cfg(target_os = "macos")]
    let launcher = "/usr/bin/open";
    #[cfg(not(any(windows, target_os = "macos")))]
    let launcher = "xdg-open";
    let result = Command::new(launcher)
        .arg(url)
        .stdin(Stdio::null())
        .stdout(Stdio::null())
        .stderr(Stdio::null())
        .status();
    if !result.is_ok_and(|s| s.success()) {
        eprintln!("Open the private link above in a local browser.");
    }
}

async fn run() -> Result<(), String> {
    let mut args: Vec<_> = env::args().skip(1).collect();
    let open = !args.last().is_some_and(|s| s == "--no-open");
    if !open {
        args.pop();
    }
    // Only a separate reviewed Run action can start the installed sibling CLI.
    let project = match args.as_slice() {
        [a, directory, h, hug]
            if a == "--project" && h == "--hug" && Path::new(hug).is_absolute() =>
        {
            Project::discover(Path::new(directory))?
        }
        [a, path, h, hug] if a == "--source" && h == "--hug" && Path::new(hug).is_absolute() => {
            Project::file(Path::new(path))?
        }
        [a, path, b, name, h, hug]
            if a == "--source"
                && b == "--function"
                && h == "--hug"
                && Path::new(hug).is_absolute() =>
        {
            Project::one(Path::new(path), name)?
        }
        _ => return Err("Use hug design [FUNCTION | .] [--no-open].".into()),
    };
    let hug = Path::new(args.last().ok_or("Missing Hug CLI.")?);
    let listener = TcpListener::bind(("127.0.0.1", 0))
        .await
        .map_err(|e| e.to_string())?;
    let host = listener
        .local_addr()
        .map_err(|e| e.to_string())?
        .to_string();
    let mut bytes = [0; 32];
    getrandom::fill(&mut bytes).map_err(|_| "Could not start a private session.")?;
    let token: String = bytes.iter().map(|x| format!("{x:02x}")).collect();
    let url = format!("http://{host}/#{token}");
    let service = router(Arc::new(Session {
        host,
        token,
        project,
        runner: std::sync::Mutex::new(run::Runner::new(hug)),
        slots: Arc::new(Semaphore::new(4)),
    }));
    println!("{url}");
    io::stdout().flush().map_err(|e| e.to_string())?;
    if open {
        std::thread::spawn(move || open_editor(url));
    }
    axum::serve(listener, service)
        .with_graceful_shutdown(shutdown())
        .await
        .map_err(|e| e.to_string())
}

async fn shutdown() {
    #[cfg(unix)]
    if let Ok(mut term) = tokio::signal::unix::signal(tokio::signal::unix::SignalKind::terminate())
    {
        tokio::select! {
            _=term.recv()=>{},
            _=tokio::signal::ctrl_c()=>{},
        }
        return;
    }
    let _ = tokio::signal::ctrl_c().await;
}

#[tokio::main(flavor = "current_thread")]
async fn main() -> ExitCode {
    match run().await {
        Ok(()) => ExitCode::SUCCESS,
        Err(message) => {
            eprintln!("GuiBuilder: {message}");
            ExitCode::FAILURE
        }
    }
}
