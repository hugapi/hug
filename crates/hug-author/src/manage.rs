//! Add or remove a single declaration. Leave shared handlers and storage alone.
use crate::{
    change_route::{references as links, select, Selected},
    identifier, routes, Proposal, Workspace,
};
use hug_source::{section_catalog, ActorPageLayout, LayoutNode};
use ruff_python_ast::{Stmt, StmtFunctionDef};
use ruff_text_size::Ranged;
use std::{borrow::Cow, collections::BTreeSet, path::Path};

pub(crate) mod references;
pub use references::PageReference;

#[derive(Clone, Copy)]
enum Edit<'a> {
    Duplicate(&'a str, &'a str),
    Rename(&'a str),
    Remove,
}

/// Locations in the original UTF-8 Python buffers, excluding the selected declaration name.
pub fn page_references(
    files: &Workspace,
    path: &str,
    page: &str,
) -> Result<Vec<PageReference>, Vec<String>> {
    let selected = select(files, path, page).map_err(|e| vec![e])?;
    references::workspace(files, path, selected.source, page, None).map_err(|e| vec![e])
}

/// Rename a Python declaration only. No route changes or edits to other references.
pub fn rename_page(
    files: &Workspace,
    path: &str,
    page: &str,
    new_name: &str,
) -> Result<Proposal, Vec<String>> {
    propose(files, path, page, Edit::Rename(new_name)).map_err(|e| vec![e])
}

/// Copy a literal page under another binding and address in the same entry file.
pub fn duplicate_page(
    files: &Workspace,
    path: &str,
    page: &str,
    new_name: &str,
    new_route: &str,
) -> Result<Proposal, Vec<String>> {
    propose(files, path, page, Edit::Duplicate(new_name, new_route)).map_err(|e| vec![e])
}

/// Remove a self-contained page only if the supplied sources have no known dependencies on it.
pub fn remove_page(files: &Workspace, path: &str, page: &str) -> Result<Proposal, Vec<String>> {
    propose(files, path, page, Edit::Remove).map_err(|e| vec![e])
}

fn literal(node: &LayoutNode) -> bool {
    node.kind != "opaque" && node.children.iter().all(literal)
}

// The page provider controls entry. A particular reader or action might
// still be shared. Report each distinct handler in the copied subtree once.
pub(super) fn copied_controls(page: &ActorPageLayout, node: &[usize]) -> Vec<String> {
    let mut seen = BTreeSet::new();
    let mut review = Vec::new();
    for control in &page.controls {
        if !control.node.starts_with(node)
            || !seen.insert((&control.kind, &control.path, &control.target))
        {
            continue;
        }
        let handler = format!("{} / {}", control.path, control.target);
        let role = if control.kind == "form" {
            "action"
        } else {
            "reader"
        };
        review.push(if control.receives_actor {
            format!("The copied {role} {handler} receives _actor. Verify it enforces the intended permissions.")
        } else if role == "action" {
            format!("Shared action {handler} receives no account. Verify every admitted user may perform it.")
        } else {
            format!("Shared reader {handler} receives no account. Verify every admitted user may see its rows.")
        });
    }
    review
}

// Keep the actual decorator and signature in the inspected source. An
// expression in a decorator runs each time Python creates a declaration.
fn check_body(
    files: &Workspace,
    path: &str,
    selected: &mut Selected<'_>,
    f: &StmtFunctionDef,
) -> Result<(), String> {
    if !f.is_async && f.returns.is_none() {
        match selected.route.provider_declared {
            Some(false) if literal(&selected.root) => return Ok(()),
            Some(true) => {
                if selected.guarded.is_none() {
                    selected.guarded = ActorPageLayout::existing(
                        Path::new(path),
                        selected.source,
                        files,
                        &selected.route.name,
                    )?;
                }
                if selected.guarded.is_some() {
                    return Ok(());
                }
            }
            _ => {}
        }
    }
    Err("Review the page body and provider in Python. Use a literal layout, a named provider and resolved actions.".into())
}

fn require_unreferenced(
    files: &Workspace,
    path: &str,
    source: &str,
    page: &str,
    old: Option<&str>,
) -> Result<(), String> {
    let mut checked = Cow::Borrowed(files);
    if let Some(old) = old {
        // Siblings can have their own entry points. Their declarations are
        // not links. Keep every other occurrence in the reference check.
        for (file, text) in files {
            if file == path || !file.ends_with(".py") || !text.contains(old) {
                continue;
            }
            for layout in hug_source::pages_from_text(Path::new(file), text)?
                .into_iter()
                .rev()
            {
                if layout.route.as_deref() == Some(old) {
                    if let Some(span) = layout.route_span {
                        checked
                            .to_mut()
                            .get_mut(file)
                            .unwrap()
                            .replace_range(span.start..span.end, "''");
                    }
                }
            }
        }
        let mut warnings = Vec::new();
        links(&checked, path, source, old, &mut warnings);
        if !warnings.is_empty() {
            return Err(format!(
                "Resolve links to {old} before removing this page. {}",
                warnings.join(" ")
            ));
        }
    }
    if let Some(first) = references::workspace(&checked, path, source, page, old)?.first() {
        return Err(format!(
            "Review possible references to {page} at {}:{} before this edit.",
            first.path, first.line
        ));
    }
    Ok(())
}

fn propose(files: &Workspace, path: &str, page: &str, edit: Edit<'_>) -> Result<Proposal, String> {
    let mut selected = select(files, path, page)?;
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
    check_body(files, path, &mut selected, f)?;
    let start = f.decorator_list[0].start().to_usize();
    let end = f.end().to_usize();
    let old = &selected.route.path;
    let mut claims = selected.others;
    let mut updated = source.to_owned();
    let mut review = Vec::new();
    let target = match edit {
        Edit::Duplicate(name, route) => Some((name, route)),
        Edit::Rename(name) => Some((name, old.as_str())),
        Edit::Remove => None,
    };
    if let Some((name, _)) = target {
        if !identifier(name)
            || name == "hug"
            || !references::scan(path, source, name, false, None)?.is_empty()
        {
            return Err("Choose an unused public Python name for the page.".into());
        }
    }
    if let Edit::Rename(name) = edit {
        require_unreferenced(files, path, source, page, None)?;
        updated.replace_range(f.name.start().to_usize()..f.name.end().to_usize(), name);
        let mut renamed = selected.route.clone();
        renamed.name = name.into();
        claims.insert(selected.index, renamed);
        review.push(format!("Rename {page} to {name} in {path}. The address stays {old}. Check callers outside this workspace."));
    } else if let Edit::Duplicate(name, route) = edit {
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
        if let Some(guard) = &selected.guarded {
            crate::links::review(files, path, &guard.layout.root, &mut review)?;
            review.push(format!("The copy retains the same actor provider {} / {}. Review its permissions and the new proxy rules.", guard.actor.path, guard.actor.name));
            review.extend(copied_controls(guard, &[]));
        } else {
            crate::links::review(files, path, &selected.root, &mut review)?;
            review.push("The copy has no access provider. Review who can reach its controls at the new address.".into());
        }
        let mut masked = source.to_owned();
        masked.replace_range(selected.span.start..selected.span.end, "");
        links(files, path, &masked, old, &mut review);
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
        let remaining = parsed
            .syntax()
            .body
            .iter()
            .filter(|s| s.start() != f.start());
        crate::links::ensure_unreferenced(remaining, old)?;
        require_unreferenced(files, path, &updated, page, Some(old))?;
        updated.replace_range(start..start + breaks.len(), "");
        review.push(format!("Remove only {page} at {old}. Check external clients, dynamic links and bookmarks. Handlers and stored records remain."));
    }
    if !matches!(edit, Edit::Rename(_)) {
        crate::site::validate_edit(files, path, source, &updated)?;
    }
    let mut actual = routes::inspect(path, &updated)?;
    // Insertion and removal move line numbers. Compare all other claim details.
    for c in actual.iter_mut().chain(claims.iter_mut()) {
        c.line = 0;
    }
    if actual != claims {
        return Err("The proposed edit would affect another route.".into());
    }
    let pages = section_catalog(Path::new(path), &updated, files)?.pages;
    if let Some((name, route)) = target {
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
    fn rename_changes_only_the_binding_and_keeps_url_links_and_guard() {
        let source = format!("{BASE}{ARCHIVE}\nlink = '/archive'\n");
        let mut files = app(&source);
        files.insert("index.html".into(), "<a href='/archive'>History</a>".into());
        let proposal = rename_page(&files, "app.py", "archive", "history").unwrap();
        assert_eq!(proposal.files.len(), 1);
        assert_eq!(
            proposal.files["app.py"],
            source.replace("def archive(", "def history(")
        );
        assert_eq!(proposal.pages[1].route.as_deref(), Some("/archive"));
        assert!(page_references(&files, "app.py", "archive")
            .unwrap()
            .is_empty());
    }

    #[test]
    fn identifiers_use_python_normalization_but_keep_exact_utf8_locations() {
        let mut files = app(&format!("{BASE}{ARCHIVE}\nprint(Key)\n"));
        assert!(rename_page(&files, "app.py", "archive", "Key").is_err());
        assert!(duplicate_page(&files, "app.py", "archive", "Key", "/copy").is_err());
        let client = "# Café 📦\r\nfrom app import ａrchive as view\r\napp.archive()\r\ngetattr(app, 'archive')";
        files.insert("client.py".into(), client.into());
        let uses = page_references(&files, "app.py", "archive").unwrap();
        let actual = uses
            .iter()
            .map(|r| {
                assert_eq!(r.path, "client.py");
                (r.line, r.kind, &client[r.span.start..r.span.end])
            })
            .collect::<Vec<_>>();
        assert_eq!(
            actual,
            [
                (2, "identifier", "ａrchive"),
                (3, "identifier", "archive"),
                (4, "literal", "'archive'")
            ]
        );
        let errors = rename_page(&files, "app.py", "archive", "history").unwrap_err();
        assert!(errors[0].contains("client.py:2"));
    }

    #[test]
    fn dynamic_lookups_and_exports_block_rename() {
        for (code, kind) in [
            ("getattr(app, selected)", "dynamic"),
            ("from app import *", "wildcard"),
            ("app.__dict__[field]", "dynamic"),
            ("run = archive", "identifier"),
            ("__all__ = ['archive']", "literal"),
        ] {
            let mut files = app(&format!("{BASE}{ARCHIVE}"));
            files.insert("user.py".into(), code.into());
            let uses = page_references(&files, "app.py", "archive").unwrap();
            assert_eq!(uses[0].kind, kind);
            assert!(rename_page(&files, "app.py", "archive", "history").is_err());
            assert!(remove_page(&files, "app.py", "archive").is_err());
        }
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
