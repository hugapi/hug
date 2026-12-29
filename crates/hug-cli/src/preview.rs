//! Serve only the completed export. A failed rebuild must not partly replace it.
use crate::docs;
use axum::{
    extract::State,
    http::{HeaderMap, StatusCode, Uri},
    response::{IntoResponse, Response},
    routing::get,
    Router,
};
use std::{
    collections::BTreeMap,
    io::{self, Write},
    path::{Path, PathBuf},
    sync::Arc,
};
use tokio::sync::Mutex;

pub fn run(root: Option<&Path>, args: impl Iterator<Item = String>) -> Result<u8, String> {
    let (filters, args) = crate::project::Filters::parse(&args.collect::<Vec<_>>())?;
    // Keep --build and its destination together. Strip at most one opt-in.
    let (examples, args) = match args.as_slice() {
        [first, rest @ ..] if root.is_some() && first == "--examples" => (true, rest),
        [rest @ .., last] if root.is_some() && last == "--examples" => (true, rest),
        all => (false, all),
    };
    let root = root
        .map(Path::canonicalize)
        .transpose()
        .map_err(|e| e.to_string())?;
    let build = || match &root {
        Some(path) => docs::build(path, examples, &filters),
        None => docs::manual::build(),
    };
    match args {
        [flag, output]
            if flag == "--build"
                && !matches!(
                    output.as_str(),
                    "" | "--no-open" | "--explain" | "--examples" | "--build"
                ) =>
        {
            let files = build()?;
            docs::export(&files, Path::new(output))?;
            println!("Wrote {} files to {output}", files.len());
        }
        [] => preview(build()?, root, true, examples, filters)?,
        [flag] if flag == "--no-open" => preview(build()?, root, false, examples, filters)?,
        _ => match root {
            Some(path) if args == ["--explain"] => {
                println!("{}", docs::explain(&path, examples)?)
            }
            Some(_) => {
                return Err(
                    "Usage: hug docs . [--examples] [--no-open | --explain | --build DIR]\n\
                     Choose one mode. Use --examples once, before or after the mode.\n\
                     Try hug docs . --build site --examples to export reviewed examples."
                        .into(),
                )
            }
            None => return Err("Usage: hug docs --manual [--no-open | --build DIR]".into()),
        },
    }
    Ok(0)
}

struct Preview {
    filters: crate::project::Filters,
    examples: bool,
    host: String,
    root: Option<PathBuf>,
    files: Mutex<BTreeMap<String, Vec<u8>>>,
}

fn content_type(key: &str) -> &'static str {
    match key
        .rsplit('.')
        .next()
        .unwrap_or_default()
        .to_ascii_lowercase()
        .as_str()
    {
        "html" => "text/html; charset=utf-8",
        "css" => "text/css; charset=utf-8",
        "js" => "text/javascript; charset=utf-8",
        "json" => "application/json",
        "png" => "image/png",
        "jpg" | "jpeg" => "image/jpeg",
        "gif" => "image/gif",
        "webp" => "image/webp",
        _ => "application/octet-stream",
    }
}

async fn page(
    State(site): State<Arc<Preview>>,
    uri: Uri,
    headers: HeaderMap,
) -> Result<Response, StatusCode> {
    if headers.get("host").and_then(|h| h.to_str().ok()) != Some(&site.host)
        || headers
            .get("origin")
            .is_some_and(|h| h != format!("http://{}", site.host).as_str())
    {
        return Err(StatusCode::FORBIDDEN);
    }
    let mut key = percent_encoding::percent_decode_str(uri.path().trim_start_matches('/'))
        .decode_utf8()
        .map_err(|_| StatusCode::BAD_REQUEST)?
        .into_owned();
    if key.is_empty() || key.ends_with('/') {
        key.push_str("index.html");
    }
    let mut files = site.files.lock().await;
    let mut stale = false;
    // Refresh on page navigation. Assets come from the same completed generation.
    if let Some(root) = site.root.as_ref().filter(|_| key.ends_with(".html")) {
        let root = root.clone();
        let examples = site.examples;
        let filters = site.filters.clone();
        match tokio::task::spawn_blocking(move || docs::build(&root, examples, &filters)).await {
            Ok(Ok(next)) => *files = next,
            outcome => {
                stale = true;
                let message = match outcome {
                    Ok(Err(reason)) => reason,
                    _ => "Documentation renderer failed.".into(),
                };
                eprintln!("hug: Showing previous documentation. {message}");
            }
        }
    }
    let mut body = files.get(&key).ok_or(StatusCode::NOT_FOUND)?.clone();
    if stale {
        let page = String::from_utf8(body).map_err(|_| StatusCode::INTERNAL_SERVER_ERROR)?;
        body=page.replacen("<body>",r#"<body><aside id="hug-stale" role="alert">This preview is out of date. Check the terminal, fix the error and reload.</aside>"#,1).into_bytes();
    }
    Ok(([
        ("content-type",content_type(&key)),
        ("x-content-type-options","nosniff"),
        ("cache-control","no-store"),
        ("content-security-policy","default-src 'none'; style-src 'self'; script-src 'self'; img-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"),
    ],body).into_response())
}

fn preview(
    files: BTreeMap<String, Vec<u8>>,
    root: Option<PathBuf>,
    open: bool,
    examples: bool,
    filters: crate::project::Filters,
) -> Result<(), String> {
    let files = Mutex::new(files);
    serve(open, |host| {
        Router::new()
            .fallback(get(page))
            .with_state(Arc::new(Preview {
                host,
                filters,
                root,
                files,
                examples,
            }))
    })
}

// Subscribe before publishing the preview URL or spawning its form worker.
// Windows can target a single process group with Ctrl+Break.
pub(super) fn shutdown() -> io::Result<impl std::future::Future<Output = ()>> {
    #[cfg(unix)]
    let (mut interrupt, mut terminate) = {
        use tokio::signal::unix::{signal, SignalKind};
        (
            signal(SignalKind::interrupt())?,
            signal(SignalKind::terminate())?,
        )
    };
    #[cfg(windows)]
    let (mut interrupt, mut terminate) = {
        use tokio::signal::windows::{ctrl_break, ctrl_c};
        (ctrl_c()?, ctrl_break()?)
    };
    Ok(async move {
        tokio::select! {
            _ = interrupt.recv() => {},
            _ = terminate.recv() => {},
        }
    })
}

pub(super) fn serve(open: bool, build: impl FnOnce(String) -> Router) -> Result<(), String> {
    tokio::runtime::Builder::new_current_thread()
        .enable_all()
        .build()
        .map_err(|e| e.to_string())?
        .block_on(async move {
            let stop = shutdown()?;
            let listener = tokio::net::TcpListener::bind(("127.0.0.1", 0)).await?;
            let host = listener.local_addr()?.to_string();
            let url = format!("http://{host}/");
            let router = build(host);
            println!("{url}");
            io::stdout().flush()?;
            if open {
                hug_launch::open_local(listener.local_addr()?.port());
            }
            axum::serve(listener, router)
                .with_graceful_shutdown(stop)
                .await
        })
        .map_err(|e| e.to_string())
}
