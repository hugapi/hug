//! Local editor. Both transports select discovered targets by ID.
#![forbid(unsafe_code)]

mod browser;
mod editor;
mod folder;
mod history;
mod jump;
mod layout;
mod library;
mod library_workspace;
mod model_edit;
mod pages;
mod pipe;
mod refresh;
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
    process::ExitCode,
    sync::Arc,
};
use tokio::{net::TcpListener, sync::Semaphore};

// A library launch has no writable project or discovered application targets.
// Bind the selected search root once, before accepting either transport.
enum Workspace {
    Folder(folder::Folder),
    Project(Box<Project>),
    Library(library::Library),
}

impl Workspace {
    fn handle(
        &self,
        action: Action,
        runner: &std::sync::Mutex<run::Runner>,
    ) -> Result<serde_json::Value, String> {
        let control = || {
            runner
                .try_lock()
                .map_err(|_| "An application operation is in progress.")
        };
        match (self, action) {
            (
                Self::Library(lib),
                Action::LibraryReview {
                    module,
                    name,
                    revision,
                    surface,
                    types,
                },
            ) => control()?.review_library(lib, module, name, revision, surface, types),
            (Self::Library(lib), Action::LibraryRun { approval, trust }) => {
                control()?.run_library(lib, &approval, trust)
            }
            (
                Self::Library(lib),
                Action::LibraryInspectReview {
                    module,
                    name,
                    revision,
                },
            ) => control()?.review_inspection(lib, module, name, revision),
            (Self::Library(lib), Action::LibraryInspect { approval, trust }) => {
                control()?.inspect_library(lib, &approval, trust)
            }
            (Self::Library(lib), Action::LibraryPages {}) => lib.pages(),
            (Self::Library(lib), action @ (Action::LibraryForm(_) | Action::LibraryUndo(_))) => {
                let mut runner = control()?;
                if runner.status()?["running"] != false {
                    return Err("Stop the running application before editing a page.".into());
                }
                match action {
                    Action::LibraryForm(request) => lib.form(*request, &runner),
                    Action::LibraryUndo(request) => lib.undo(request),
                    _ => unreachable!(),
                }
            }
            (Self::Library(_), Action::RunStatus) => control()?.status(),
            (Self::Library(_), Action::Stop { id }) => control()?.stop(&id),
            (Self::Library(lib), Action::Library { module }) => lib.catalog(module.as_deref()),
            (Self::Library(_), _) => Err("Open a project to edit or run an application.".into()),
            (Self::Folder(folder), action) => folder.handle(action, runner),
            (Self::Project(project), action) => project.handle(action, runner),
        }
    }
}

#[derive(Default, serde::Deserialize, serde::Serialize)]
#[serde(deny_unknown_fields)]
struct PanelCatalog {
    panels: Vec<(String, String)>,
    warning: bool,
}

fn read_panels(input: impl std::io::Read) -> PanelCatalog {
    use std::io::Read;
    let mut bytes = Vec::new();
    if input
        .take(BODY_LIMIT as u64 + 1)
        .read_to_end(&mut bytes)
        .is_ok()
        && bytes.len() <= BODY_LIMIT
    {
        if let Ok(catalog) = serde_json::from_slice(&bytes) {
            return catalog;
        }
    }
    PanelCatalog {
        panels: Vec::new(),
        warning: true,
    }
}

#[test]
fn optional_catalog_failure_preserves_the_editor() {
    for bytes in [
        br#"{"panels":[["title","bad \ud800"]],"warning":false}"#.as_slice(),
        &vec![b'a'; BODY_LIMIT + 1],
    ] {
        let catalog = read_panels(bytes);
        assert!(catalog.warning && catalog.panels.is_empty());
    }
}

struct Session {
    catalog: PanelCatalog,
    host: String,
    token: String,
    project: Workspace,
    runner: std::sync::Mutex<run::Runner>,
    slots: Arc<Semaphore>,
}

const BODY_LIMIT: usize = 256 * 1024;
const INVALID_REQUEST: &str = "Use a valid hug studio request.";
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
        // As in hug's HTTP adapter, discard small bodies before replying.
        // Windows can reset a socket closed with unread request data. Never
        // parse a denied body or hold the response for an unfinished upload.
        let _ = tokio::time::timeout(
            std::time::Duration::from_millis(500),
            axum::body::to_bytes(req.into_body(), BODY_LIMIT),
        )
        .await;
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

// serde_json may turn an oversized integer token into a float. Check
// original tokens before accepting edits to an independent expectation.
fn decode_action(body: &[u8]) -> Option<Action> {
    let action = serde_json::from_slice::<Action>(body).ok()?;
    if matches!(action, Action::ExampleChange { .. }) && !hug_source::example_integers_fit(body) {
        return None;
    }
    Some(action)
}

async fn api(State(session): State<Arc<Session>>, body: axum::body::Bytes) -> Response {
    let Some(action) = decode_action(&body) else {
        return (
            StatusCode::BAD_REQUEST,
            Json(json!({"error":INVALID_REQUEST})),
        )
            .into_response();
    };
    if matches!(action, Action::ExtensionPanels {}) {
        return Json(&session.catalog).into_response();
    }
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

fn asset(kind: &'static str, data: impl Into<Body>) -> impl IntoResponse {
    ([(header::CONTENT_TYPE, kind)], data.into())
}

fn router(session: Arc<Session>) -> Router {
    let index = match &session.project {
        Workspace::Library(_) => include_str!("../static/library.html"),
        Workspace::Project(_) | Workspace::Folder(_) => include_str!("../static/index.html"),
    };
    Router::new()
        .route("/", get(move || async move { Html(index) }))
        .route(
            "/icon.png",
            get(|| async { asset("image/png", &include_bytes!("../hug_studio/icon.png")[..]) }),
        )
        .route(
            "/logo.png",
            get(|| async { asset("image/png", &include_bytes!("../hug_studio/logo.png")[..]) }),
        )
        .route(
            "/api.js",
            get(|| async { asset("text/javascript", include_str!("../static/api.js")) }),
        )
        .route(
            "/library.js",
            get(|| async { asset("text/javascript", include_str!("../static/library.js")) }),
        )
        .route(
            "/library.css",
            get(|| async { asset("text/css", include_str!("../static/library.css")) }),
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
            "/project_tree.js",
            get(|| async { asset("text/javascript", include_str!("../static/project_tree.js")) }),
        )
        .route(
            "/overview.js",
            get(|| async { asset("text/javascript", include_str!("../static/overview.js")) }),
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
            "/filters.js",
            get(|| async { asset("text/javascript", include_str!("../static/filters.js")) }),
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
        .layer(DefaultBodyLimit::max(BODY_LIMIT))
        .layer(middleware::from_fn_with_state(session.clone(), guard))
        .with_state(session)
}

async fn run() -> Result<(), String> {
    let mut args: Vec<_> = env::args().skip(1).collect();
    if args == ["--protocol"] {
        println!("{}", hug_core::PROTOCOL_TAG);
        return Ok(());
    }
    let open = !args.last().is_some_and(|s| s == "--no-open");
    if !open {
        args.pop();
    }
    // Never execute the supplied CLI path to discover its version. The
    // installed launcher provides its own tag after checking the worker.
    let [args @ .., flag, tag] = args.as_slice() else {
        return Err("Use hug design [FUNCTION | .] [--no-open].".into());
    };
    if flag != "--hug-protocol" || tag != hug_core::PROTOCOL_TAG {
        return Err("Incompatible or missing hug protocol. Reinstall hug and hug-studio together from matching builds, then use hug design.".into());
    }
    let (catalog, args) = match args {
        [first, rest @ ..] if first == "--studio-panels" => (read_panels(io::stdin()), rest),
        _ => (PanelCatalog::default(), args),
    };
    let (pipe, native, args) = match args {
        [first, rest @ ..] if first == "--studio-native-pipe" => (true, true, rest),
        [first, rest @ ..] if first == "--studio-pipe" => (true, false, rest),
        _ => (false, false, args),
    };
    // Only a separate reviewed Run action can start the installed sibling CLI.
    let project = match args {
        [a, project, b, target, c, root, d, kind, h, hug]
            if a == "--project"
                && b == "--library"
                && c == "--library-root"
                && d == "--library-kind"
                && h == "--hug"
                && [project, root, hug]
                    .iter()
                    .all(|path| Path::new(path).is_absolute()) =>
        {
            Workspace::Library(
                library::Library::open(Path::new(root), kind, target)?
                    .with_project(Path::new(project))?,
            )
        }
        [a, directory, h, hug]
            if a == "--project" && h == "--hug" && Path::new(hug).is_absolute() =>
        {
            folder::Folder::open(Path::new(directory))?
        }
        [a, path, h, hug] if a == "--source" && h == "--hug" && Path::new(hug).is_absolute() => {
            Workspace::Project(Box::new(Project::file(Path::new(path))?))
        }
        [a, path, b, name, h, hug]
            if a == "--source"
                && b == "--function"
                && h == "--hug"
                && Path::new(hug).is_absolute() =>
        {
            Workspace::Project(Box::new(Project::one(Path::new(path), name)?))
        }
        _ => return Err("Use hug design [FUNCTION | .] [--no-open].".into()),
    };
    let hug = Path::new(args.last().ok_or("Missing hug CLI.")?);
    let runner = std::sync::Mutex::new(if native {
        run::Runner::native(hug)
    } else {
        run::Runner::new(hug)
    });
    if pipe {
        return pipe::serve(&project, &runner).map_err(|e| e.to_string());
    }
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
        catalog,
        host,
        token,
        project,
        runner,
        slots: Arc::new(Semaphore::new(4)),
    }));
    println!("{url}");
    io::stdout().flush().map_err(|e| e.to_string())?;
    if open {
        browser::open(url);
    }
    axum::serve(listener, service)
        .with_graceful_shutdown(shutdown())
        .await
        .map_err(|e| e.to_string())
}

#[test]
fn installed_adapter_names_the_compiled_protocol() {
    let tag = format!("PROTOCOL_TAG = {:?}", hug_core::PROTOCOL_TAG);
    // Source distributions stage the Python package at the archive root.
    let root = Path::new(env!("CARGO_MANIFEST_DIR"));
    let package = if root.join("pyproject.toml").is_file() {
        root
    } else {
        root.parent().unwrap()
    };
    assert!(
        std::fs::read_to_string(package.join("hug_studio/__init__.py"))
            .unwrap()
            .lines()
            .any(|line| line == tag)
    );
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
            eprintln!("hug studio: {message}");
            ExitCode::FAILURE
        }
    }
}
