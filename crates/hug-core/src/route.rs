//! A route placeholder occupies exactly one nonempty path segment.
//! Keep a single grammar for planning, source tools and HTTP registration.
use crate::{Errors, FieldError, Inputs, Kind, Plan, Source};
use std::collections::BTreeSet;

fn capture(part: &str) -> Option<&str> {
    part.strip_prefix('{')?.strip_suffix('}')
}

pub fn parameters(path: &str) -> Result<Vec<&str>, &'static str> {
    if !path.starts_with('/') || path.contains("//") {
        return Err("Start the route with / and use single slashes.");
    }
    let mut names = Vec::new();
    let mut seen = BTreeSet::new();
    for part in path.split('/') {
        if let Some(name) = capture(part) {
            if !name.as_bytes().first().is_some_and(u8::is_ascii_alphabetic)
                || !name.bytes().all(|b| b.is_ascii_alphanumeric() || b == b'_')
                || !seen.insert(name)
            {
                return Err("Use distinct public path names such as {book_id}.");
            }
            names.push(name);
        } else if matches!(part, "." | "..")
            || !part
                .bytes()
                .all(|b| b.is_ascii_alphanumeric() || b"_.-".contains(&b))
        {
            return Err(
                "Use a local path such as /books/{book_id}. Each parameter needs a whole segment.",
            );
        }
    }
    Ok(names)
}

fn compatible(a: &str, b: &str) -> bool {
    a == b || (!a.is_empty() && !b.is_empty() && (capture(a).is_some() || capture(b).is_some()))
}

/// A local raster image URL. Callers must also check the registered mount.
/// Restrict component paths to literal URL segments so browser normalization
/// and decoding cannot change the selected asset.
pub fn image_path(path: &str) -> bool {
    parameters(path).is_ok_and(|names| names.is_empty())
        && path
            .split('/')
            .skip(1)
            .all(|part| !part.is_empty() && !part.starts_with('.') && !part.ends_with('.'))
        && path.rsplit_once('.').is_some_and(|(_, extension)| {
            ["png", "jpg", "jpeg", "gif", "webp"]
                .iter()
                .any(|allowed| extension.eq_ignore_ascii_case(allowed))
        })
}

/// Both patterns must already have passed syntax validation.
pub fn overlaps(a: &str, b: &str) -> bool {
    let mut parts = b.split('/');
    a.split('/')
        .all(|s| parts.next().is_some_and(|t| compatible(s, t)))
        && parts.next().is_none()
}

/// Axum selects the path before checking the method. Permit that precedence
/// only for JSON operations and their fixed documentation endpoints. Page,
/// form and stream addresses retain exclusive ownership of all matches.
pub fn conflicts(a: &str, kind: &str, b: &str, other_kind: &str) -> bool {
    fn allows_precedence(kind: &str) -> bool {
        matches!(
            kind,
            "get" | "post" | "put" | "patch" | "delete" | "head" | "options" | "docs" | "schema"
        )
    }

    if !overlaps(a, b) {
        return false;
    }
    if !allows_precedence(kind) || !allows_precedence(other_kind) {
        return true;
    }
    // A strict subset has additional literals on exactly one side. Equal
    // shapes (even renamed captures) and crossing patterns remain ambiguous.
    let mut left = false;
    let mut right = false;
    for (s, t) in a.split('/').zip(b.split('/')) {
        match (capture(s), capture(t)) {
            (None, Some(_)) => left = true,
            (Some(_), None) => right = true,
            _ => {}
        }
    }
    left == right
}

/// An asset mount reserves its literal prefix and every descendant.
pub fn touches_mount(path: &str, prefix: &str) -> bool {
    let mut parts = path.split('/');
    prefix
        .split('/')
        .all(|s| parts.next().is_some_and(|t| compatible(s, t)))
}

/// A decoded segment must survive links and redirects without reinterpretation.
pub fn valid_segment(value: &str) -> bool {
    !matches!(value, "" | "." | "..")
        && !value.contains(['/', '\\', '%'])
        && !value.chars().any(char::is_control)
}

impl Plan {
    pub fn validate_route(&self, pattern: &str) -> Result<(), &'static str> {
        for name in parameters(pattern)? {
            if !self.fields.iter().any(|f| {
                f.name == name
                    && f.required()
                    && !f.nullable
                    && !matches!(&f.kind, Kind::Choices(items) if items.iter().any(|v| !valid_segment(v)))
                    && matches!(
                        f.kind.base(),
                        Kind::Integer
                            | Kind::Boolean
                            | Kind::Float
                            | Kind::Text
                            | Kind::Choices(_)
                            | Kind::Date
                            | Kind::Time
                            | Kind::DateTime
                    )
            }) {
                return Err("Each path name needs a required public scalar parameter.");
            }
        }
        Ok(())
    }

    /// URL values are text even when the remaining fields come from JSON.
    pub fn bind_http(
        &self,
        mut input: Inputs,
        source: Source,
        captures: Inputs,
    ) -> Result<Inputs, Errors> {
        for (name, value) in captures {
            if input.contains_key(&name) {
                return Err(vec![FieldError {
                    field: name,
                    code: "duplicate_source",
                    message: "Supply this value only in the path.".into(),
                }]);
            }
            let value = if source == Source::Json {
                let Some(field) = self.fields.iter().find(|f| f.name == name) else {
                    return Err(vec![FieldError {
                        field: name,
                        code: "unexpected",
                        message: "Unknown path parameter.".into(),
                    }]);
                };
                field
                    .parse(&value, Source::Query)
                    .map_err(|error| vec![error])?
            } else {
                value
            };
            input.insert(name, value);
        }
        self.bind(&input, source)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn placeholders_are_distinct_public_segments() {
        assert_eq!(
            parameters("/a/{item}/{part_id}/").unwrap(),
            ["item", "part_id"]
        );
        for bad in [
            "/{a}/{a}", "/{_a}", "/{}", "/{1a}", "/a{b}", "/{*x}", "/x//y", "/a/..", "/{x.y}",
        ] {
            assert!(parameters(bad).is_err(), "{bad}");
        }
    }
    #[test]
    fn json_precedence_requires_strict_containment() {
        for (a, b, conflict) in [
            ("/users/me", "/users/{name}", false),
            ("/a/{x}/b", "/{y}/{z}/{id}", false),
            ("/a/{x}/b", "/{y}/c/{id}", true),
            ("/{x}", "/{y}", true),
            ("/docs", "/docs", true),
            ("/a/{x}", "/b/{y}", false),
        ] {
            assert_eq!(conflicts(a, "get", b, "put"), conflict);
            assert_eq!(conflicts(b, "put", a, "get"), conflict);
        }
        for kind in ["page", "template", "ui", "stream", "sse"] {
            assert!(conflicts("/docs", "docs", "/{slug}", kind));
            assert!(conflicts("/users/me", kind, "/users/{user}", "get"));
        }
        assert!(!conflicts("/openapi.json", "schema", "/{slug}", "get"));
    }

    #[test]
    fn partial_overlaps_are_real_conflicts() {
        for (a, b, want) in [
            ("/a/{x}", "/{y}/b", true),
            ("/{x}", "/", false),
            ("/a/{x}", "/a/", false),
            ("/a/{x}", "/a/b/", false),
            ("/{x}/a", "/b/a", true),
        ] {
            assert_eq!(overlaps(a, b), want);
            assert_eq!(overlaps(b, a), want);
        }
        assert!(touches_mount("/{group}/logo", "/assets"));
        assert!(touches_mount("/assets/{file}", "/assets"));
        assert!(!touches_mount("/{file}", "/assets/site"));
        assert!(!touches_mount("/assets2/{file}", "/assets"));
    }
}
