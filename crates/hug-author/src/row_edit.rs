//! Source-only correction links. Keep the table, reader, writer and provider intact.
use crate::{
    change_route::select,
    connect::{check_controls, set_keyword},
    page::{guarded, project},
    quoted, Proposal, Target, Workspace,
};
use hug_source::{LayoutNode, RowEdit};

pub fn set_row_edit(
    files: &Workspace,
    path: &str,
    page: &str,
    table: &[usize],
    edit: Option<&RowEdit>,
    actor: Option<&Target>,
) -> Result<Proposal, Vec<String>> {
    propose(files, path, page, table, edit, actor).map_err(|e| vec![e])
}

fn target<'a>(
    root: &'a LayoutNode,
    index: &[usize],
    edit: Option<&RowEdit>,
) -> Result<&'a LayoutNode, String> {
    check_controls(root)?;
    let table = index
        .iter()
        .try_fold(root, |node, &i| node.children.get(i))
        .filter(|n| n.kind == "table" && !n.fields.is_empty())
        .ok_or("Choose a table with explicit public columns.")?;
    if let Some(edit) = edit {
        let mut todo = vec![root];
        while let Some(node) = todo.pop() {
            if edit.matches(node, table) {
                return Ok(table);
            }
            todo.extend(&node.children);
        }
        return Err("Choose a named form and map every scalar input exactly once to a displayed column. Use matching identity and revision names.".into());
    }
    Ok(table)
}

fn expression(edit: &RowEdit) -> String {
    let fields = edit
        .fields
        .iter()
        .map(|(a, b)| format!("{}: {}", quoted(a), quoted(b)))
        .collect::<Vec<_>>()
        .join(", ");
    format!(
        "{}.from_row(identity={}, revision={}, fields={{{fields}}})",
        edit.form,
        quoted(&edit.identity),
        quoted(&edit.revision)
    )
}
fn propose(
    files: &Workspace,
    path: &str,
    page: &str,
    table: &[usize],
    edit: Option<&RowEdit>,
    actor: Option<&Target>,
) -> Result<Proposal, String> {
    let selected = select(files, path, page)?;
    let root = match actor {
        Some(a) => guarded(selected.guarded, a)?.root,
        None => selected.root,
    };
    let node = target(&root, table, edit)?;
    if node.row_edit.as_ref() == edit {
        return Err("Choose a different row correction mapping.".into());
    }
    let span = node.span.start..node.span.end;
    let mut updated = selected.source.to_owned();
    let new = set_keyword(
        &updated[span.clone()],
        "edit",
        edit.map(expression).as_deref(),
    )?;
    updated.replace_range(span, &new);
    let pages = project(files, path, &updated, page, actor)?;
    let checked = pages
        .iter()
        .find(|p| {
            p.name == page
                && p.route.as_ref() == Some(&selected.route.path)
                && p.route_span.is_some()
        })
        .ok_or("Cannot verify the original page and route.")?;
    let after = target(&checked.root, table, edit)?;
    if after.row_edit.as_ref() != edit
        || after.fields != node.fields
        || after.target != node.target
        || after.binding != node.binding
    {
        return Err("Cannot verify the selected correction after editing.".into());
    }
    let mut review=vec![match edit{
        None=>format!("Disconnect row corrections on {page}. The form remains available."),
        Some(row)=>format!("Prefill {} on {page} from displayed rows. Recheck {} and {} and authorize the correction in the writer.",row.form,row.identity,row.revision),
    }];
    if let Some(a) = actor {
        review.push(format!("Keep access through {} in {}.", a.name, a.path));
    }
    review.push(
        "Selecting a row does not submit the form. Refresh connections are unchanged.".into(),
    );
    Ok(Proposal {
        files: Workspace::from([(path.into(), updated)]),
        pages,
        review,
    })
}
