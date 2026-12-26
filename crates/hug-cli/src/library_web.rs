//! Read-only module browser. Resolve child names only from the selected package.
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

pub fn show(selected: Selection, open: bool) -> Result<u8, String> {
    preview::serve(open, |host| {
        Router::new()
            .fallback(get(page))
            .with_state(Arc::new((host, selected)))
    })?;
    Ok(0)
}
const STYLE: &str = r#"
*{box-sizing:border-box}body{margin:0;background:#f3f7fc;color:#182f46;font:1rem/1.5 system-ui}
main{max-width:60rem;margin:auto;padding:2rem 1rem}h1{margin:0 0 1rem;overflow-wrap:anywhere}
a{color:#225e98} summary{cursor:pointer}a:focus-visible,summary:focus-visible,input:focus-visible{outline:3px solid #146fc2;outline-offset:3px}
input{display:block;width:100%;font:inherit;border:1px solid #506780;border-radius:.5rem;padding:.65rem;margin:.3rem 0 1rem}
article{padding:1rem 1.2rem;margin:.7rem 0;border-radius:.7rem;border:1px solid #cfdfee;background:white;overflow-wrap:anywhere}
p{margin:.4rem 0}code{font-size:1rem}small{color:#506780}pre{white-space:pre-wrap;background:#e9f3fd;padding:1rem}
"#;
async fn page(
    State(data): State<Arc<(String, Selection)>>,
    headers: HeaderMap,
    uri: Uri,
) -> Result<impl axum::response::IntoResponse, StatusCode> {
    let (host, selected) = &*data;
    if headers.get("host").and_then(|v| v.to_str().ok()) != Some(host.as_str())
        || headers
            .get("origin")
            .is_some_and(|v| v != format!("http://{host}").as_str())
    {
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
    for call in &current.callables {
        if !(call.name.to_lowercase().contains(&q) || call.doc.to_lowercase().contains(&q)) {
            continue;
        }
        count += 1;
        let open = if selected.function.as_ref() == Some(&call.name)
            && current.module == selected.catalog.module
        {
            " open"
        } else {
            ""
        };
        write!(html,r#"<article><details{open}><summary><code>{}{}</code></summary><p>{}</p><small>Origin · {} · {}</small>"#,escape(&call.name),escape(call.signature.as_deref().unwrap_or("(unknown)")),escape(&call.doc),escape(&call.origin),call.evidence).unwrap();
        if let Some(symbol) = call.symbol.as_deref() {
            for field in &symbol.fields {
                write!(
                    html,
                    "<p>{} · {}</p>",
                    escape(&field.name),
                    escape(
                        field
                            .annotation
                            .as_deref()
                            .unwrap_or("Choose an input type")
                    )
                )
                .unwrap();
            }
        }
        write!(html,"<p>Review the library before importing it. For each untyped input add a type such as <code>--type year=int</code>.</p><pre>hug web {}.{} --trust-library</pre></details></article>",name,escape(&call.name)).unwrap();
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
