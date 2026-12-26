//! The same router and request middleware as local serving, without a socket.
use super::{build_router, header, header_value, io, App, Router};
use axum::{
    body::{to_bytes, Body},
    http::Request,
};
use pyo3::prelude::*;
use tower::ServiceExt;

const HOST: &str = "127.0.0.1:0";

#[pyclass]
pub struct Client {
    router: Router,
    path: String,
    api: bool,
    cookie: Option<String>,
}

impl Client {
    pub(crate) fn new(app: App, kind: &str) -> io::Result<Self> {
        let api = kind == "post";
        let path = if api {
            format!("/{}", app.plan.name.replace('_', "-"))
        } else {
            "/".into()
        };
        let router = build_router(
            vec![(kind.into(), path.clone(), app)],
            api,
            vec![],
            super::Origin::local(HOST.into()),
            0,
            None,
            Default::default(),
        )?;
        Ok(Self {
            router,
            path,
            api,
            cookie: None,
        })
    }
    pub fn send(&mut self, body: Option<String>) -> io::Result<(u16, String, String)> {
        let mut request = match &body {
            None => Request::get(&self.path),
            Some(_) => Request::post(&self.path).header(
                header::CONTENT_TYPE,
                if self.api {
                    "application/json"
                } else {
                    "application/x-www-form-urlencoded"
                },
            ),
        }
        .header(header::HOST, HOST);
        if let Some(cookie) = &self.cookie {
            request = request.header(header::COOKIE, cookie);
        }
        let request = request
            .body(Body::from(body.unwrap_or_default()))
            .map_err(io::Error::other)?;
        tokio::runtime::Builder::new_current_thread()
            .enable_all()
            .build()?
            .block_on(async {
                let response = self
                    .router
                    .clone()
                    .oneshot(request)
                    .await
                    .expect("infallible router");
                if let Some(value) = header_value(response.headers(), "set-cookie") {
                    self.cookie = value.split(';').next().map(str::to_owned);
                }
                let status = response.status().as_u16();
                if status == 303 && header_value(response.headers(), "location") != Some(&self.path)
                {
                    return Err(io::Error::other("Unexpected fixture redirect"));
                }
                let media = header_value(response.headers(), "content-type")
                    .unwrap_or_default()
                    .to_owned();
                let bytes = to_bytes(response.into_body(), 1024 * 1024)
                    .await
                    .map_err(io::Error::other)?;
                Ok((
                    status,
                    media,
                    String::from_utf8(bytes.to_vec()).map_err(io::Error::other)?,
                ))
            })
    }
}

#[pymethods]
impl Client {
    #[pyo3(signature = (body=None))]
    fn __call__(&mut self, py: Python<'_>, body: Option<String>) -> PyResult<(u16, String)> {
        let (status, _, text) = py.detach(move || self.send(body))?;
        Ok((status, text))
    }
}
