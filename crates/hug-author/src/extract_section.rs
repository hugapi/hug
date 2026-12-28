//! Extract a literal display group without registering a new action.
use crate::{
    change_route::select,
    connect::check_controls,
    identifier,
    manage::references,
    move_component::reindent,
    remove::{check_lines, same},
    Proposal, Target, Workspace,
};
use hug_source::{section_catalog, LayoutNode};
use ruff_python_ast::Stmt;
use ruff_text_size::Ranged;
use std::path::Path;

const GROUP: &str =
    "Select a nested, unkeyed row or column of literal headings, text, links or images.";
const VERIFY: &str =
    "Cannot verify the new helper and its single use. Check the layout and module exports.";

/// Move a display group on a public page into one new same-module function.
/// A zero-based child path selects the group. Guarded pages require private
/// helpers, which the public section catalog does not yet support.
pub fn extract_section(
    files: &Workspace,
    path: &str,
    page: &str,
    node: &[usize],
    name: &str,
    actor: Option<&Target>,
) -> Result<Proposal, Vec<String>> {
    propose(files, path, page, node, name, actor).map_err(|error| vec![error])
}

fn display(node: &LayoutNode) -> bool {
    match node.kind.as_str() {
        "row" | "column" => {
            node.properties.is_empty()
                && !node.children.is_empty()
                && node.children.iter().all(display)
        }
        "link" | "image" => true,
        "heading" | "text" => node.properties.contains_key("text"),
        _ => false,
    }
}

fn propose(
    files: &Workspace,
    path: &str,
    page: &str,
    node: &[usize],
    name: &str,
    actor: Option<&Target>,
) -> Result<Proposal, String> {
    let selected = select(files, path, page)?;
    if actor.is_some() || selected.route.provider_declared != Some(false) {
        return Err(
            "Extract only from a public page. A public helper could reveal protected content."
                .into(),
        );
    }
    let source = selected.source;
    check_lines(source)?;
    check_controls(&selected.root)?;
    if !identifier(name)
        || name == "hug"
        || !references::scan(path, source, name, false, None)?.is_empty()
    {
        return Err("Choose an unused public Python name for the section.".into());
    }
    let mut expected = selected.root;
    let group = node
        .iter()
        .try_fold(&mut expected, |parent, &i| parent.children.get_mut(i))
        .filter(|n| !node.is_empty() && matches!(n.kind.as_str(), "row" | "column") && display(n))
        .ok_or(GROUP)?;
    let span = group.span;
    let body = reindent(source, span, "    ");
    // Insert after the complete page declaration, including trailing comments
    // and any enclosing parentheses that fall outside the return expression.
    let parsed = ruff_python_parser::parse_module(source).map_err(|_| VERIFY)?;
    let end = parsed
        .syntax()
        .body
        .iter()
        .find_map(|stmt| match stmt {
            Stmt::FunctionDef(f) if f.name.as_str() == page => Some(f.end().to_usize()),
            _ => None,
        })
        .ok_or(VERIFY)?;
    let at = source[end..]
        .find(['\r', '\n'])
        .map_or(source.len(), |n| end + n);
    let nl = if source.contains("\r\n") {
        "\r\n"
    } else {
        "\n"
    };
    let mut updated = source.to_owned();
    updated.insert_str(
        at,
        &format!("{nl}{nl}{nl}def {name}():{nl}    return {body}"),
    );
    let call = format!("{name}()");
    updated.replace_range(span.start..span.end, &call);

    let catalog = section_catalog(Path::new(path), &updated, files)?;
    let section = catalog
        .sections
        .iter()
        .find(|s| s.name == name)
        .ok_or(VERIFY)?;
    let [usage] = section.uses.as_slice() else {
        return Err(VERIFY.into());
    };
    let revised = catalog
        .pages
        .iter()
        .find(|p| p.name == page && p.route_span.is_some())
        .ok_or(VERIFY)?;
    let placed = node
        .iter()
        .try_fold(&revised.root, |parent, &i| parent.children.get(i))
        .ok_or(VERIFY)?;
    if !same(group, &section.root, None)
        || usage.page != page
        || usage.path != node
        || usage.call != placed.span
        || usage.call.start != span.start
        || updated.get(usage.call.start..usage.call.end) != Some(call.as_str())
        || revised.route.as_ref() != Some(&selected.route.path)
    {
        return Err(VERIFY.into());
    }
    *group = placed.clone();
    if !same(&expected, &revised.root, None) {
        return Err(VERIFY.into());
    }
    let mut review = vec![format!(
        "Replace the display group at {page}{node:?} with {call}. \
             The new helper is discoverable by its public name. \
             Check that its contents may be shared. No route is added."
    )];
    crate::links::review_display(files, path, &section.root, &mut review)?;
    Ok(Proposal {
        files: Workspace::from([(path.into(), updated)]),
        pages: catalog.pages,
        review,
    })
}
