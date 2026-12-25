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
    process::{Command, Stdio},
    sync::Arc,
};
use tokio::sync::Mutex;

pub fn run(root: &Path, args: impl Iterator<Item = String>) -> Result<u8, String> {
    let args: Vec<_> = args.collect();
    let root = root.canonicalize().map_err(|e| e.to_string())?;
    match args.as_slice() {
        [flag] if flag == "--explain" => println!("{}", docs::explain(&root)?),
        [flag, output] if flag == "--build" => {
            let files = docs::build(&root)?;
            docs::export(&files, Path::new(output))?;
            println!("Wrote {} files to {output}", files.len());
        }
        [] => preview(root, true)?,
        [flag] if flag == "--no-open" => preview(root, false)?,
        _ => return Err("Usage: hug docs . [--no-open | --explain | --build DIR]".into()),
    }
    Ok(0)
}

struct Preview {
    host: String,
    root: PathBuf,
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
    if key.ends_with(".html") {
        let root = site.root.clone();
        match tokio::task::spawn_blocking(move || docs::build(&root)).await {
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

fn preview(root: PathBuf, open: bool) -> Result<(), String> {
    let files = Mutex::new(docs::build(&root)?);
    serve(open, |host| {
        Router::new()
            .fallback(get(page))
            .with_state(Arc::new(Preview { host, root, files }))
    })
}

pub(super) fn serve(open: bool, build: impl FnOnce(String) -> Router) -> Result<(), String> {
    tokio::runtime::Builder::new_current_thread()
        .enable_all()
        .build()
        .map_err(|e| e.to_string())?
        .block_on(async move {
            let listener = tokio::net::TcpListener::bind(("127.0.0.1", 0)).await?;
            let host = listener.local_addr()?.to_string();
            let url = format!("http://{host}/");
            let router = build(host);
            println!("{url}");
            io::stdout().flush()?;
            if open {
                std::thread::spawn(move || {
                    #[cfg(windows)]
                    let launcher = "explorer.exe";
                    #[cfg(target_os = "macos")]
                    let launcher = "open";
                    #[cfg(not(any(windows, target_os = "macos")))]
                    let launcher = "xdg-open";
                    let opened = Command::new(launcher)
                        .arg(&url)
                        .stdin(Stdio::null())
                        .stdout(Stdio::null())
                        .status();
                    if !opened.is_ok_and(|s| s.success()) {
                        eprintln!("Open {url} in a browser.");
                    }
                });
            }
            axum::serve(listener, router)
                .with_graceful_shutdown(async {
                    let _ = tokio::signal::ctrl_c().await;
                })
                .await
        })
        .map_err(|e| e.to_string())
}
