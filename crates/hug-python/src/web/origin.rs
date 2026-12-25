//! Never infer the site's authority from a request or a forwarded header.
use super::{header, header_value, HeaderMap};

#[derive(Clone)]
pub(super) struct Origin {
    authority: String,
    url: String,
    pub secure: bool,
}

impl Origin {
    pub(super) fn local(authority: String) -> Self {
        Self {
            url: format!("http://{authority}"),
            authority,
            secure: false,
        }
    }

    #[cfg(unix)]
    pub(super) fn https(authority: String) -> Self {
        Self {
            url: format!("https://{authority}"),
            authority,
            secure: true,
        }
    }

    pub(super) fn accepts(&self, headers: &HeaderMap) -> bool {
        headers.get_all(header::HOST).iter().count() == 1
            && header_value(headers, "host") == Some(&self.authority)
            && headers.get_all(header::ORIGIN).iter().count() <= 1
            && (!headers.contains_key(header::ORIGIN)
                || header_value(headers, "origin") == Some(&self.url))
    }
}
