//! Project-wide search is an explicit, read-only step. Results link to fresh reviews.
use super::{trusted, Browser, REVIEW_HEADERS, STYLE};
use crate::docs::escape;
use axum::{
    extract::{Query, State},
    http::{HeaderMap, StatusCode},
    response::{Html, IntoResponse, Response},
};
use serde::Deserialize;
use std::{fmt::Write, sync::Arc};

#[derive(Deserialize)]
pub(super) struct Search {
    #[serde(default)]
    q: String,
}

pub(super) async fn page(
    State(data): State<Arc<Browser>>,
    headers: HeaderMap,
    Query(search): Query<Search>,
) -> Response {
    if !trusted(&headers, &data.host, false) {
        return StatusCode::FORBIDDEN.into_response();
    }
    if !data.project() {
        return StatusCode::NOT_FOUND.into_response();
    }
    if search.q.chars().take(129).count() > 128 || search.q.chars().any(char::is_control) {
        return (
            StatusCode::BAD_REQUEST,
            "Use up to 128 printable characters.",
        )
            .into_response();
    }
    let query = search.q.trim();
    let mut html = format!(
        r#"<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>Project search</title><style>{STYLE}</style><main><a href="/">Return to the project</a><h1>Project search</h1><form method="get"><label>Find a function<input type="search" name="q" required maxlength="128" value="{}"></label><button>Search project</button></form>"#,
        escape(query)
    );
    let status = if query.is_empty() {
        html.push_str("<p>Enter a function name, module, parameter or description.</p>");
        StatusCode::OK
    } else if let Ok(permit) = data.searches.clone().try_acquire_owned() {
        // Keep the permit until the blocking read ends, even if the requester leaves.
        let root = data.selected.root.path.clone();
        let query = query.to_owned();
        match tokio::task::spawn_blocking(move || {
            let _permit = permit;
            hug_source::adaptive::search(&root, &query)
        })
        .await
        {
            Ok(Ok(results)) => {
                if results.matches.is_empty() {
                    html.push_str("<p>No matching public functions.</p>");
                } else {
                    html.push_str("<p>Choose a result to review its module before opening it.</p>");
                }
                for hit in results.matches {
                    let module = escape(&hit.module);
                    let name = escape(&hit.name);
                    write!(html, r#"<article><a href="/module/{module}?function={name}"><code>{module}.{name}{}</code></a><p>{}</p></article>"#,
                        escape(&hit.signature), escape(&hit.doc)).unwrap();
                }
                if results.truncated {
                    html.push_str("<p>Showing the first 100 matches. Try a narrower search or browse by module.</p>");
                }
                if results.skipped > 0 {
                    write!(html, "<p>Files skipped: {}.</p>", results.skipped).unwrap();
                }
                StatusCode::OK
            }
            _ => {
                html.push_str(
                    "<p>Search unavailable. Check the project or try a shorter query.</p>",
                );
                StatusCode::UNPROCESSABLE_ENTITY
            }
        }
    } else {
        html.push_str(
            "<p>A project search is already running. Wait a moment, then search again.</p>",
        );
        StatusCode::SERVICE_UNAVAILABLE
    };
    html.push_str("</main></html>");
    (status, REVIEW_HEADERS, Html(html)).into_response()
}
