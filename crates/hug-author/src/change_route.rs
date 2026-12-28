//! Move a single authored page. The caller owns review, conflict checks and saving.
use crate::{identifier, routes, Proposal, Workspace};
use hug_source::{section_catalog, ActorPageLayout};
use ruff_python_ast::{Expr, Stmt};
use std::path::Path;

/// Change only the bytes between the selected page's path quotes.
pub fn change_route(
    files: &Workspace,
    path: &str,
    page: &str,
    new_route: &str,
) -> Result<Proposal, Vec<String>> {
    propose(files, path, page, new_route).map_err(|reason| vec![reason])
}

pub(super) struct Selected<'a> {
    pub source: &'a str,
    pub route: routes::Route,
    pub index: usize,
    pub span: hug_source::ByteSpan,
    pub others: Vec<routes::Route>,
    pub root: hug_source::LayoutNode,
    pub guarded: Option<ActorPageLayout>,
}

pub(super) fn select<'a>(
    files: &'a Workspace,
    path: &str,
    page: &str,
) -> Result<Selected<'a>, String> {
    if !path
        .strip_suffix(".py")
        .is_some_and(|m| identifier(m) && m != "hug")
        || !identifier(page)
        || files.keys().any(|key| {
            key.eq_ignore_ascii_case("__init__.py")
                || key.eq_ignore_ascii_case("hug.py")
                || key.eq_ignore_ascii_case("hug/__init__.py")
                || (key != path && key.eq_ignore_ascii_case(path))
        })
    {
        return Err("Choose a public page in an unambiguous standalone Python file.".into());
    }
    let source = files
        .get(path)
        .ok_or("Supply the exact source for the selected page.")?;
    if source.len() > 16 * 1024 * 1024 {
        return Err("Choose a smaller entry file for this proposal.".into());
    }
    let mut claims = routes::inspect(path, source)?;
    let catalog = section_catalog(Path::new(path), source, files)?;
    let selected = catalog
        .pages
        .into_iter()
        .find(|p| p.name == page)
        .ok_or("Choose a public function with a direct @hug.page decorator.")?;
    let (Some(old), Some(span)) = (&selected.route, selected.route_span) else {
        return Err("Choose one unambiguous @hug.page with a literal path.".into());
    };
    let literal = &source[span.start..span.end];
    if !literal.starts_with(['\'', '"']) || literal.get(1..literal.len() - 1) != Some(old) {
        return Err("Use a simple quoted path without escapes or prefixes.".into());
    }
    // Reject both an already ambiguous source and an occupied destination.
    let index = claims
        .iter()
        .position(|r| r.name == page && &r.path == old)
        .ok_or("Cannot identify the original page registration.")?;
    let original = claims.remove(index);
    routes::check_page(old, &claims)?;
    Ok(Selected {
        source,
        route: original,
        index,
        span,
        others: claims,
        root: selected.root,
        guarded: catalog.guarded.into_iter().find(|g| g.layout.name == page),
    })
}

const ACCESS: &str = "Review page access in Python. Use a direct _actor mapping to a verified provider and a literal layout.";

// Do not put an arbitrary expression from the decorator in a route diff.
// A public template or conditional page may still have an opaque body.
fn check_options(source: &str, page: &str, old: &str) -> Result<(), String> {
    let parsed = ruff_python_parser::parse_module(source).map_err(|_| ACCESS)?;
    crate::links::ensure_unreferenced(&parsed.syntax().body, old)?;
    let call = parsed
        .syntax()
        .body
        .iter()
        .find_map(|statement| {
            let Stmt::FunctionDef(f) = statement else {
                return None;
            };
            if f.name.as_str() != page {
                return None;
            }
            let Expr::Call(call) = &f.decorator_list.first()?.expression else {
                return None;
            };
            Some(call)
        })
        .ok_or(ACCESS)?;
    for keyword in &call.arguments.keywords {
        if matches!(keyword.arg.as_deref(), Some("title" | "template"))
            && !matches!(&keyword.value, Expr::NoneLiteral(_))
            && !matches!(&keyword.value, Expr::StringLiteral(s) if !s.value.is_implicit_concatenated())
        {
            return Err("Use a literal page title or template before moving this route.".into());
        }
    }
    Ok(())
}

fn access(
    files: &Workspace,
    path: &str,
    source: &str,
    route: &routes::Route,
    verified: Option<ActorPageLayout>,
) -> Result<Option<(String, String)>, String> {
    match route.provider_declared {
        None => Err(ACCESS.into()),
        Some(false) => Ok(None),
        Some(true) => {
            // Existing handwritten guards may use path= or an unannotated
            // provider. Both projections require the resolved declaration.
            let actor = if let Some(verified) = verified {
                verified.actor
            } else {
                ActorPageLayout::existing(Path::new(path), source, files, &route.name)?
                    .ok_or(ACCESS)?
                    .actor
            };
            Ok(Some((actor.path, actor.name)))
        }
    }
}

fn propose(files: &Workspace, path: &str, page: &str, new_route: &str) -> Result<Proposal, String> {
    routes::validate_path(new_route)?;
    let Selected {
        source,
        route: original,
        index,
        span,
        others: mut claims,
        guarded,
        root,
    } = select(files, path, page)?;
    check_options(source, page, &original.path)?;
    let mut media = Vec::new();
    crate::links::review_calls(
        files,
        path,
        guarded.as_ref().map_or(&root, |g| &g.layout.root),
        &mut media,
    )?;
    let provider = access(files, path, source, &original, guarded)?;
    let old = original.path.clone();
    if old == new_route {
        return Err("Choose a different route.".into());
    }
    routes::check_page(new_route, &claims)?;
    let mut updated = source.to_owned();
    updated.replace_range(span.start + 1..span.end - 1, new_route);
    claims.insert(
        index,
        routes::Route {
            path: new_route.into(),
            ..original
        },
    );
    if routes::inspect(path, &updated)? != claims {
        return Err("The new registration differs from the proposed change.".into());
    }
    crate::site::validate_edit(files, path, source, &updated)?;
    let after = section_catalog(Path::new(path), &updated, files)?;
    let guarded = after.guarded.into_iter().find(|g| g.layout.name == page);
    if access(files, path, &updated, &claims[index], guarded)? != provider {
        return Err(ACCESS.into());
    }
    let pages = after.pages;
    if !pages
        .iter()
        .any(|p| p.name == page && p.route.as_deref() == Some(new_route) && p.route_span.is_some())
    {
        return Err("Cannot verify the updated page address.".into());
    }
    let mut review = vec![
        format!("{path} moves {page} from {old} to {new_route}. The registry reserves GET and POST. No redirect is added."),
        match provider {
            Some((module, name)) => format!("Keep _actor bound to {name} in {module}. Review permissions and proxy rules at the new address."),
            None => "No page provider is declared. Review permissions and proxy rules at the new address.".into(),
        },
        "Check links, forms, tests and external clients. Text matches can miss computed addresses.".into(),
    ];
    review.extend(media);
    // Omit the selected literal from the search without hiding same-line comments.
    let mut masked = source.to_owned();
    masked.replace_range(span.start..span.end, "");
    references(files, path, &masked, &old, &mut review);
    Ok(Proposal {
        files: Workspace::from([(path.into(), updated)]),
        pages,
        review,
    })
}

// A text match is a review hint, never evidence that a link should be rewritten.
pub(super) fn references(
    files: &Workspace,
    path: &str,
    masked: &str,
    old: &str,
    review: &mut Vec<String>,
) {
    let mut remaining = 50;
    for (file, text) in files {
        let source = if file == path { masked } else { text };
        if !source.contains(old) {
            continue;
        }
        for (i, line) in source
            .replace("\r\n", "\n")
            .replace('\r', "\n")
            .lines()
            .enumerate()
        {
            let candidate = line.match_indices(old).any(|(at, _)| {
                let next = line[at + old.len()..].chars().next();
                next.is_none_or(|c| c.is_whitespace() || "'\"`?#)]}>,".contains(c))
            });
            if candidate {
                if remaining == 0 {
                    review.push(
                        "More than 50 possible references. Search the remaining files manually."
                            .into(),
                    );
                    return;
                }
                review.push(format!("Possible reference at {file}:{}.", i + 1));
                remaining -= 1;
            }
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn app(source: &str) -> Workspace {
        Workspace::from([("app.py".into(), source.into())])
    }

    #[test]
    fn keeps_providers_comments_and_newlines_and_reviews_references_without_values() {
        let source = r#"# Café 📦
import hug
from accounts import identify
@hug.page(
    path = '/old',  # see /old?tab=2
    provide={"_actor": identify},
)
def home(*, _actor):
    return hug.text("/old")
"#
        .replace('\n', "\r\n");
        let mut files = app(&source);
        files.insert(
            "accounts.py".into(),
            "def identify(request): return verify(request)".into(),
        );
        files.insert("notes.md".into(), "[See](/old#details)\n/older\n".into());
        files.insert("links.html".into(), "<a href='/old'>sensitive</a>".into());
        let change = change_route(&files, "app.py", "home", "/new").unwrap();
        assert_eq!(files["app.py"], source);
        assert_eq!(change.files.len(), 1);
        assert_eq!(
            change.files["app.py"],
            source.replacen("'/old'", "'/new'", 1)
        );
        assert_eq!(change.pages[0].route.as_deref(), Some("/new"));
        assert_eq!(change.pages[0].root.kind, "opaque");
        let review = change.review.join("\n");
        for expected in ["app.py:5", "app.py:9", "notes.md:1", "links.html:1"] {
            assert!(review.contains(expected), "{review}");
        }
        assert!(!review.contains("sensitive") && !review.contains("notes.md:2"));
    }

    #[test]
    fn reopens_a_changed_page_and_ignores_routes_from_other_entry_points() {
        let board = include_str!("../../../examples/board/board.py");
        let mut files = app(board);
        files.insert(
            "other.py".into(),
            "import hug\nhug.get('/board')(other)".into(),
        );
        let first = change_route(&files, "app.py", "home", "/board").unwrap();
        assert_eq!(first.pages[0].root.kind, "column");
        assert_eq!(
            first.files["app.py"],
            board.replace("@hug.page(\"/\")", "@hug.page(\"/board\")")
        );
        let undo = change_route(&first.files, "app.py", "home", "/").unwrap();
        assert_eq!(undo.files["app.py"], board);
    }

    #[test]
    fn conflicts_include_assets_and_both_http_methods() {
        let source = r#"import hug
@hug.page("/old", template="index.html")
def home(): return {}
hug.assets("/static", directory="assets")
hug.get("/read")(read)
hug.post("/write")(write)
"#;
        let files = app(source);
        for dest in [
            "/old",
            "/static/logo",
            "/read",
            "/write",
            "/../oops",
            "/{id}",
        ] {
            assert!(
                change_route(&files, "app.py", "home", dest).is_err(),
                "{dest}"
            );
        }
        let proposal = change_route(&files, "app.py", "home", "/about").unwrap();
        assert_eq!(proposal.files["app.py"], source.replace("/old", "/about"));
        let conflict = app(&format!("{source}hug.stream('/old')(events)"));
        assert!(change_route(&conflict, "app.py", "home", "/about").is_err());
    }

    #[test]
    fn ambiguous_or_computed_pages_have_no_edit() {
        for declaration in [
            "@wrapper\n@hug.page('/old')\ndef home(): pass",
            "@hug.page('/old', **settings)\ndef home(): pass",
            "@hug.page('/' 'old')\ndef home(): pass",
            "@hug.page(r'/old')\ndef home(): pass",
            "@hug.page('/o\\x6cd')\ndef home(): pass",
            "@hug.page(route)\ndef home(): pass",
            "@hug.page('/old')\ndef home[T](): pass",
            "@hug.page('/old')\ndef home(): pass\nhome = another",
            "@hug.page('/old')\ndef home(): pass\nhug.get(other)(index)",
            "if allowed:\n    @hug.page('/old')\n    def home(): pass",
            "def home(): pass\nhug.page('/old')(home)",
            "hug = ui\n@hug.page('/old')\ndef home(): pass",
            "def patch():\n    hug.page = custom\n@hug.page('/old')\ndef home(): pass",
        ] {
            let files = app(&format!("import hug\n{declaration}"));
            assert!(
                change_route(&files, "app.py", "home", "/new").is_err(),
                "{declaration}"
            );
        }
    }
}
