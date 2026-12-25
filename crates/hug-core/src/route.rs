//! A route placeholder occupies exactly one nonempty path segment.
//! Keep a single grammar for planning, source tools and HTTP registration.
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

/// Both patterns must already have passed syntax validation.
pub fn overlaps(a: &str, b: &str) -> bool {
    let mut parts = b.split('/');
    a.split('/')
        .all(|s| parts.next().is_some_and(|t| compatible(s, t)))
        && parts.next().is_none()
}

/// An asset mount reserves its literal prefix and every descendant.
pub fn touches_mount(path: &str, prefix: &str) -> bool {
    let mut parts = path.split('/');
    prefix
        .split('/')
        .all(|s| parts.next().is_some_and(|t| compatible(s, t)))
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
