//! Review a stale success target on one shared form, including every caller.
use crate::{
    identifier,
    remove::check_lines,
    section_text::{audience, references, source_for_review},
    target::{Index, Role},
    Proposal, Workspace,
};
use hug_source::{control_section_catalog, symbols_from_text};
use ruff_python_ast::{Expr, Stmt};
use ruff_text_size::Ranged;
use std::path::Path;

const SHAPE: &str = "Choose a shared heading and one keyed form with literal success settings.";
const FIELD: &str =
    "Choose a missing clear or focus name and an existing public input on that same writer.";

/// Propose edits to the helper only. Both names are an explicit user selection.
/// The caller must review every affected page and recheck the workspace before saving.
pub fn repair_form_section(
    files: &Workspace,
    path: &str,
    section: &str,
    old: &str,
    new: &str,
) -> Result<Proposal, Vec<String>> {
    repair(files, path, section, old, new).map_err(|message| vec![message])
}

// A stale name can make the helper opaque. Locate literal tokens first, then
// require the entire edited helper and its calls to pass ordinary inspection.
fn candidate(source: &str, section: &str, old: &str, new: &str) -> Result<(String, usize), String> {
    let parsed = ruff_python_parser::parse_module(source).map_err(|_| SHAPE)?;
    let function = parsed
        .syntax()
        .body
        .iter()
        .find_map(|stmt| match stmt {
            Stmt::FunctionDef(f) if f.name.as_str() == section => Some(f),
            _ => None,
        })
        .ok_or(SHAPE)?;
    let Some(Stmt::Return(ret)) = function.body.last() else {
        return Err(SHAPE.into());
    };
    let Some(Expr::Call(group)) = ret.value.as_deref() else {
        return Err(SHAPE.into());
    };
    let [_, Expr::Call(form)] = group.arguments.args.as_slice() else {
        return Err(SHAPE.into());
    };
    let mut edits = Vec::new();
    for keyword in &form.arguments.keywords {
        let items = match (keyword.arg.as_deref(), &keyword.value) {
            (Some("clear_on_success"), Expr::List(list)) => list.elts.as_slice(),
            (Some("clear_on_success"), Expr::Tuple(tuple)) => tuple.elts.as_slice(),
            (Some("focus_on_success"), value) => std::slice::from_ref(value),
            _ => continue,
        };
        for item in items {
            let Expr::StringLiteral(text) = item else {
                return Err(SHAPE.into());
            };
            if text.value.to_str() != old {
                continue;
            }
            let token = &source[item.range()];
            if edits.len() >= 2
                || !token.starts_with(['\'', '"'])
                || token.get(1..token.len() - 1) != Some(old)
            {
                return Err("Choose a single unescaped field name per success option.".into());
            }
            edits.push(item.start().to_usize() + 1..item.end().to_usize() - 1);
        }
    }
    if edits.is_empty() {
        return Err(FIELD.into());
    }
    let mut updated = source.to_owned();
    for edit in edits.into_iter().rev() {
        updated.replace_range(edit, new);
    }
    Ok((updated, form.start().to_usize()))
}

fn repair(
    files: &Workspace,
    path: &str,
    section: &str,
    old: &str,
    new: &str,
) -> Result<Proposal, String> {
    if !path.ends_with(".py")
        || !identifier(section)
        || !identifier(old)
        || !identifier(new)
        || old == new
    {
        return Err(FIELD.into());
    }
    let source = source_for_review(files, path)?;
    check_lines(source)?;
    let (updated, start) = candidate(source, section, old, new)?;
    // Keep shadowing evidence such as native modules without copying assets.
    let mut revised = Workspace::new();
    for (file, text) in files {
        if file != path {
            let value = if file.ends_with(".py") {
                text.clone()
            } else {
                String::new()
            };
            revised.insert(file.clone(), value);
        }
    }
    revised.insert(path.into(), updated);
    let updated = source_for_review(&revised, path)?;
    let catalog = control_section_catalog(Path::new(path), updated, &revised)?;
    let helper = catalog
        .forms
        .into_iter()
        .find(|f| f.section.name == section)
        .ok_or(SHAPE)?;
    let writer = helper.writer;
    let audience = audience(helper.section, catalog.pages, catalog.guarded)?;
    let node = writer
        .node
        .iter()
        .try_fold(&audience.helper.root, |n, &i| n.children.get(i))
        .ok_or(SHAPE)?;
    if node.span.start != start
        || !node.accepts_success_field(new)
        || node.fields.iter().any(|field| field == old)
    {
        return Err(FIELD.into());
    }
    let module = revised.get(&writer.path).ok_or(SHAPE)?;
    let symbol = symbols_from_text(Path::new(&writer.path), module)?
        .into_iter()
        .find(|symbol| symbol.name == writer.target)
        .ok_or(SHAPE)?;
    let protected = audience.providers.len() == audience.pages.len();
    if Index::read(module)?.validate(module, &symbol, Role::Form(protected))?
        != writer.receives_actor
    {
        return Err("Verify the writer and account requirements on every calling page.".into());
    }
    let key = &node.properties.get("key").ok_or(SHAPE)?.value;
    let mut review = references(&revised, path, &audience, Some(key))?;
    let property = |name: &str| {
        node.properties
            .get(name)
            .map_or("none", |p| p.value.as_str())
    };
    review.push(format!(
        "Review every placement before saving {section} in {path}. Replace {old} with {new} only in success settings. Submit {} to {} in {}. The writer {} _actor. On success clear {} and focus {}. Check permissions and side effects in Python.",
        node.fields.join(", "), writer.target, writer.path,
        if writer.receives_actor { "receives" } else { "does not receive" },
        property("clear_on_success"), property("focus_on_success")
    ));
    Ok(Proposal {
        files: Workspace::from([(path.into(), revised.remove(path).ok_or(SHAPE)?)]),
        pages: audience.pages,
        review,
    })
}
