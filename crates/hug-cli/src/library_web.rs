//! Import-free browser with an explicit trust action. Resolve child names only from the selected package.
use crate::{docs::escape, library::Selection, preview};
use axum::{
    extract::State,
    http::{HeaderMap, StatusCode, Uri},
    response::Html,
    routing::get,
    Router,
};
use hug_source::library;
use std::{fmt::Write, sync::Arc};

mod process;
use axum::{extract::DefaultBodyLimit, response::IntoResponse, routing::post, Form};
use std::collections::{BTreeMap, VecDeque};
use std::sync::Mutex;

const SCALAR_HELP: &str = "<p>str passes one text value, even with commas. For a list of numbers, use a typed Python wrapper.</p>";

struct Browser {
    host: String,
    selected: Selection,
    reviews: Mutex<VecDeque<(String, Review)>>,
    running: tokio::sync::Mutex<Option<process::Running>>,
}
enum Step {
    Inspect,
    Open,
    Inspected(Vec<String>),
}

struct Review {
    step: Step,
    target: String,
    origin: String,
    revision: Arc<String>,
}
fn trusted(headers: &HeaderMap, host: &str, post: bool) -> bool {
    headers.get("host").and_then(|v| v.to_str().ok()) == Some(host)
        && match headers.get("origin") {
            Some(value) => value == format!("http://{host}").as_str(),
            None => !post,
        }
}
impl Browser {
    fn issue(&self, review: Review) -> Result<String, StatusCode> {
        let mut bytes = [0; 16];
        getrandom::fill(&mut bytes).map_err(|_| StatusCode::INTERNAL_SERVER_ERROR)?;
        let token = format!("{:032x}", u128::from_le_bytes(bytes));
        let mut list = self
            .reviews
            .lock()
            .map_err(|_| StatusCode::INTERNAL_SERVER_ERROR)?;
        if list.len() >= 1024 {
            list.pop_front();
        }
        list.push_back((token.clone(), review));
        Ok(token)
    }
}

const REVIEW_HEADERS: [(&str, &str); 3] = [
    ("cache-control", "no-store"),
    ("referrer-policy", "same-origin"),
    ("content-security-policy", "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'"),
];

async fn open_form(
    State(data): State<Arc<Browser>>,
    headers: HeaderMap,
    uri: Uri,
    Form(fields): Form<Vec<(String, String)>>,
) -> axum::response::Response {
    let html = headers
        .get("accept")
        .and_then(|value| value.to_str().ok())
        .and_then(|value| value.split(',').next())
        .is_some_and(|first| first.trim().eq_ignore_ascii_case("text/html"));
    match submit(&data, &headers, uri.path(), fields).await {
        Ok(response) => response,
        Err((status @ StatusCode::UNPROCESSABLE_ENTITY, message)) if html => {
            let heading = if uri.path() == "/inspect" {
                "Inspection unavailable"
            } else {
                "Form unavailable"
            };
            // The prior review is spent. A GET issues new reviews without
            // repeating the import or displaying submitted values.
            let body = format!(
                r#"<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>{heading}</title><style>{STYLE}</style><main><h1>{heading}</h1><p>{message}</p><p>The import may have run. Review the selection again before retrying.</p><a href="/">Return to the library</a></main></html>"#
            );
            (status, REVIEW_HEADERS, Html(body)).into_response()
        }
        Err(problem) => problem.into_response(),
    }
}

async fn submit(
    data: &Browser,
    headers: &HeaderMap,
    path: &str,
    fields: Vec<(String, String)>,
) -> Result<axum::response::Response, (StatusCode, &'static str)> {
    let denied = (
        StatusCode::FORBIDDEN,
        "Review this function again in the library.",
    );
    let stale = (
        StatusCode::CONFLICT,
        "The library changed. Restart the browser and review the new source.",
    );
    let invalid = (StatusCode::BAD_REQUEST, "Choose one scalar type per input.");
    if !trusted(headers, &data.host, true) {
        return Err(denied);
    }
    let mut token = None;
    let mut types = BTreeMap::new();
    let mut insert = |key: &str, ty: &str| {
        if key.is_empty()
            || !matches!(ty, "int" | "float" | "str" | "bool")
            || types.insert(key.to_owned(), ty.to_owned()).is_some()
        {
            return Err(invalid);
        }
        Ok(())
    };
    for (name, value) in fields {
        if name == "review" && token.is_none() {
            token = Some(value);
        } else if let Some(key) = name.strip_prefix("type.") {
            if !value.is_empty() {
                insert(key, &value)?;
            }
        } else if name == "types" {
            for pair in value.split_whitespace() {
                let (k, t) = pair.split_once('=').ok_or(invalid)?;
                insert(k, t)?;
            }
        } else {
            return Err(denied);
        }
    }
    let review = {
        let mut list = data.reviews.lock().map_err(|_| denied)?;
        let id = token.ok_or(denied)?;
        let index = list.iter().position(|(key, _)| key == &id).ok_or(denied)?;
        list.remove(index).ok_or(denied)?.1
    };
    let mut slot = data
        .running
        .try_lock()
        .map_err(|_| (StatusCode::CONFLICT, "Another form is starting."))?;
    let chosen =
        crate::library::locate(data.selected.root.clone(), &review.target).map_err(|_| stale)?;
    if serde_json::to_string(&chosen.catalog.revisions).map_err(|_| stale)? != *review.revision
        || !chosen
            .catalog
            .callables
            .iter()
            .any(|c| Some(&c.name) == chosen.function.as_ref() && c.origin == review.origin)
    {
        return Err(stale);
    }
    match (&review.step, path) {
        (Step::Inspect, "/inspect") if types.is_empty() => {
            let failed = (StatusCode::UNPROCESSABLE_ENTITY, "Cannot inspect the signature. Check the selected environment or provide a typed Python function.");
            let fields = crate::library::inspect::signature(
                &chosen.root.path,
                &chosen.target,
                &chosen.target,
                chosen.kind(),
            )
            .await
            .map_err(|_| failed)?
            .fields;
            let mut html = format!(
                r#"<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>Inspected signature</title><style>{STYLE}</style><main><h1>Inspected {}</h1><p>The library was imported. Nothing has been submitted.</p><form method="post" action="/open" target="_blank" rel="noopener">"#,
                escape(&review.target)
            );
            let mut names = Vec::new();
            for field in fields {
                let key = escape(&field.name);
                let binding = field.binding.replace('_', " ");
                let presence = if field.required {
                    "required"
                } else {
                    "optional"
                };
                write!(html, "<p>{key} · {binding} · {presence}</p>").unwrap();
                if let Some(ty) = field.annotation.as_str() {
                    write!(html, "<p>Declared type · {ty}</p>").unwrap();
                } else {
                    if names.is_empty() {
                        html.push_str(SCALAR_HELP);
                    }
                    write!(html, r#"<label>Type for {key}<select name="type.{key}" required><option value="">Choose a type</option><option>int</option><option>float</option><option>str</option><option>bool</option></select></label>"#).unwrap();
                    names.push(field.name);
                }
            }
            let token = data
                .issue(Review {
                    step: Step::Inspected(names),
                    ..review
                })
                .map_err(|_| failed)?;
            write!(html,r#"<input type="hidden" name="review" value="{token}"><p>Opening the form imports the library again and replaces any previous form from this browser.</p><button>Trust and open form in a new tab</button></form></main></html>"#).unwrap();
            return Ok((REVIEW_HEADERS, Html(html)).into_response());
        }
        (Step::Inspected(names), "/open") => {
            if names.len() != types.len() || !names.iter().all(|name| types.contains_key(name)) {
                return Err(invalid);
            }
        }
        (Step::Open, "/open") => {}
        _ => return Err(denied),
    }
    let command = crate::library::worker(&chosen, false, true, true, &types).map_err(|_| denied)?;
    let failed=(StatusCode::UNPROCESSABLE_ENTITY,"Could not open a form. Review the live signature and scalar types, then reload the library.");
    let session = process::start(command).await.map_err(|_| failed)?;
    let url = format!("http://127.0.0.1:{}/", session.port);
    *slot = Some(session);
    Ok((REVIEW_HEADERS,
    Html(format!(r#"<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>Form ready</title><style>{STYLE}</style><main><h1>Form ready</h1><p>Imported {}. Nothing has been submitted.</p><a href="{url}">Open the form</a></main></html>"#,escape(&chosen.target)))).into_response())
}

pub fn show(selected: Selection, open: bool) -> Result<u8, String> {
    preview::serve(open, |host| {
        Router::new()
            .route("/open", post(open_form))
            .route("/inspect", post(open_form))
            .layer(DefaultBodyLimit::max(8192))
            .fallback(get(page))
            .with_state(Arc::new(Browser {
                host,
                selected,
                reviews: Mutex::default(),
                running: Default::default(),
            }))
    })?;
    Ok(0)
}
const STYLE: &str = r#"
*{box-sizing:border-box}body{margin:0;background:#f3f7fc;color:#182f46;font:1rem/1.5 system-ui}
main{max-width:60rem;margin:auto;padding:2rem 1rem}h1{margin:0 0 1rem;overflow-wrap:anywhere}
a{color:#225e98} summary{cursor:pointer}a:focus-visible,summary:focus-visible,input:focus-visible{outline:3px solid #146fc2;outline-offset:3px}
button{background:#225e98;color:white;cursor:pointer}select,button{font:inherit;padding:.55rem;border:1px solid #506780;border-radius:.5rem;margin:.5rem}button:focus-visible,select:focus-visible{outline:3px solid #146fc2;outline-offset:3px}label{display:block}input{display:block;width:100%;font:inherit;border:1px solid #506780;border-radius:.5rem;padding:.65rem;margin:.3rem 0 1rem}
article{padding:1rem 1.2rem;margin:.7rem 0;border-radius:.7rem;border:1px solid #cfdfee;background:white;overflow-wrap:anywhere}
p{margin:.4rem 0}code{font-size:1rem}small{color:#506780}pre{white-space:pre-wrap;background:#e9f3fd;padding:1rem}
"#;
async fn page(
    State(data): State<Arc<Browser>>,
    headers: HeaderMap,
    uri: Uri,
) -> Result<impl axum::response::IntoResponse, StatusCode> {
    let selected = &data.selected;
    if !trusted(&headers, &data.host, false) {
        return Err(StatusCode::FORBIDDEN);
    }
    let mut current = &selected.catalog;
    let child;
    if uri.path() != "/" {
        let module = uri
            .path()
            .strip_prefix("/module/")
            .ok_or(StatusCode::NOT_FOUND)?;
        if !module.starts_with(&format!("{}.", current.module)) {
            return Err(StatusCode::NOT_FOUND);
        }
        child = library::browse(&selected.root.path, module).map_err(|_| StatusCode::NOT_FOUND)?;
        current = &child;
    }
    let query = uri.query().and_then(|q| q.strip_prefix("q=")).unwrap_or("");
    let q = percent_encoding::percent_decode_str(&query.replace('+', " "))
        .decode_utf8_lossy()
        .to_lowercase();
    let name = escape(&current.module);
    let mut html = format!(
        r#"<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>{name} · Library</title><style>{STYLE}</style><main><small>Python library · {}</small><h1>{name}</h1>"#,
        selected.kind()
    );
    if current.module != selected.catalog.module {
        html.push_str(r#"<a href="/">Back to the first module</a>"#);
    }
    write!(html,r#"<form method="get"><label>Filter this module<input type="search" name="q" maxlength="100" value="{}"></label><button>Search</button></form>"#,escape(&q)).unwrap();
    write!(
        html,
        "<small>Search root · {}</small>",
        escape(&selected.root.path.display().to_string())
    )
    .unwrap();
    let revision = Arc::new(
        serde_json::to_string(&current.revisions).map_err(|_| StatusCode::INTERNAL_SERVER_ERROR)?,
    );
    let mut count = 0;
    for module in &current.modules {
        if module.name.to_lowercase().contains(&q) {
            let label = escape(&module.name);
            write!(
                html,
                r#"<article><a href="/module/{label}">{label}</a> · {}</article>"#,
                module.kind
            )
            .unwrap();
            count += 1;
        }
    }
    let mut shown = 0;
    for call in &current.callables {
        if !(call.name.to_lowercase().contains(&q) || call.doc.to_lowercase().contains(&q)) {
            continue;
        }
        count += 1;
        if shown >= 100 && selected.function.as_ref() != Some(&call.name) {
            if shown == 100 {
                html.push_str("<p>Showing the first 100 functions. Search this module to narrow the list.</p>");
            }
            shown += 1;
            continue;
        }
        shown += 1;
        let open = if selected.function.as_ref() == Some(&call.name)
            && current.module == selected.catalog.module
        {
            " open"
        } else {
            ""
        };
        write!(html,r#"<article><details{open}><summary><code>{}{}</code></summary><p>{}</p><small>Origin · {} · {}</small>"#,escape(&call.name),escape(call.signature.as_deref().unwrap_or("(unknown)")),escape(&call.doc),escape(&call.origin),call.evidence).unwrap();
        if call.symbol.as_ref().is_some_and(|s| {
            s.requires_private_input
                || !s.authored_surfaces.is_empty()
                || s.fields.iter().any(|f| hug_source::hide_default(&f.name))
        }) {
            html.push_str("<p>Use the application's own interface for protected or sensitive inputs.</p></details></article>");
            continue;
        }
        let target = format!("{}.{}", current.module, call.name);
        let unverified = call.evidence == "unverified";
        let token = data.issue(Review {
            step: if unverified {
                Step::Inspect
            } else {
                Step::Open
            },
            target: target.clone(),
            origin: call.origin.clone(),
            revision: revision.clone(),
        })?;
        if unverified {
            write!(html, r#"<form method="post" action="/inspect" target="_blank" rel="noopener"><input type="hidden" name="review" value="{token}"><p>Inspecting {} imports this library and can run code on this computer. It reads the signature without calling the function.</p><button>Trust and inspect signature</button></form></details></article>"#,escape(&target)).unwrap();
            continue;
        }
        write!(html,r#"<form method="post" action="/open" target="_blank" rel="noopener"><input type="hidden" name="review" value="{token}"><h2>{}</h2>"#,escape(&target)).unwrap();
        if let Some(symbol) = call.symbol.as_deref() {
            if symbol.fields.iter().any(|field| field.annotation.is_none()) {
                html.push_str(SCALAR_HELP);
            }
            for field in &symbol.fields {
                let key = escape(&field.name);
                if let Some(ty) = field.annotation.as_deref() {
                    write!(html, "<p>{key} · {}</p>", escape(ty)).unwrap();
                    continue;
                }
                for hint in call.suggestions.iter().filter(|s| s.name == field.name) {
                    write!(
                        html,
                        "<p>Suggestion for {key} · {} · {}{}</p>",
                        escape(hint.annotation),
                        escape(hint.reason),
                        if hint.conflict {
                            " (conflicting evidence)"
                        } else {
                            ""
                        }
                    )
                    .unwrap();
                }
                let required = if field.required { " required" } else { "" };
                write!(html,r#"<label>Type for {key}<select name="type.{key}"{required}><option value="">Choose or use default</option><option>int</option><option>float</option><option>str</option><option>bool</option></select></label>"#).unwrap();
            }
        } else {
            html.push_str(SCALAR_HELP);
            html.push_str(r#"<label>Unverified inputs · enter types separated by spaces<input name="types" placeholder="x=float"></label>"#);
        }
        html.push_str(r#"<p>Importing runs library code on this computer. A new form replaces any form opened from this browser. Finish any work there first.</p><button>Trust and open form in a new tab</button></form></details></article>"#);
    }
    if count == 0 {
        html.push_str(
            "<p>No matching public declarations. Compiled modules may need a matching stub.</p>",
        );
    }
    for warning in &current.warnings {
        write!(html, "<p>{}</p>", escape(warning)).unwrap();
    }
    html.push_str("</main></html>");
    Ok(([("cache-control","no-store"),("content-security-policy","default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'")],Html(html)))
}
