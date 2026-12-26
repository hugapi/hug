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
mod search;
use axum::{extract::DefaultBodyLimit, response::IntoResponse, routing::post, Form};
use std::collections::{BTreeMap, BTreeSet, VecDeque};
use std::sync::Mutex;

const SCALAR_HELP: &str = "<p>str passes one text value, even with commas. For a list of numbers, use a typed Python wrapper.</p>";

struct Browser {
    host: String,
    selected: Selection,
    reviews: Mutex<VecDeque<(String, Review)>>,
    searches: Arc<tokio::sync::Semaphore>,
    modules: tokio::sync::Mutex<BTreeMap<String, (String, process::Running)>>,
    running: tokio::sync::Mutex<Option<process::Running>>,
}
enum Step {
    Module { catalog: Arc<String> },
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
    fn project(&self) -> bool {
        self.selected.kind() == "project" && self.selected.catalog.module.is_empty()
    }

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
    // Never turn an origin or host refusal into an interactive page.
    if !trusted(&headers, &data.host, true) {
        return DENIED.into_response();
    }
    let mut module = None;
    let (status, message) = match take_review(&data, fields) {
        Err(problem) => problem,
        Ok((review, types)) => {
            if matches!(review.step, Step::Module { .. }) {
                module = Some(review.target.clone());
            }
            match submit(&data, uri.path(), review, types).await {
                Ok(response) => return response,
                Err(problem) => problem,
            }
        }
    };
    if !html {
        return (status, message).into_response();
    }
    let project = data.project();
    let (heading, explanation) = match status {
        StatusCode::FORBIDDEN if project => (
            "Review unavailable",
            "Return to the project to review the selection again.",
        ),
        StatusCode::CONFLICT if project => ("Review required", message),
        StatusCode::UNPROCESSABLE_ENTITY if module.is_some() => {
            ("Application unavailable", message)
        }
        StatusCode::UNPROCESSABLE_ENTITY if uri.path() == "/inspect" => {
            ("Inspection unavailable", message)
        }
        StatusCode::UNPROCESSABLE_ENTITY => ("Form unavailable", message),
        _ => return (status, message).into_response(),
    };
    // Only offer GETs. Never replay a trust action or echo submitted fields.
    let mut body = format!(
        r#"<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>{heading}</title><style>{STYLE}</style><main><h1>{heading}</h1><p>{explanation}</p>"#
    );
    if status == StatusCode::UNPROCESSABLE_ENTITY {
        body.push_str(
            "<p>The import may have run. Review the selection again before retrying.</p>",
        );
    }
    if let Some(name) = module.filter(|_| status != StatusCode::FORBIDDEN) {
        write!(
            body,
            r#"<p><a href="/module/{}">Review the module</a></p>"#,
            escape(&name)
        )
        .unwrap();
    }
    let root = if project { "project" } else { "library" };
    write!(
        body,
        r#"<p><a href="/">Return to the {root}</a></p></main></html>"#
    )
    .unwrap();
    (status, REVIEW_HEADERS, Html(body)).into_response()
}

type Problem = (StatusCode, &'static str);
const INVALID: Problem = (StatusCode::BAD_REQUEST, "Choose one scalar type per input.");
const DENIED: Problem = (
    StatusCode::FORBIDDEN,
    "Review this function again in the library.",
);

fn take_review(
    data: &Browser,
    fields: Vec<(String, String)>,
) -> Result<(Review, BTreeMap<String, String>), Problem> {
    let mut token = None;
    let mut types = BTreeMap::new();
    let mut insert = |key: &str, ty: &str| {
        if key.is_empty()
            || !matches!(ty, "int" | "float" | "str" | "bool")
            || types.insert(key.to_owned(), ty.to_owned()).is_some()
        {
            return Err(INVALID);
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
                let (k, t) = pair.split_once('=').ok_or(INVALID)?;
                insert(k, t)?;
            }
        } else {
            return Err(DENIED);
        }
    }
    let review = {
        let mut list = data.reviews.lock().map_err(|_| DENIED)?;
        let id = token.ok_or(DENIED)?;
        let index = list.iter().position(|(key, _)| key == &id).ok_or(DENIED)?;
        list.remove(index).ok_or(DENIED)?.1
    };
    Ok((review, types))
}

async fn submit(
    data: &Browser,
    path: &str,
    review: Review,
    types: BTreeMap<String, String>,
) -> Result<axum::response::Response, Problem> {
    let stale = (
        StatusCode::CONFLICT,
        if data.project() {
            "The source changed. Review the selection again in the project."
        } else {
            "The library changed. Restart the browser and review the new source."
        },
    );

    if let Step::Module { catalog } = &review.step {
        if path != "/open" || !types.is_empty() {
            return Err(DENIED);
        }
        // The displayed exports can include siblings outside the module
        // launch receipt. Also check the catalog the user actually saw.
        let current = hug_source::adaptive::browse(&data.selected.root.path, &review.target)
            .map_err(|_| stale)?;
        if serde_json::to_string(&current.revisions).map_err(|_| stale)? != **catalog {
            return Err(stale);
        }
        return open_module(data, review).await;
    }
    let mut slot = data
        .running
        .try_lock()
        .map_err(|_| (StatusCode::CONFLICT, "Another form is starting."))?;
    let chosen = if data.project() {
        let (module, function) = review.target.rsplit_once('.').ok_or(stale)?;
        let mut selected = crate::library::project_module(data.selected.root.clone(), module)
            .map_err(|_| stale)?;
        selected.function = Some(function.to_owned());
        selected.target.clone_from(&review.target);
        selected
    } else {
        crate::library::locate(data.selected.root.clone(), &review.target).map_err(|_| stale)?
    };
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
                return Err(INVALID);
            }
        }
        (Step::Open, "/open") => {}
        _ => return Err(DENIED),
    }
    let command = crate::library::worker(&chosen, false, true, true, &types).map_err(|_| DENIED)?;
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
            .route("/search", get(search::page))
            .layer(DefaultBodyLimit::max(8192))
            .fallback(get(page))
            .with_state(Arc::new(Browser {
                host,
                selected,
                reviews: Mutex::default(),
                searches: Arc::new(tokio::sync::Semaphore::new(1)),
                modules: Default::default(),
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
main{overflow-wrap:anywhere}nav a{display:inline-block;padding:.5rem 0}p{margin:.4rem 0}code{font-size:1rem}small{color:#506780}pre{white-space:pre-wrap;background:#e9f3fd;padding:1rem}
#module-tools h2{font-size:1.2rem;margin:1rem 0 .4rem}#module-tools h3{font-size:1rem;margin:.5rem 0 0}#module-tools ol{margin:.2rem 0 .5rem;padding-left:1.8rem}
"#;
/// Files are selected by catalog identity, never by joining an arbitrary URL.
fn project_module(
    data: &Browser,
    html: &mut String,
    current: &library::Catalog,
    catalog: Arc<String>,
    pages: &mut BTreeMap<std::path::PathBuf, bool>,
) -> Result<(), StatusCode> {
    if !current
        .selected
        .as_ref()
        .is_some_and(|m| m.kind == "source")
    {
        html.push_str(
            "<p>Browsing reads source only. Opening a tool runs Python code on this computer.</p>",
        );
        return Ok(());
    }
    let options = crate::library::module_options(&data.selected.root.path, &current.module);
    let Some((kind, module)) = options.launch else {
        html.push_str("<p>No application to open here. Choose a module with supported public functions or an authored page.</p>");
        return Ok(());
    };
    pages.insert(module.path, kind == "page");
    if kind == "page" {
        html.push_str("<p>This module opens its authored page.</p>");
    } else {
        html.push_str(r#"<section id="module-tools" aria-labelledby="tools-title"><h2 id="tools-title">Tools that will open</h2>"#);
        if let Some(reason) = options.layout_reason.as_deref() {
            write!(html, "<p>{}</p>", escape(reason)).unwrap();
        }
        let mut count = 0;
        for section in options.sections {
            if let Some(label) = section.label {
                write!(html, "<h3>{}</h3>", escape(&label)).unwrap();
            }
            html.push_str("<ol>");
            for name in section.names {
                write!(html, "<li><code>{}</code></li>", escape(&name)).unwrap();
                count += 1;
            }
            html.push_str("</ol>");
        }
        if count < current.callables.len() {
            html.push_str("<p>This layout omits hidden tools, aliases, re-exports and unsupported functions.</p>");
        }
        html.push_str("</section>");
    }
    let file = current.module.replace('.', "/");
    let token = data.issue(Review {
        step: Step::Module { catalog },
        target: module.module,
        origin: String::new(),
        revision: Arc::new(module.revision),
    })?;
    write!(html,r#"<form method="post" action="/open" target="_blank" rel="noopener"><input type="hidden" name="review" value="{token}"><p>Opening runs this module and its imports, including package initializers.</p><button>Trust and open module</button></form><details><summary>Open from a terminal</summary><p>From the project root, run <code>hug web {file}.py</code>.</p></details>"#).unwrap();
    Ok(())
}

fn breadcrumbs(html: &mut String, module: &str) {
    if module.is_empty() {
        return;
    }
    html.push_str(r#"<nav aria-label="Breadcrumb"><a href="/">Project</a>"#);
    let mut path = String::new();
    for part in module.split('.') {
        if !path.is_empty() {
            path.push('.');
        }
        path.push_str(part);
        if path == module {
            write!(html, r#" / <span aria-current="page">{part}</span>"#).unwrap();
        } else {
            write!(html, r#" / <a href="/module/{path}">{part}</a>"#).unwrap();
        }
    }
    html.push_str("</nav>");
}

const INTERFACES: [(&str, &str); 6] = [
    ("get", "GET"),
    ("post", "POST"),
    ("stream", "Stream"),
    ("page", "Page"),
    ("ui", "UI"),
    ("cli", "CLI"),
];

#[derive(Default, serde::Deserialize)]
#[serde(default)]
struct Filter {
    q: String,
    surface: String,
}

fn local_filter(html: &mut String, available: &BTreeSet<&str>, selected: &str) {
    html.push_str(r#"<label>Local interface<select name="surface" aria-describedby="local-only"><option value="">All</option>"#);
    for (key, label) in INTERFACES {
        if !available.contains(key) {
            continue;
        }
        let active = if selected == key { " selected" } else { "" };
        write!(html, r#"<option value="{key}"{active}>{label}</option>"#).unwrap();
    }
    html.push_str(r#"</select></label><small id="local-only">Filters this level only. Search project checks all interfaces.</small>"#);
}

async fn page(
    State(data): State<Arc<Browser>>,
    headers: HeaderMap,
    uri: Uri,
) -> Result<impl axum::response::IntoResponse, StatusCode> {
    let selected = &data.selected;
    if !trusted(&headers, &data.host, false) {
        return Err(StatusCode::FORBIDDEN);
    }
    let project = data.project();
    let mut current = &selected.catalog;
    let child;
    if uri.path() != "/" {
        let module = uri
            .path()
            .strip_prefix("/module/")
            .ok_or(StatusCode::NOT_FOUND)?;
        if module.is_empty() || (!project && !module.starts_with(&format!("{}.", current.module))) {
            return Err(StatusCode::NOT_FOUND);
        }
        child = if project {
            hug_source::adaptive::browse(&selected.root.path, module)
        } else {
            library::browse(&selected.root.path, module)
        }
        .map_err(|_| StatusCode::NOT_FOUND)?;
        if project
            && !child
                .selected
                .as_ref()
                .is_some_and(|m| matches!(m.kind, "source" | "namespace" | "package"))
        {
            return Err(StatusCode::NOT_FOUND);
        }
        current = &child;
    } else if project {
        child = hug_source::adaptive::browse(&selected.root.path, "")
            .map_err(|_| StatusCode::NOT_FOUND)?;
        current = &child;
    }
    let axum::extract::Query(filter) =
        axum::extract::Query::<Filter>::try_from_uri(&uri).map_err(|_| StatusCode::BAD_REQUEST)?;
    let q = filter.q.to_lowercase();
    let name = if project && current.module.is_empty() {
        "Project".to_owned()
    } else {
        escape(&current.module)
    };
    let kind = if project {
        "Python project".to_owned()
    } else {
        format!("Python library · {}", selected.kind())
    };
    let mut html = format!(
        r#"<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>{name} · {kind}</title><style>{STYLE}</style><main><small>{kind}</small><h1>{name}</h1>"#,
    );
    // A private page or one omitted from __all__ still owns its actions.
    // Inspect each source once, including a re-export's defining module.
    let revision = Arc::new(
        serde_json::to_string(&current.revisions).map_err(|_| StatusCode::INTERNAL_SERVER_ERROR)?,
    );
    let mut pages = BTreeMap::new();
    let mut focused = None;
    let mut available = BTreeSet::new();
    let surface = (project && !filter.surface.is_empty()).then_some(filter.surface.as_str());
    if project {
        breadcrumbs(&mut html, &current.module);
        available.extend(
            current
                .callables
                .iter()
                .flat_map(hug_source::adaptive::surfaces)
                .copied(),
        );
        // A bookmarked filter can outlive a registration. Do not silently
        // widen the selection or issue trust controls for a different app.
        if surface.is_some_and(|key| !available.contains(key)) {
            write!(html, r#"<p>This interface is no longer available. <a href="{}">Review the module again</a>.</p></main></html>"#, escape(uri.path())).unwrap();
            return Ok((REVIEW_HEADERS, Html(html)));
        }
        if let Some(name) = uri.query().and_then(|q| q.strip_prefix("function=")) {
            focused = current
                .callables
                .iter()
                .find(|c| c.name == name && matches!(c.evidence, "source" | "alias"));
            if focused.is_none() {
                write!(html, r#"<p>This search result changed. <a href="/module/{}">Review the module again</a>.</p></main></html>"#, escape(&current.module)).unwrap();
                return Ok((REVIEW_HEADERS, Html(html)));
            }
        }
        project_module(&data, &mut html, current, revision.clone(), &mut pages)?;
    } else if current.module != selected.catalog.module {
        html.push_str(r#"<a href="/">Back to the first module</a>"#);
    }
    let mut owns_interface = |path: &std::path::Path| {
        *pages
            .entry(path.to_owned())
            .or_insert_with(|| hug_source::adaptive::has_registration(path).unwrap_or(true))
    };
    let authored = project
        && current
            .revisions
            .iter()
            .any(|r| r.module == current.module && r.kind == "source" && r.fingerprint.is_some())
        && current.selected.as_ref().is_some_and(|module| {
            let path = selected.root.path.join(current.module.replace('.', "/"));
            match module.kind {
                "source" => owns_interface(&path.with_extension("py")),
                "package" => owns_interface(&path.join("__init__.py")),
                _ => false,
            }
        });
    let search = if project {
        "Search this level"
    } else {
        "Filter this module"
    };
    write!(html,r#"<form method="get"><label>{search}<input type="search" name="q" maxlength="128" value="{}"></label>"#,escape(&q)).unwrap();
    if !available.is_empty() {
        local_filter(&mut html, &available, &filter.surface);
    }
    html.push_str("<button>Search</button>");
    if project {
        html.push_str(r#"<button formaction="/search">Search project</button>"#);
    }
    html.push_str("</form>");
    write!(
        html,
        "<small>Search root · {}</small>",
        escape(&selected.root.path.display().to_string())
    )
    .unwrap();
    let mut count = 0;
    for module in &current.modules {
        if surface.is_none() && module.name.to_lowercase().contains(&q) {
            let label = escape(&module.name);
            if project && !matches!(module.kind, "namespace" | "package" | "source") {
                write!(
                    html,
                    "<article>{label} · {} · No unambiguous Python source file.</article>",
                    module.kind
                )
                .unwrap();
                count += 1;
                continue;
            }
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
    // Show the exact search hit before the display limit. A substring
    // filter can still hide it behind a hundred similarly named functions.
    let others = current
        .callables
        .iter()
        .filter(|call| focused.is_none_or(|hit| hit.name != call.name));
    for call in focused.into_iter().chain(others) {
        let declared = if project {
            hug_source::adaptive::surfaces(call)
        } else {
            &[]
        };
        if surface.is_some_and(|key| !declared.contains(&key)) {
            continue;
        }
        let target = format!("{}.{}", current.module, call.name);
        if ![&target, &call.origin, &call.doc]
            .iter()
            .any(|s| s.to_lowercase().contains(&q))
            && !call
                .signature
                .as_ref()
                .is_some_and(|s| s.to_lowercase().contains(&q))
        {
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
        let open = if focused.is_some_and(|hit| hit.name == call.name)
            || (selected.function.as_ref() == Some(&call.name)
                && current.module == selected.catalog.module)
        {
            " open"
        } else {
            ""
        };
        write!(
            html,
            r#"<article><details{open}><summary><code>{}{}</code>"#,
            escape(&call.name),
            escape(call.signature.as_deref().unwrap_or("(unknown)"))
        )
        .unwrap();
        for (key, label) in INTERFACES {
            if declared.contains(&key) {
                write!(html, "<small> · {label}</small>").unwrap();
            }
        }
        write!(
            html,
            r#"</summary><p>{}</p><small>Origin · {} · {}</small>"#,
            escape(&call.doc),
            escape(&call.origin),
            call.evidence
        )
        .unwrap();
        if authored
            || (project
                && call
                    .symbol
                    .as_ref()
                    .is_some_and(|s| owns_interface(&s.path)))
        {
            html.push_str("<p>Use the authored page or registered interface to keep its access checks and behavior.</p></details></article>");
            continue;
        }
        if call.symbol.as_ref().is_some_and(|s| {
            s.requires_private_input
                || !s.authored_surfaces.is_empty()
                || s.fields.iter().any(|f| hug_source::hide_default(&f.name))
        }) {
            html.push_str("<p>Use the application's own interface for protected or sensitive inputs.</p></details></article>");
            continue;
        }
        if project && current.modules.iter().any(|child| child.name == target) {
            html.push_str("<p>A module has the same name. Give this function a distinct public alias to open it separately.</p></details></article>");
            continue;
        }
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
    if count == 0 && surface.is_some() {
        html.push_str("<p>No matching functions. Try another term or select All interfaces.</p>");
    } else if count == 0 && (!authored || !q.is_empty()) {
        html.push_str(
            "<p>No matching public declarations. Compiled modules may need a matching stub.</p>",
        );
    }
    for warning in &current.warnings {
        write!(html, "<p>{}</p>", escape(warning)).unwrap();
    }
    html.push_str("</main></html>");
    Ok((REVIEW_HEADERS, Html(html)))
}

async fn open_module(
    data: &Browser,
    review: Review,
) -> Result<axum::response::Response, (StatusCode, &'static str)> {
    let stale = (
        StatusCode::CONFLICT,
        "Refresh the project and review the selected module again.",
    );
    let mut apps = data
        .modules
        .try_lock()
        .map_err(|_| (StatusCode::CONFLICT, "Another module is opening."))?;
    let mut command = crate::adaptive::reviewed(
        &data.selected.root.path,
        &review.target,
        &review.revision,
        false,
    )
    .map_err(|_| stale)?;
    apps.retain(|_, (_, app)| app.is_running());
    let port = if let Some((prior, app)) = apps.get(&review.target) {
        if prior != review.revision.as_str() {
            return Err((
                StatusCode::CONFLICT,
                "The open module changed. Save your work and restart the project browser.",
            ));
        }
        app.port
    } else {
        if apps.len() >= 8 {
            return Err((
                StatusCode::CONFLICT,
                "Eight modules are open. Save your work and restart the project browser.",
            ));
        }
        command.arg("--no-open");
        let session = process::start(command).await.map_err(|_| {
            (
                StatusCode::UNPROCESSABLE_ENTITY,
                "Cannot open this module. Check the app bindings and imports.",
            )
        })?;
        let port = session.port;
        apps.insert(
            review.target.clone(),
            (review.revision.to_string(), session),
        );
        port
    };
    Ok((REVIEW_HEADERS,Html(format!(r#"<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>Application ready</title><style>{STYLE}</style><main><h1>Application ready</h1><p>{}</p><a href="http://127.0.0.1:{port}/">Open the application</a></main></html>"#,escape(&review.target)))).into_response())
}
