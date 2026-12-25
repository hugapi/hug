//! Decode one segment at a time. Keep raw targets out of diagnostic text.
use super::{Inputs, StatusCode};
use percent_encoding::percent_decode_str;

const BAD: StatusCode = StatusCode::BAD_REQUEST;

pub(super) fn values(pattern: &str, path: &str) -> Result<Inputs, StatusCode> {
    let mut args = Inputs::new();
    if !pattern.contains('{') {
        return Ok(args);
    }
    let mut parts = path.split('/');
    for expected in pattern.split('/') {
        let raw = parts.next().ok_or(BAD)?;
        if let Some(name) = expected.strip_prefix('{').and_then(|v| v.strip_suffix('}')) {
            // A second decoding pass in an upstream, redirect or link must
            // never turn a value into a separator or navigation segment.
            let value = percent_decode_str(raw).decode_utf8().map_err(|_| BAD)?;
            if !hug_core::route::valid_segment(&value) {
                return Err(BAD);
            }
            args.insert(name.into(), value.into_owned().into());
        } else if expected != raw {
            return Err(BAD);
        }
    }
    if parts.next().is_some() {
        return Err(BAD);
    }
    Ok(args)
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn decode_once_without_form_encoding() {
        assert_eq!(values("/v/{id}", "/v/a+b%20%C3%A9").unwrap()["id"], "a+b é");
        for segment in [
            "", ".", "%2E.", "%00", "a%2Fb", "%5c", "%252f", "%ff", "%", "a/b",
        ] {
            assert!(values("/v/{id}", &format!("/v/{segment}")).is_err());
        }
    }
}
