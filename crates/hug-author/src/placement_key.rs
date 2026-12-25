//! Change one form or table identity, retaining the Python binding and links.
use crate::{
    change_route::select,
    connect::{append_keyword, check_controls},
    page::{guarded, project},
    quoted,
    remove::{check_lines, same},
    Proposal, Target, Workspace,
};
use hug_source::LayoutProperty;

/// Select a placement by zero-based child indices. An empty path selects the root.
pub fn set_component_key(
    files: &Workspace,
    path: &str,
    page: &str,
    node: &[usize],
    key: &str,
    actor: Option<&Target>,
) -> Result<Proposal, Vec<String>> {
    propose(files, path, page, node, key, actor).map_err(|message| vec![message])
}

fn propose(
    files: &Workspace,
    path: &str,
    page: &str,
    node: &[usize],
    key: &str,
    actor: Option<&Target>,
) -> Result<Proposal, String> {
    if key.is_empty()
        || !key
            .bytes()
            .all(|c| c.is_ascii_alphanumeric() || matches!(c, b'_' | b'-'))
    {
        return Err("Choose a key using ASCII letters, digits, underscores or hyphens.".into());
    }
    let selected = select(files, path, page)?;
    let source = selected.source;
    check_lines(source)?;
    let mut expected = match actor {
        Some(target) => guarded(files, path, source, page, target)?.root,
        None => selected.root,
    };
    check_controls(&expected)?;

    const CHOOSE: &str = "Select an existing form or table.";
    let mut prefix = String::new();
    let mut control = &mut expected;
    for &index in node {
        if let Some(parent) = control.properties.get("key") {
            prefix.push_str(&parent.value);
            prefix.push('.');
        }
        control = control.children.get_mut(index).ok_or(CHOOSE)?;
    }
    let kind = control.kind.as_str();
    if !matches!(kind, "form" | "table") {
        return Err(CHOOSE.into());
    }
    let current = control.properties.get("key");
    let old = current
        .map(|p| p.value.as_str())
        .or(control.target.as_deref())
        .ok_or(CHOOSE)?;
    let mut updated = source.to_owned();
    if let Some(property) = current {
        if old == key {
            return Err("This placement already declares that key.".into());
        }
        updated.replace_range(property.span.start..property.span.end, &quoted(key));
    } else {
        let range = control.span.start..control.span.end;
        let call = &source[range.clone()];
        let parsed = ruff_python_parser::parse_expression(call).map_err(|_| CHOOSE)?;
        updated.replace_range(
            range,
            &append_keyword(call, parsed.tokens(), &format!("key={}", quoted(key)))?,
        );
    }
    let mut review = vec![if old == key {
        format!("Pin the current {kind} identity {prefix}{key} at {page}{node:?}.")
    } else {
        format!("Change the {kind} identity at {page}{node:?} from {prefix}{old} to {prefix}{key}.")
    }];
    if old != key {
        review.push(if kind == "table" {
            format!("Review pagination links. Old cursor.{prefix}{old} URLs can fail. Open the page without that cursor before using cursor.{prefix}{key}.")
        } else {
            "Reload open forms before submitting. Pending session feedback uses the old key and does not transfer.".into()
        });
    }
    review.push("Review references outside this page. Handler bindings, success events and access rules stay unchanged.".into());

    // Only property values participate in same(). Return fresh spans from project().
    control.properties.insert(
        "key".into(),
        LayoutProperty {
            span: control.span,
            value: key.into(),
        },
    );
    check_controls(&expected)?;
    let pages = project(files, path, &updated, page, actor)?;
    let after = pages
        .iter()
        .find(|p| p.name == page && p.route_span.is_some())
        .ok_or("Cannot verify the updated page.")?;
    if after.route.as_ref() != Some(&selected.route.path) || !same(&expected, &after.root, None) {
        return Err("Cannot verify that only the selected placement key changed.".into());
    }
    Ok(Proposal {
        files: Workspace::from([(path.into(), updated)]),
        pages,
        review,
    })
}
