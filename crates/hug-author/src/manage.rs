//! Add or remove a single declaration. Leave shared handlers and storage alone.
use crate::{
    change_route::{references, select, Selected},
    identifier, quoted, routes, Proposal, Workspace,
};
use hug_source::{pages_in_workspace, LayoutNode};
use ruff_python_ast::{helpers::any_over_body, token::TokenKind, Expr, Stmt, StmtFunctionDef};
use ruff_text_size::Ranged;
use std::path::Path;

/// Copy a literal page under another binding and address in the same entry file.
pub fn duplicate_page(
    files: &Workspace,
    path: &str,
    page: &str,
    new_name: &str,
    new_route: &str,
) -> Result<Proposal, Vec<String>> {
    propose(files, path, page, Some((new_name, new_route))).map_err(|e| vec![e])
}

/// Remove a self-contained page only if the supplied sources have no known dependencies on it.
pub fn remove_page(files: &Workspace, path: &str, page: &str) -> Result<Proposal, Vec<String>> {
    propose(files, path, page, None).map_err(|e| vec![e])
}

fn literal(node: &LayoutNode) -> bool {
    node.kind != "opaque" && node.children.iter().all(literal)
}

// Guarded pages deliberately have no editable layout. Check a private copy of
// the body using the same literal grammar, without ever emitting that copy.
fn check_body(
    files: &Workspace,
    path: &str,
    selected: &Selected<'_>,
    f: &StmtFunctionDef,
) -> Result<(), String> {
    let manual = "Keep custom page logic, templates and computed providers in Python.";
    if f.returns.is_some() || f.is_async {
        return Err(manual.into());
    }
    if literal(&selected.root) {
        return Ok(());
    }
    let Expr::Call(call) = &f.decorator_list[0].expression else {
        return Err(manual.into());
    };
    let Some(Expr::Dict(map)) = call.arguments.find_keyword("provide").map(|k| &k.value) else {
        return Err(manual.into());
    };
    let [item] = map.items.as_slice() else {
        return Err(manual.into());
    };
    let [actor] = f.parameters.kwonlyargs.as_slice() else {
        return Err(manual.into());
    };
    if !matches!(&item.key, Some(Expr::StringLiteral(key)) if key.value.to_str() == "_actor")
        || !matches!(item.value, Expr::Name(_))
        || call.arguments.find_keyword("template").is_some()
        || f.parameters.iter().count() != 1
        || actor.name().as_str() != "_actor"
        || actor.default().is_some()
        || actor.parameter.annotation.is_some()
    {
        return Err(manual.into());
    }
    let mut check = selected.source.to_owned();
    check.replace_range(
        f.parameters.start().to_usize()..f.parameters.end().to_usize(),
        "()",
    );
    check.replace_range(
        call.arguments.start().to_usize()..call.arguments.end().to_usize(),
        &format!("({})", quoted(&selected.route.path)),
    );
    let pages = pages_in_workspace(Path::new(path), &check, files)?;
    if !pages
        .iter()
        .any(|p| p.name == selected.route.name && literal(&p.root))
    {
        return Err(manual.into());
    }
    Ok(())
}

fn dependencies(
    files: &Workspace,
    path: &str,
    updated: &str,
    page: &str,
    old: &str,
) -> Result<(), String> {
    let mut links = Vec::new();
    references(files, path, updated, old, &mut links);
    if !links.is_empty() {
        return Err(format!(
            "Resolve links to {old} before removing this page. {}",
            links.join(" ")
        ));
    }
    for (file, text) in files {
        if !file.ends_with(".py") {
            continue;
        }
        let source = if file == path { updated } else { text };
        let parsed = ruff_python_parser::parse_module(source)
            .map_err(|_| format!("Check Python syntax in {file} before removing a page."))?;
        let body = &parsed.syntax().body;
        if parsed
            .tokens()
            .iter()
            .any(|t| t.kind() == TokenKind::Identifier && &source[t.range()] == page)
            || any_over_body(body, |e| {
                matches!(e, Expr::StringLiteral(s)
                    if s.value.to_str() == page || s.value.to_str() == old)
            })
            || body.iter().any(|stmt| {
                matches!(stmt, Stmt::ImportFrom(i)
                    if i.names.iter().any(|n| n.name.as_str() == "*"))
            })
        {
            return Err(format!(
                "Review possible references to {page} in {file} before removal."
            ));
        }
    }
    Ok(())
}

fn propose(
    files: &Workspace,
    path: &str,
    page: &str,
    copy: Option<(&str, &str)>,
) -> Result<Proposal, String> {
    let selected = select(files, path, page)?;
    let source = selected.source;
    let parsed = ruff_python_parser::parse_module(source).map_err(|_| "Check Python syntax.")?;
    let f = parsed
        .syntax()
        .body
        .iter()
        .find_map(|stmt| match stmt {
            Stmt::FunctionDef(f) if f.name.as_str() == page => Some(f),
            _ => None,
        })
        .ok_or("Select a page declaration.")?;
    check_body(files, path, &selected, f)?;
    let start = f.decorator_list[0].start().to_usize();
    let end = f.end().to_usize();
    let old = &selected.route.path;
    let mut claims = selected.others;
    let mut updated = source.to_owned();
    let mut review = Vec::new();
    if let Some((name, route)) = copy {
        if !identifier(name)
            || name == "hug"
            || parsed
                .tokens()
                .iter()
                .any(|t| t.kind() == TokenKind::Identifier && &source[t.range()] == name)
        {
            return Err("Choose an unused public Python name for the copy.".into());
        }
        routes::check_page(route, &claims)?;
        if route == old {
            return Err("Choose a new address for the copy.".into());
        }
        // Insert after the complete line so its trailing comment stays with the original.
        let at = source[end..]
            .find(['\r', '\n'])
            .map_or(source.len(), |offset| end + offset);
        let newline = if source.contains("\r\n") {
            "\r\n"
        } else if source.contains('\r') {
            "\r"
        } else {
            "\n"
        };
        let mut declaration = source[start..end].to_owned();
        declaration.replace_range(
            f.name.start().to_usize() - start..f.name.end().to_usize() - start,
            name,
        );
        declaration.replace_range(
            selected.span.start + 1 - start..selected.span.end - 1 - start,
            route,
        );
        updated.insert_str(at, &format!("{newline}{newline}{newline}{declaration}"));
        let mut new = selected.route.clone();
        new.name = name.into();
        new.path = route.into();
        claims.insert(selected.index, selected.route.clone());
        claims.insert(selected.index + 1, new);
        review.push(format!("Copy {page} at {old} to {name} at {route}. Both pages call the same handlers and share their effects."));
        review.push(if selected.route.provider_declared == Some(true) {
            "The copy retains the same actor provider. Review its permissions and the new proxy rules.".into()
        } else {
            "The copy has no access provider. Review who can reach its controls at the new address.".into()
        });
        let mut masked = source.to_owned();
        masked.replace_range(selected.span.start..selected.span.end, "");
        references(files, path, &masked, old, &mut review);
    } else {
        if claims.iter().all(|r| r.asset_prefix) {
            return Err("Keep at least one HTTP registration in the entry file.".into());
        }
        // Keep original line numbers in diagnostics until reference checks pass.
        let breaks: String = source[start..end]
            .chars()
            .filter(|c| matches!(c, '\r' | '\n'))
            .collect();
        updated.replace_range(start..end, &breaks);
        dependencies(files, path, &updated, page, old)?;
        updated.replace_range(start..start + breaks.len(), "");
        review.push(format!("Remove only {page} at {old}. Check external clients, dynamic links and bookmarks. Handlers and stored records remain."));
    }
    let mut actual = routes::inspect(path, &updated)?;
    // Insertion and removal move line numbers. Compare all other claim details.
    for c in actual.iter_mut().chain(claims.iter_mut()) {
        c.line = 0;
    }
    if actual != claims {
        return Err("The proposed edit would affect another route.".into());
    }
    let pages = pages_in_workspace(Path::new(path), &updated, files)?;
    if let Some((name, route)) = copy {
        if !pages
            .iter()
            .any(|p| p.name == name && p.route.as_deref() == Some(route) && p.route_span.is_some())
        {
            return Err("Cannot verify the new page binding.".into());
        }
    }
    Ok(Proposal {
        files: Workspace::from([(path.into(), updated)]),
        pages,
        review,
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    const BASE: &str = r#"import hug

posts = store("notes")
def save(title: str): posts.add(title)
def identify(request): return check(request)

@hug.page("/")
def home():
    return hug.heading("Notes")

# Keep this heading comment.
"#;
    const ARCHIVE: &str = r#"@hug.page(
    path = '/archive',
    provide={"_actor": identify},
)
def archive(*, _actor):
    editor = hug.form(save, button="Enregistrer 📦")
    return hug.column(hug.heading("Café"), editor)"#;

    fn app(text: &str) -> Workspace {
        Workspace::from([("app.py".into(), text.to_owned())])
    }

    #[test]
    fn copy_preserves_actor_guard_handlers_and_original_source() {
        let source = format!(
            "{BASE}{ARCHIVE}  # original\n\n# shared reader\ndef read(): return posts.all()\n"
        )
        .replace('\n', "\r\n");
        let files = app(&source);
        let proposal = duplicate_page(&files, "app.py", "archive", "copy", "/drafts").unwrap();
        let duplicated = ARCHIVE
            .replace("def archive(", "def copy(")
            .replace("'/archive'", "'/drafts'")
            .replace('\n', "\r\n");
        let expected = source.replace("# original", &format!("# original\r\n\r\n\r\n{duplicated}"));
        assert_eq!(proposal.files["app.py"], expected);
        assert_eq!(files["app.py"], source);
        assert_eq!(proposal.pages.len(), 3);
        assert_eq!(proposal.pages[2].root.kind, "opaque");
        let claims = routes::inspect("app.py", &expected).unwrap();
        assert_eq!(claims[2].provider_declared, Some(true));
    }

    #[test]
    fn removal_leaves_everything_outside_the_declaration() {
        let suffix = "\n# Do not touch this function.\ndef read(): return posts.all()\n";
        let source = format!("{BASE}{ARCHIVE}{suffix}");
        let files = app(&source);
        let proposal = remove_page(&files, "app.py", "archive").unwrap();
        assert_eq!(proposal.files["app.py"], format!("{BASE}{suffix}"));
        assert_eq!(proposal.pages.len(), 1);
        assert_eq!(files["app.py"], source);
    }

    #[test]
    fn a_copy_of_the_real_board_is_still_a_literal_page() {
        let board = include_str!("../../../examples/board/board.py");
        let files = app(board);
        assert!(remove_page(&files, "app.py", "home").is_err());
        let draft = duplicate_page(&files, "app.py", "home", "second", "/two").unwrap();
        assert_eq!(draft.pages.len(), 2);
        assert!(draft.pages.iter().all(|p| literal(&p.root)));
        assert_eq!(draft.files["app.py"].matches("posts = store.").count(), 1);
        let reduced = remove_page(&draft.files, "app.py", "second").unwrap();
        assert_eq!(reduced.pages.len(), 1);
        assert_eq!(reduced.files["app.py"].trim_end(), board.trim_end());
    }

    #[test]
    fn removal_stops_for_links_imports_and_python_references() {
        for (name, reference) in [
            ("index.html", r#"<a href="/archive?filter=today">Read</a>"#),
            ("client.py", "from app import archive as view"),
            ("client.py", "import app\nview = app.archive"),
            ("client.py", "from app import *"),
            ("client.py", "url = '/arc' 'hive'"),
        ] {
            let mut files = app(&format!("{BASE}{ARCHIVE}"));
            files.insert(name.into(), reference.into());
            let reason = remove_page(&files, "app.py", "archive").unwrap_err();
            assert!(reason[0].contains(name), "{reason:?}");
        }
        for tail in [
            "alias = archive",
            "print(archive())",
            "open_url('/archive')",
        ] {
            let files = app(&format!("{BASE}{ARCHIVE}\n{tail}"));
            assert!(remove_page(&files, "app.py", "archive").is_err(), "{tail}");
        }
        let source = format!("{BASE}{ARCHIVE}\nopen_url('/archive')");
        let reason = remove_page(&app(&source), "app.py", "archive").unwrap_err();
        assert!(reason[0].contains(&format!("app.py:{}.", source.lines().count())));
    }

    #[test]
    fn only_copy_into_an_unoccupied_name_and_route() {
        let files = app(&format!(
            "{BASE}{ARCHIVE}\nhug.assets('/assets', directory='assets')"
        ));
        for (name, route) in [
            ("save", "/ok"),
            ("posts", "/ok"),
            ("_name", "/ok"),
            ("archive", "/ok"),
            ("copy", "/assets/file"),
            ("copy", "/"),
            ("copy", "/archive"),
            ("copy", "/x?query"),
        ] {
            assert!(duplicate_page(&files, "app.py", "archive", name, route).is_err());
        }
    }

    #[test]
    fn refuses_custom_logic_even_if_the_decorator_is_literal() {
        for declaration in [
            "@hug.page('/archive')\ndef archive():\n    audit()\n    return hug.text('OK')",
            "@hug.page('/archive')\ndef archive(): return hug.row(hug.text('OK'), hidden())",
            "@hug.page('/archive')\ndef archive(): return hug.text('OK') if allowed() else fallback()",
            "@hug.page('/archive')\ndef archive() -> factory(): return hug.text('OK')",
            "@hug.page('/archive', provide=guards())\ndef archive(*, _actor): return hug.text('OK')",
            "@hug.page('/archive', provide={'_actor': get()})\ndef archive(*, _actor): return hug.text('OK')",
            "@hug.page('/archive', provide={'_actor': identify})\ndef archive(*, _actor): return hug.text(_actor)",
            "@hug.page('/archive', template='index.html')\ndef archive(): return {}",
        ] {
            let files = app(&format!("{BASE}{declaration}"));
            assert!(duplicate_page(&files, "app.py", "archive", "copy", "/two").is_err(), "{declaration}");
            assert!(remove_page(&files, "app.py", "archive").is_err(), "{declaration}");
        }
    }
}
