//! Explicit public installation metadata, independent of the signed-in session.
use super::{assets, io, App, HeaderMap, IntoResponse, Origin, Router, StatusCode};
use axum::{body::Bytes, routing::get};
use pyo3::{exceptions::PyValueError, PyResult};
use std::path::PathBuf;

const PREFIX: &str = "/hug-pwa";

pub(crate) struct Install {
    manifest: Bytes,
    color: String,
    offline: bool,
}

impl Install {
    pub(crate) fn new(
        (name, short, color, offline): (String, String, String, bool),
    ) -> PyResult<Self> {
        // The color also goes into a quoted HTML attribute.
        if color.len() != 7
            || !color.starts_with('#')
            || !color.as_bytes()[1..].iter().all(u8::is_ascii_hexdigit)
        {
            return Err(PyValueError::new_err("Invalid hug.pwa theme color."));
        }
        let manifest = serde_json::json!({
            "name": name, "short_name": short, "theme_color": color,
            "background_color":"#ffffff", "display":"standalone",
            "id":"/", "start_url":"/", "scope":"/",
            "icons":[
                {"src":"/hug-pwa/icon-192.png","sizes":"192x192","type":"image/png"},
                {"src":"/hug-pwa/icon-512.png","sizes":"512x512","type":"image/png"}
            ]
        });
        Ok(Self {
            manifest: Bytes::from(manifest.to_string()),
            color,
            offline,
        })
    }

    pub(super) fn decorate(
        &self,
        mut html: String,
        policy: &mut String,
        nonce: &str,
        interactive: bool,
    ) -> String {
        let Some(end) = html.find("</head>") else {
            return html;
        };
        policy.push_str("; manifest-src 'self'");
        let mut tags = format!(
            r#"<link rel="manifest" href="/hug-pwa/app.webmanifest">
<link rel="apple-touch-icon" href="/hug-pwa/icon-192.png">
<meta name="theme-color" content="{}">"#,
            self.color
        );
        if self.offline {
            if !interactive {
                policy.push_str(&format!("; script-src 'nonce-{nonce}'"));
            }
            policy.push_str("; worker-src 'self'");
            tags.push_str(&format!(
                r#"<script nonce="{nonce}">
if (isSecureContext && "serviceWorker" in navigator) {{
  navigator.serviceWorker.register("/hug-pwa/offline.js", {{scope:"/"}})
    .catch(() => console.warn("hug: offline notice unavailable"));
}}
</script>"#
            ));
        }
        html.insert_str(end, &tags);
        html
    }
}

pub(super) fn mount(
    mut router: Router,
    origin: &Origin,
    install: &Install,
    routes: &[(String, String, App)],
    mounts: &[(String, PathBuf)],
) -> io::Result<Router> {
    if routes
        .iter()
        .any(|(_, path, _)| hug_core::route::touches_mount(path, PREFIX))
        || mounts
            .iter()
            .any(|(prefix, _)| assets::overlaps(PREFIX, prefix) || assets::overlaps(prefix, PREFIX))
    {
        return Err(io::Error::other("hug.pwa reserves /hug-pwa and its descendants. Choose a different route or asset mount."));
    }
    let mut files = vec![
        (
            "app.webmanifest",
            "application/manifest+json",
            install.manifest.clone(),
        ),
        (
            "icon-192.png",
            "image/png",
            Bytes::from_static(include_bytes!(
                "../../../../flutter/web/install/icon-192.png"
            )),
        ),
        (
            "icon-512.png",
            "image/png",
            Bytes::from_static(include_bytes!(
                "../../../../flutter/web/install/icon-512.png"
            )),
        ),
    ];
    if install.offline {
        files.push((
            "offline.js",
            "text/javascript",
            Bytes::from_static(include_bytes!("pwa/offline.js")),
        ));
    }
    for (name, mime, data) in files {
        let expected = origin.clone();
        router = router.route(
            &format!("{PREFIX}/{name}"),
            get(move |headers: HeaderMap| async move {
                if !expected.accepts(&headers) {
                    return StatusCode::FORBIDDEN.into_response();
                }
                let mut response = (
                    [
                        ("content-type", mime),
                        ("cache-control", "no-store"),
                        ("x-content-type-options", "nosniff"),
                        ("cross-origin-resource-policy", "same-origin"),
                        (
                            "content-security-policy",
                            "default-src 'none'; connect-src 'self'; frame-ancestors 'none'",
                        ),
                    ],
                    data,
                )
                    .into_response();
                if name == "offline.js" {
                    response.headers_mut().insert(
                        "service-worker-allowed",
                        axum::http::HeaderValue::from_static("/"),
                    );
                }
                response
            }),
        );
    }
    Ok(router)
}
