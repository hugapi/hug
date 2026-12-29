//! Immutable application documentation. No handler, provider or session access.
use super::{header, nonce, Html, IntoResponse, Response, Shared, State, StatusCode};

pub(super) async fn schema(State(site): State<Shared>) -> Response {
    (
        [(header::CONTENT_TYPE, "application/json")],
        site.app.plan.doc.clone(),
    )
        .into_response()
}

pub(super) async fn page(State(site): State<Shared>) -> Result<Response, StatusCode> {
    let token = nonce().map_err(|_| StatusCode::INTERNAL_SERVER_ERROR)?;
    let policy = format!(
        "default-src 'none'; script-src 'nonce-{token}'; style-src 'unsafe-inline'; connect-src 'self'; base-uri 'none'; frame-ancestors 'none'; form-action 'none'"
    );
    let page = site.app.plan.doc.replacen("HUG_SCRIPT_NONCE", &token, 1);
    Ok((
        [
            (header::CONTENT_SECURITY_POLICY, policy),
            (header::REFERRER_POLICY, "no-referrer".to_owned()),
        ],
        Html(page),
    )
        .into_response())
}
