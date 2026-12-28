//! Edit one explicitly selected helper call without inlining or changing its definition.
use crate::{
    change_route::{select, Selected},
    connect::check_controls,
    identifier,
    move_component::layer,
    page::{guarded, insert},
    quoted,
    remove::{check_lines, placement, same},
    Proposal, Target, Workspace,
};
use hug_source::{control_section_catalog, ActorControl, PageLayout, Section};
use std::{collections::BTreeMap, path::Path};

const GAP: &str = "Choose a gap in a nonempty literal row or column.";
const HELPER: &str = "Choose a public display helper in this file.";
const ARGUMENTS: &str = "Supply one literal text value per declared section parameter.";
const ARGUMENT: &str = "Choose a named text argument on one existing section call.";
const VERIFY: &str = "Cannot confirm the requested section and the surviving page controls.";

/// Insert one same-file display call at a zero-based child gap.
pub fn insert_section(
    files: &Workspace,
    path: &str,
    page: &str,
    parent: &[usize],
    index: usize,
    section: &str,
    actor: Option<&Target>,
) -> Result<Proposal, Vec<String>> {
    insert_section_with_args(
        files,
        path,
        page,
        parent,
        index,
        section,
        &BTreeMap::new(),
        actor,
    )
}

/// Supply every keyword explicitly. Render in the declaration's order,
/// independent of the order of the caller's map.
#[allow(clippy::too_many_arguments)]
pub fn insert_section_with_args(
    files: &Workspace,
    path: &str,
    page: &str,
    parent: &[usize],
    index: usize,
    section: &str,
    arguments: &BTreeMap<String, String>,
    actor: Option<&Target>,
) -> Result<Proposal, Vec<String>> {
    Edit {
        kind: Kind::Display,
        files,
        path,
        page,
        actor,
    }
    .propose((parent, index), section, arguments)
    .map_err(|error| vec![error])
}

/// Replace one string literal at a zero-based child path within the page.
pub fn set_section_argument(
    files: &Workspace,
    path: &str,
    page: &str,
    child_path: &[usize],
    parameter: &str,
    value: &str,
    actor: Option<&Target>,
) -> Result<Proposal, Vec<String>> {
    Edit {
        kind: Kind::Display,
        files,
        path,
        page,
        actor,
    }
    .replace(child_path, parameter, value)
    .map_err(|error| vec![error])
}

#[derive(Clone, Copy)]
enum Kind {
    Display,
    Table,
    Form,
}

impl Kind {
    fn node(self) -> &'static str {
        match self {
            Self::Display => "section",
            Self::Table => "table_section",
            Self::Form => "form_section",
        }
    }
}

/// Add a reviewed, keyed read to one page. The helper owns the reader and columns.
#[allow(clippy::too_many_arguments)]
pub fn insert_table_section(
    files: &Workspace,
    path: &str,
    page: &str,
    parent: &[usize],
    index: usize,
    section: &str,
    arguments: &BTreeMap<String, String>,
    actor: Option<&Target>,
) -> Result<Proposal, Vec<String>> {
    Edit {
        kind: Kind::Table,
        files,
        path,
        page,
        actor,
    }
    .propose((parent, index), section, arguments)
    .map_err(|error| vec![error])
}

/// Change only a title argument at a single verified read placement.
pub fn set_table_section_argument(
    files: &Workspace,
    path: &str,
    page: &str,
    child_path: &[usize],
    parameter: &str,
    value: &str,
    actor: Option<&Target>,
) -> Result<Proposal, Vec<String>> {
    Edit {
        kind: Kind::Table,
        files,
        path,
        page,
        actor,
    }
    .replace(child_path, parameter, value)
    .map_err(|error| vec![error])
}

/// Add a reviewed, keyed submission to one page. The helper owns the writer and success behavior.
#[allow(clippy::too_many_arguments)]
pub fn insert_form_section(
    files: &Workspace,
    path: &str,
    page: &str,
    parent: &[usize],
    index: usize,
    section: &str,
    arguments: &BTreeMap<String, String>,
    actor: Option<&Target>,
) -> Result<Proposal, Vec<String>> {
    Edit {
        kind: Kind::Form,
        files,
        path,
        page,
        actor,
    }
    .propose((parent, index), section, arguments)
    .map_err(|error| vec![error])
}

/// Change only a title argument at a single verified form placement.
pub fn set_form_section_argument(
    files: &Workspace,
    path: &str,
    page: &str,
    child_path: &[usize],
    parameter: &str,
    value: &str,
    actor: Option<&Target>,
) -> Result<Proposal, Vec<String>> {
    Edit {
        kind: Kind::Form,
        files,
        path,
        page,
        actor,
    }
    .replace(child_path, parameter, value)
    .map_err(|error| vec![error])
}

struct Inspection {
    pages: Vec<PageLayout>,
    index: usize,
    helper: Section,
    control: Option<ActorControl>,
}

impl Inspection {
    fn review(&self, actor: Option<&Target>, location: &[usize]) -> Result<String, String> {
        let Some(control) = &self.control else {
            return Ok("The page calls the helper on each render. Check that everyone admitted to this page may see its contents. The helper gets no account or submitted data.".into());
        };
        let node = control
            .node
            .iter()
            .try_fold(&self.helper.root, |node, &index| node.children.get(index))
            .ok_or(VERIFY)?;
        let mut parent = &self.pages[self.index].root;
        let mut keys = Vec::new();
        for &index in location {
            if let Some(key) = parent.properties.get("key") {
                keys.push(key.value.as_str());
            }
            parent = parent.children.get(index).ok_or(VERIFY)?;
        }
        keys.push(node.properties.get("key").ok_or(VERIFY)?.value.as_str());
        let key = keys.join(".");
        if control.kind == "form" {
            let access = match actor {
                Some(provider) => format!(
                    "Keep {} in {}. The writer {} _actor.",
                    provider.name,
                    provider.path,
                    if control.receives_actor {
                        "receives"
                    } else {
                        "does not receive"
                    }
                ),
                None => "Everyone who can open this page can submit this form.".into(),
            };
            let fields = serde_json::to_string(&node.fields).map_err(|_| VERIFY)?;
            let property = |k: &str| node.properties.get(k).map_or("none", |p| p.value.as_str());
            return Ok(format!("Submit {fields} to {} in {} at key {key}. {access} Check permission and side effects in the writer. On success clear {} and focus {}.",control.target,control.path,property("clear_on_success"),property("focus_on_success")));
        }
        let table = node;
        let reader = control;
        let columns = serde_json::to_string(&table.fields).map_err(|_| VERIFY)?;
        let access = match (actor, reader.receives_actor) {
            (Some(provider), true) => format!("The page calls {} in {} and passes _actor to the reader.", provider.name, provider.path),
            (Some(provider), false) => format!("The page retains {} in {}. The reader receives no account.", provider.name, provider.path),
            _ => "Everyone who can open this page can read the table. The reader receives no account.".into(),
        };
        let mut filters = Vec::new();
        for field in table.selected_filters() {
            let value = field
                .default_choice
                .and_then(|i| field.choices.get(i))
                .ok_or(VERIFY)?;
            filters.push(format!(
                "{} = {}",
                field.name,
                serde_json::to_string(value).map_err(|_| VERIFY)?
            ));
        }
        let defaults = if filters.is_empty() {
            "none".into()
        } else {
            filters.join(", ")
        };
        Ok(format!(
            "Read {} in {} at key {key} on page load and refresh. Show columns {columns}. Default filters are {defaults}. {access} Check access on each read.",
            reader.target, reader.path,
        ))
    }
}

fn selected_page<'a>(
    files: &'a Workspace,
    path: &str,
    page: &str,
    actor: Option<&Target>,
) -> Result<Selected<'a>, String> {
    let selected = select(files, path, page)?;
    if selected.route.provider_declared != Some(actor.is_some()) {
        return Err("Match the page's existing provider before editing a section call.".into());
    }
    check_lines(selected.source)?;
    Ok(selected)
}

fn literal(value: &str) -> Result<String, String> {
    if value.len() > 64 * 1024 || value.contains('\0') {
        return Err("Choose up to 64 KiB of display text without NUL characters.".into());
    }
    Ok(quoted(value))
}

fn check_heading(helper: &Section, name: &str, value: &str) -> Result<(), String> {
    if value.trim().is_empty() && helper.is_heading_parameter(name) {
        return Err(format!(
            "Supply nonblank text for {name}. The section uses it in a heading."
        ));
    }
    Ok(())
}

#[derive(Clone, Copy)]
struct Edit<'a> {
    kind: Kind,
    files: &'a Workspace,
    path: &'a str,
    page: &'a str,
    actor: Option<&'a Target>,
}

impl Edit<'_> {
    fn resolve(
        self,
        pages: &mut [PageLayout],
        protected: Vec<hug_source::ActorPageLayout>,
    ) -> Result<usize, String> {
        let index = pages
            .iter()
            .position(|p| p.name == self.page && p.route_span.is_some())
            .ok_or(VERIFY)?;
        if let Some(actor) = self.actor {
            let verified = protected.into_iter().find(|p| p.layout.name == self.page);
            pages[index] = guarded(verified, actor)?;
        }
        Ok(index)
    }

    // Resolve the selected guard twice, including on the new source. Keep other
    // guarded pages opaque. The caller chooses whether a new read is permitted.
    fn inspect(
        self,
        source: &str,
        section: &str,
        edit: Option<(&str, &str)>,
    ) -> Result<Inspection, String> {
        let Self {
            kind,
            files,
            path,
            actor,
            ..
        } = self;
        let catalog = control_section_catalog(Path::new(path), source, files)?;
        let mut pages = catalog.pages;
        let guarded = catalog.guarded;
        let (helper, control) = match kind {
            Kind::Display => (
                catalog
                    .sections
                    .into_iter()
                    .find(|s| s.name == section)
                    .ok_or(HELPER)?,
                None,
            ),
            Kind::Table => {
                let table = catalog
                    .tables
                    .into_iter()
                    .find(|s| s.section.name == section)
                    .ok_or("Choose a verified helper with one keyed table and explicit columns.")?;
                (table.section, Some(table.reader))
            }
            Kind::Form => {
                let form = catalog
                    .forms
                    .into_iter()
                    .find(|s| s.section.name == section)
                    .ok_or("Choose a verified helper with one keyed form.")?;
                let writer = &form.writer;
                let module = if writer.path == path {
                    source
                } else {
                    files.get(&writer.path).ok_or(VERIFY)?.as_str()
                };
                let symbol = hug_source::symbols_from_text(Path::new(&writer.path), module)?
                    .into_iter()
                    .find(|s| s.name == writer.target)
                    .ok_or(VERIFY)?;
                if crate::target::Index::read(module)?.validate(
                    module,
                    &symbol,
                    crate::target::Role::Form(actor.is_some()),
                )? != writer.receives_actor
                {
                    return Err(VERIFY.into());
                }
                (form.section, Some(form.writer))
            }
        };
        if control.as_ref().is_some_and(|c| c.receives_actor) && actor.is_none() {
            return Err("This control needs a page with a verified account provider.".into());
        }
        // An invalid heading makes the whole call opaque. Use the definition
        // to identify the offending field before checking the revised layout.
        if let Some((name, value)) = edit {
            check_heading(&helper, name, value)?;
        }

        let index = self.resolve(&mut pages, guarded)?;
        check_controls(&pages[index].root)?;
        Ok(Inspection {
            pages,
            index,
            helper,
            control,
        })
    }

    fn propose(
        self,
        (parent, index): (&[usize], usize),
        section: &str,
        arguments: &BTreeMap<String, String>,
    ) -> Result<Proposal, String> {
        let Self {
            kind,
            files,
            path,
            page,
            actor,
        } = self;
        if !identifier(section) {
            return Err(HELPER.into());
        }
        let selected = selected_page(files, path, page, actor)?;
        let source = selected.source;
        let Inspection {
            pages: before,
            index: original,
            helper,
            ..
        } = self.inspect(source, section, None)?;
        let root = &before[original].root;
        let (group, _) = insert::destination(root, parent)?;
        let count = group.children.len();
        if !matches!(group.kind.as_str(), "row" | "column") || count == 0 || index > count {
            return Err(GAP.into());
        }
        let anchor = placement(&group.children[index.min(count - 1)]);
        if arguments.len() != helper.parameters.len() {
            return Err(ARGUMENTS.into());
        }
        let mut fields = Vec::new();
        for name in &helper.parameters {
            if !identifier(name) {
                return Err(ARGUMENTS.into());
            }
            let value = arguments.get(name).ok_or(ARGUMENTS)?;
            let encoded = literal(value)?;
            check_heading(&helper, name, value)?;
            fields.push(format!("{name}={encoded}"));
        }
        let call = format!("{section}({})", fields.join(", "));
        let nl = if source.contains("\r\n") {
            "\r\n"
        } else {
            "\n"
        };
        let (at, addition) = insert::placement(source, anchor, index == count, &call, nl)?;
        let args = group.arguments.ok_or(GAP)?;
        if at <= args.start || at >= args.end || !source.is_char_boundary(at) {
            return Err(GAP.into());
        }
        let mut updated = source.to_owned();
        updated.insert_str(at, &addition);
        let checked = self.inspect(&updated, section, None)?;
        let mut location = parent.to_vec();
        location.push(index);
        let effect = checked.review(actor, &location)?;
        let Inspection {
            pages,
            index: revised,
            helper: after,
            ..
        } = checked;
        let layout = &pages[revised];
        let (changed, _) = insert::destination(&layout.root, parent)?;
        let inserted = changed.children.get(index).ok_or(VERIFY)?;
        if layout.route.as_ref() != Some(&selected.route.path)
            || changed.children.len() != count + 1
            || inserted.kind != kind.node()
            || inserted.span.start < at
            || inserted.span.end > at + addition.len()
            || updated.get(inserted.span.start..inserted.span.end) != Some(call.as_str())
            || after.uses.len() != helper.uses.len() + 1
            || !after.uses.iter().any(|u| {
                u.page == page
                    && u.path == location
                    && u.call == inserted.span
                    && u.arguments.len() == arguments.len()
                    && u.arguments
                        .iter()
                        .all(|(key, property)| arguments.get(key) == Some(&property.value))
            })
            || !same(root, &layout.root, Some(inserted.span))
        {
            return Err(VERIFY.into());
        }
        let mut review = vec![
            format!("Place {section} at layer {} on {page}. Review the shared helper at {path} line {}.", layer(&location), after.line),
            effect,
        ];
        crate::links::review_display(files, path, &after.root, &mut review)?;
        Ok(Proposal {
            files: Workspace::from([(path.into(), updated)]),
            pages,
            review,
        })
    }

    fn replace(
        self,
        child_path: &[usize],
        parameter: &str,
        value: &str,
    ) -> Result<Proposal, String> {
        let Self {
            kind,
            files,
            path,
            page,
            actor,
        } = self;
        if !identifier(parameter) {
            return Err(ARGUMENT.into());
        }
        let literal = literal(value)?;
        let selected = selected_page(files, path, page, actor)?;
        let mut catalog = control_section_catalog(Path::new(path), selected.source, files)?;
        let index = self.resolve(&mut catalog.pages, catalog.guarded)?;
        let mut expected = catalog.pages.swap_remove(index).root;
        check_controls(&expected)?;
        let node = child_path
            .iter()
            .try_fold(&mut expected, |parent, &i| parent.children.get_mut(i))
            .ok_or(ARGUMENT)?;
        if node.kind != kind.node() {
            return Err(ARGUMENT.into());
        }
        let section = node
            .properties
            .get("section")
            .map(|p| p.value.clone())
            .filter(|name| identifier(name))
            .ok_or(HELPER)?;
        let argument = node
            .properties
            .get_mut(&format!("arg.{parameter}"))
            .ok_or(ARGUMENT)?;
        if argument.value == value {
            return Err("Choose different display text.".into());
        }
        let span = argument.span;
        let mut updated = selected.source.to_owned();
        updated.replace_range(span.start..span.end, &literal);
        argument.value = value.into();
        let checked = self.inspect(&updated, &section, Some((parameter, value)))?;
        let effect = checked
            .control
            .as_ref()
            .map(|_| checked.review(actor, child_path))
            .transpose()?;
        let Inspection {
            pages,
            index,
            helper,
            ..
        } = checked;
        let revised = &pages[index];
        let (call, _) = insert::destination(&revised.root, child_path)?;
        let edited = helper
            .uses
            .iter()
            .find(|u| u.page == page && u.path == child_path && u.call == call.span)
            .and_then(|u| u.arguments.get(parameter))
            .ok_or(VERIFY)?;
        if revised.route.as_ref() != Some(&selected.route.path)
            || edited.span.start != span.start
            || edited.span.end != span.start + literal.len()
            || edited.value != value
            || !same(&expected, &revised.root, None)
        {
            return Err(VERIFY.into());
        }
        let mut review = vec![format!("Change {parameter} only on the {section} call at layer {} on {page}. Check that everyone admitted to this page may see it.",layer(child_path))];
        review.extend(effect);
        crate::links::review_display(files, path, &helper.root, &mut review)?;
        Ok(Proposal {
            files: Workspace::from([(path.into(), updated)]),
            pages,
            review,
        })
    }
}
