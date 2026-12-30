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

/// Browser defaults are consulted only after the application's router misses.
pub(super) struct Navigation {
    pub root: Option<(String, String)>,
    pub missing: Option<(String, String)>,
    pub schema: String,
}

const JS: &str = "/_hug/swagger-ui/5.36.0/bundle.js";
const CSS: &str = "/_hug/swagger-ui/5.36.0/style.css";

impl Navigation {
    pub(super) fn assets(
        &self,
    ) -> impl Iterator<Item = (&'static str, &'static str, &'static str)> {
        let enabled = [&self.root, &self.missing]
            .into_iter()
            .flatten()
            .any(|(kind, _)| kind == "swagger");
        [
            (
                JS,
                "text/javascript; charset=utf-8",
                include_str!("../../swagger-ui/swagger-ui-bundle.js"),
            ),
            (
                CSS,
                "text/css; charset=utf-8",
                include_str!("../../swagger-ui/swagger-ui.css"),
            ),
        ]
        .into_iter()
        .filter(move |_| enabled)
    }

    pub(super) fn response(
        &self,
        request: &axum::extract::Request,
        origin: &super::Origin,
    ) -> Option<Response> {
        let root = request.uri().path() == "/";
        let (choice, body) = if root {
            self.root.as_ref()
        } else {
            self.missing.as_ref()
        }?;
        let choice = choice.as_str();
        if request.method() != axum::http::Method::GET
            || (matches!(choice, "swagger" | "path") && !super::wants_html(request.headers()))
        {
            return None;
        }
        if !origin.accepts(request.headers()) {
            return Some(StatusCode::FORBIDDEN.into_response());
        }
        let status = if root {
            StatusCode::OK
        } else {
            StatusCode::NOT_FOUND
        };
        let mut response = match choice {
            "html" => (status, Html(body.clone())).into_response(),
            "text" => (status, body.clone()).into_response(),
            "json" => (
                status,
                [(header::CONTENT_TYPE, "application/json")],
                body.clone(),
            )
                .into_response(),
            "openapi" => (
                status,
                [(header::CONTENT_TYPE, "application/json")],
                self.schema.clone(),
            )
                .into_response(),
            "swagger" => {
                swagger(&self.schema, status, body).unwrap_or_else(IntoResponse::into_response)
            }
            "path" if hug_core::route::parameters(body).is_ok_and(|p| p.is_empty()) => {
                let path = body;
                if root {
                    axum::response::Redirect::temporary(path).into_response()
                } else {
                    (status, Html(format!(r#"<!doctype html><html lang="en"><meta charset="utf-8"><title>Page not found</title><main><h1>Page not found</h1><a href="{path}">Continue to {path}</a></main></html>"#))).into_response()
                }
            }
            _ => return None,
        };
        let headers = response.headers_mut();
        headers.insert(
            header::CACHE_CONTROL,
            header::HeaderValue::from_static("no-store"),
        );
        headers.insert(header::VARY, header::HeaderValue::from_static("Accept"));
        headers.insert(
            header::REFERRER_POLICY,
            header::HeaderValue::from_static("no-referrer"),
        );
        headers
            .entry(header::CONTENT_SECURITY_POLICY)
            .or_insert(header::HeaderValue::from_static(super::DOCUMENT_POLICY));
        Some(response)
    }
}

fn swagger(schema: &str, status: StatusCode, prefix: &str) -> Result<Response, StatusCode> {
    let token = nonce().map_err(|_| StatusCode::INTERNAL_SERVER_ERROR)?;
    if !prefix
        .bytes()
        .all(|b| b.is_ascii_alphanumeric() || b"/_-".contains(&b))
        || prefix.starts_with("//")
    {
        return Err(StatusCode::INTERNAL_SERVER_ERROR);
    }
    let policy=format!("default-src 'none'; script-src 'nonce-{token}'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; connect-src 'self'; base-uri 'none'; frame-ancestors 'none'; form-action 'none'");
    let html = format!(
        r#"<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{title}Swagger UI</title><link rel="icon" href="data:,">
<link rel="stylesheet" href="{prefix}{CSS}"></head><body>
{banner}<main id="swagger-ui"></main><noscript>Enable JavaScript to explore this API.</noscript>
<script type="application/json" id="spec">{spec}</script>
<script nonce="{token}" src="{prefix}{JS}"></script>
<script nonce="{token}">
SwaggerUIBundle({{
    dom_id:'#swagger-ui', spec:JSON.parse(document.getElementById("spec").textContent),
    validatorUrl:null, deepLinking:true, displayRequestDuration:true,
    requestInterceptor: request => {{
        if(new URL(request.url, location.origin).origin !== location.origin) throw Error("Only this server is available.");
        request.redirect="error";
        return request;
    }}
}});
</script>
<!-- {license}
{notice}
{dependencies} -->
</body></html>"#,
        title = if status == StatusCode::NOT_FOUND {
            "Page not found · "
        } else {
            ""
        },
        banner = if status == StatusCode::NOT_FOUND {
            r#"<header style="background:#20252b;color:white;font:1rem system-ui;padding:1rem">404 · Page not found. Explore the available operations below.</header>"#
        } else {
            ""
        },
        spec = schema.replace('<', r"\u003c"),
        license = include_str!("../../swagger-ui/LICENSE"),
        notice = include_str!("../../swagger-ui/NOTICE"),
        dependencies = include_str!("../../swagger-ui/swagger-ui-bundle.js.LICENSE.txt"),
    );
    Ok((
        status,
        [(header::CONTENT_SECURITY_POLICY, policy)],
        Html(html),
    )
        .into_response())
}
