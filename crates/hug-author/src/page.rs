//! Plan a new local entry point using only the caller's selected sources.
use crate::target::Role;
use crate::{entry, identifier, quoted, routes};
use hug_source::{LayoutNode, PageLayout, Symbol};
use serde::{Deserialize, Serialize};
use std::{
    collections::{BTreeMap, BTreeSet},
    path::Path,
};

mod library;
pub use library::{
    check_library_binding, check_library_inputs, insert_inspected_library, insert_library,
    plan_inspected_library, plan_library, LibraryForm,
};
pub type Workspace = BTreeMap<String, String>;

#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Target {
    pub path: String,
    pub name: String,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum Component {
    Row {
        children: Vec<Component>,
    },
    Column {
        children: Vec<Component>,
    },
    Heading {
        text: String,
        level: u8,
    },
    Text {
        text: String,
    },
    Link {
        label: String,
        path: String,
    },
    Image {
        path: String,
        alt: String,
    },
    Form {
        target: Target,
        binding: String,
        button: Option<String>,
        clear_on_success: Vec<String>,
        focus_on_success: Option<String>,
    },
    Table {
        target: Target,
        columns: Vec<String>,
        page_size: u8,
        refresh_on: Option<String>,
        refresh_every: Option<u32>,
    },
}

#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum Intent {
    CreatePage {
        path: String,
        name: String,
        route: String,
        root: Component,
    },
}

#[derive(Debug, Serialize)]
pub struct Proposal {
    pub files: Workspace,
    pub pages: Vec<PageLayout>,
    pub review: Vec<String>,
}

pub fn plan(files: &Workspace, intent: &Intent) -> Result<Proposal, Vec<String>> {
    build(files, intent, false, None)
}

/// Explicitly extend an existing entry module. Never fall back to file creation.
pub fn attach_page(files: &Workspace, intent: &Intent) -> Result<Proposal, Vec<String>> {
    build(files, intent, true, None)
}

/// Register a new page with an explicitly selected request provider.
pub fn plan_with_actor(
    files: &Workspace,
    intent: &Intent,
    actor: &Target,
) -> Result<Proposal, Vec<String>> {
    build(files, intent, false, Some(actor))
}

/// Extend an existing application without inheriting another page's provider.
pub fn attach_with_actor(
    files: &Workspace,
    intent: &Intent,
    actor: &Target,
) -> Result<Proposal, Vec<String>> {
    build(files, intent, true, Some(actor))
}

fn build(
    files: &Workspace,
    intent: &Intent,
    attach: bool,
    actor: Option<&Target>,
) -> Result<Proposal, Vec<String>> {
    let Intent::CreatePage {
        path,
        name,
        route,
        root,
    } = intent;
    create(files, path, name, route, root, attach, actor, None).map_err(|e| vec![e])
}

fn module(path: &str) -> Result<&str, String> {
    path.strip_suffix(".py")
        .filter(|m| identifier(m) && !m.eq_ignore_ascii_case("hug"))
        .ok_or_else(|| {
            "Choose a public sibling Python file such as app.py, excluding hug.py.".into()
        })
}

struct Module {
    symbols: BTreeMap<String, Symbol>,
    index: crate::target::Index,
}

struct Draft<'a> {
    files: &'a Workspace,
    library: Option<library::Binding>,
    guarded: bool,
    modules: BTreeMap<String, Module>,
    imports: BTreeMap<String, BTreeSet<String>>,
    names: BTreeSet<String>,
    bindings: BTreeMap<String, (Target, Vec<String>)>,
    events: BTreeSet<String>,
    readers: BTreeMap<(String, String), usize>,
    saved: BTreeMap<String, Role>,
    keys: BTreeSet<String>,
    review: Vec<String>,
    budget: usize,
    source_budget: usize,
}

#[allow(clippy::too_many_arguments)]
fn create(
    files: &Workspace,
    path: &str,
    name: &str,
    route: &str,
    root: &Component,
    attach: bool,
    actor: Option<&Target>,
    library: Option<library::Binding>,
) -> Result<Proposal, String> {
    let entry = module(path)?;
    let current = if attach {
        Some(
            files
                .get(path)
                .ok_or("Choose an existing application module.")?,
        )
    } else {
        None
    };
    if files.keys().any(|k| {
        ((!attach || k != path) && k.eq_ignore_ascii_case(path))
            || k.eq_ignore_ascii_case(&format!("{entry}/__init__.py"))
    }) {
        return Err("Choose a new module. The destination already exists.".into());
    }
    if files.keys().any(|key| {
        ["__init__.py", "hug.py", "hug/__init__.py"]
            .iter()
            .any(|p| key.eq_ignore_ascii_case(p))
    }) {
        return Err("Choose a standalone project without a package or local hug module.".into());
    }
    if !identifier(name) || name == "hug" {
        return Err("Give the page a distinct public Python name.".into());
    }
    let claims = match current {
        Some(source) => routes::inspect(path, source)?,
        None => vec![],
    };
    routes::check_page(route, &claims)?;
    let mut draft = Draft::new(
        files,
        name,
        actor,
        format!("Entry point {path} registers {name} for GET and POST {route}."),
    )?;
    draft.library = library;
    let body = draft.layout(root, 1)?;
    for event in &draft.events {
        if !draft.bindings.contains_key(event) {
            return Err(format!("Select a form on this page for {event}.success."));
        }
    }
    draft.imports.remove(entry);
    crate::origin::check(files, entry, &draft.imports)?;
    let text = entry::prepare(
        current.map_or("import hug\n", String::as_str),
        Some(name),
        std::mem::take(&mut draft.imports),
    )?;
    let text = draft.apply_library(text)?;
    let mut page = draft.definitions();
    page.push_str(&format!("    return {body}\n"));
    let newline = if text.contains("\r\n") { "\r\n" } else { "\n" };
    if newline == "\r\n" {
        page = page.replace('\n', newline);
    }
    let (guard, params) = match actor {
        Some(p) => (
            format!(r#", provide={{"_actor": {}}}"#, p.name),
            "*, _actor",
        ),
        None => (String::new(), ""),
    };
    let text = format!(
        "{text}{newline}{newline}@hug.page({}{guard}){newline}def {name}({params}):{newline}{page}",
        quoted(route)
    );
    let pages = project(files, path, &text, name, actor)?;
    let created = pages.iter().find(|p|p.name == name && p.route.as_deref() == Some(route))
        .ok_or("Cannot verify the new layout against its sources. Review public targets, field names and bindings.")?;
    crate::connect::check_controls(&created.root)?;
    crate::links::review(files, path, &created.root, &mut draft.review)?;
    let mut updated = routes::inspect(path, &text)?;
    let added = updated.pop().ok_or("Missing new registration.")?;
    if (actor.is_some() && added.provider_declared != Some(true))
        || added.name != name
        || added.path != route
        || updated.len() != claims.len()
        || updated.into_iter().zip(claims).any(|(mut after, before)| {
            after.line = before.line;
            after != before
        })
    {
        return Err("The proposed page would change existing registrations.".into());
    }
    if let Some(source) = current {
        crate::site::validate_edit(files, path, source, &text)?;
    }
    Ok(Proposal {
        files: BTreeMap::from([(path.into(), text)]),
        pages,
        review: draft.review,
    })
}

/// Only project the selected guarded page after confirming its exact provider.
/// Other guarded pages stay opaque, even within the same module.
pub(super) fn guarded(
    verified: Option<hug_source::ActorPageLayout>,
    actor: &Target,
) -> Result<PageLayout, String> {
    verified
        .filter(|p| p.actor.name == actor.name && p.actor.path == actor.path)
        .map(|p| p.layout)
        .ok_or_else(|| "Cannot verify the selected request provider in this application.".into())
}

pub(super) fn project(
    files: &Workspace,
    path: &str,
    text: &str,
    name: &str,
    actor: Option<&Target>,
) -> Result<Vec<PageLayout>, String> {
    let catalog = hug_source::section_catalog(Path::new(path), text, files)?;
    let mut pages = catalog.pages;
    if let Some(provider) = actor {
        let selected = pages
            .iter_mut()
            .find(|p| p.name == name)
            .ok_or("Missing guarded page.")?;
        *selected = guarded(
            catalog.guarded.into_iter().find(|p| p.layout.name == name),
            provider,
        )?;
    }
    Ok(pages)
}

pub(crate) fn names(values: &[String]) -> String {
    format!(
        "[{}]",
        values
            .iter()
            .map(|v| quoted(v))
            .collect::<Vec<_>>()
            .join(", ")
    )
}

pub(crate) mod insert;
pub use insert::insert_component;

impl<'a> Draft<'a> {
    fn new(
        files: &'a Workspace,
        name: &str,
        actor: Option<&Target>,
        summary: String,
    ) -> Result<Self, String> {
        let mut draft = Draft {
            guarded: actor.is_some(),
            library:None,
            files,
            modules: BTreeMap::new(),
            imports: BTreeMap::new(),
            names: BTreeSet::from(["hug".into(), name.into()]),
            bindings: BTreeMap::new(),
            events: BTreeSet::new(),
            readers: BTreeMap::new(),
            saved: BTreeMap::new(),
            keys: BTreeSet::new(),
            budget: 512,
            source_budget: 16 * 1024 * 1024,
            review: vec![
                summary,
                "Running imports Python modules. Review initialization, effects and private dependencies. Existing route permissions do not transfer.".into(),
            ],
        };
        if let Some(provider) = actor {
            draft.select(provider, Role::Provider)?;
            draft.review.push(format!("Bind _actor through {}.{} on this route. Verify it rejects unauthorized requests with PermissionError. Review each action and reader separately for access to data.",module(&provider.path)?,provider.name));
        } else {
            draft.review.push("No access provider is attached. Anyone reaching this page can use its controls. Review permissions before running.".into());
        }
        Ok(draft)
    }
    fn definitions(&mut self) -> String {
        let mut page = String::new();
        // A second placement requires explicit keys on *both* forms. Wait until
        // the whole tree is known so a single form keeps its default identity.
        let mut counts = BTreeMap::new();
        for (target, _) in self.bindings.values() {
            *counts.entry(target.name.clone()).or_insert(0) += 1;
        }
        for (binding, (target, mut args)) in std::mem::take(&mut self.bindings) {
            if counts[&target.name] > 1 || self.saved.contains_key(&target.name) {
                args.insert(1, format!("key={}", quoted(&binding)));
                self.review.push(format!(
                    "Form {binding} submits the shared action {} with its own feedback and success event.",
                    target.name
                ));
            }
            page.push_str(&format!("    {binding} = {}\n", call("form", args, "    ")));
        }
        page
    }

    fn select(&mut self, target: &Target, role: Role) -> Result<(), String> {
        let origin = module(&target.path)?;
        let name = &target.name;
        if !identifier(name)
            || self.saved.get(name).is_some_and(|prior| *prior != role)
            || !self.names.insert(name.clone())
        {
            return Err(
                "Choose distinct public names for functions, controls and the page.".into(),
            );
        }
        if let Some(binding) = self
            .library
            .as_mut()
            .filter(|b| b.path == target.path && b.action == target.name)
        {
            if !matches!(role, Role::Form(_)) {
                return Err("Only use this selected library function in a form.".into());
            }
            binding.used = true;
            return Ok(());
        }
        let source = self
            .files
            .get(&target.path)
            .ok_or("Supply the exact source for each selected function.")?;
        if !self.modules.contains_key(origin) {
            self.source_budget = self
                .source_budget
                .checked_sub(source.len())
                .ok_or("Narrow the selected sources before generating this page.")?;
            if self.files.keys().any(|key| {
                (key != &target.path && key.eq_ignore_ascii_case(&target.path))
                    || key.eq_ignore_ascii_case(&format!("{origin}/__init__.py"))
            }) {
                return Err("Resolve the ambiguous module before adding a component.".into());
            }
            if self.modules.len() >= 64 {
                return Err("Narrow the set of sources before generating this page.".into());
            }
            let symbols = hug_source::symbols_from_text(Path::new(&target.path), source)?
                .into_iter()
                .map(|s| (s.name.clone(), s))
                .collect();
            let index=crate::target::Index::read(source).map_err(|_|format!("Review the original bindings of {name} in Python before exposing it on a new page."))?;
            self.modules
                .insert(origin.into(), Module { symbols, index });
        }
        let module = &self.modules[origin];
        let symbol = module
            .symbols
            .get(name)
            .ok_or("Choose a public function declared in the selected file.")?;
        let scoped = module.index.validate(source, symbol, role)?;
        if scoped {
            self.review.push(format!("Pass the verified account to {origin}.{name} as _actor. Check that it enforces the intended account permissions."));
        } else if role == Role::Form(true) {
            self.review.push(format!("Shared action {origin}.{name} receives no account. Verify every admitted user may perform this action."));
        } else if role == Role::Table(true) {
            self.review.push(format!("Shared reader {origin}.{name} receives no account. All admitted users must be allowed to see its rows."));
        }
        if matches!(role, Role::Form(_)) {
            let inputs = symbol
                .fields
                .iter()
                .map(|f| f.name.as_str())
                .collect::<Vec<_>>()
                .join(", ");
            self.review.push(format!("Submit {origin}.{name} with public inputs [{inputs}]. Review its result and side effects."));
        }
        self.imports
            .entry(origin.into())
            .or_default()
            .insert(name.clone());
        Ok(())
    }

    // Count exact reader identities before writing the first table. Single
    // placements keep their default key. Never rewrite generated source to
    // add keys after the fact, since it can contain arbitrary display text.
    fn layout(&mut self, root: &Component, depth: usize) -> Result<String, String> {
        let mut pending = vec![root];
        let mut remaining = self.budget;
        while let Some(node) = pending.pop() {
            remaining -= 1;
            match node {
                Component::Column { children } | Component::Row { children } => {
                    if children.len() > remaining - pending.len() {
                        return Err("Use a smaller or shallower layout.".into());
                    }
                    pending.extend(children);
                }
                Component::Table { target, .. } => {
                    *self
                        .readers
                        .entry((target.path.clone(), target.name.clone()))
                        .or_default() += 1;
                }
                _ => {}
            }
        }
        self.readers
            .retain(|(_, name), count| *count > 1 || self.saved.contains_key(name));
        self.readers.values_mut().for_each(|n| *n = 0);
        self.component(root, depth)
    }

    fn component(&mut self, node: &Component, depth: usize) -> Result<String, String> {
        if depth > 32 || self.budget == 0 {
            return Err("Use a smaller or shallower layout.".into());
        }
        self.budget -= 1;
        let indent = "    ".repeat(depth);
        match node {
            Component::Column { children } | Component::Row { children } => {
                if children.is_empty() {
                    return Err("Add a component to each group.".into());
                }
                let kind = if matches!(node, Component::Column { .. }) {
                    "column"
                } else {
                    "row"
                };
                let mut result = format!("hug.{kind}(\n");
                for child in children {
                    result.push_str(&format!(
                        "{indent}    {},\n",
                        self.component(child, depth + 1)?
                    ));
                }
                Ok(format!("{result}{indent})"))
            }
            Component::Text { text } => Ok(format!("hug.text({})", quoted(text))),
            Component::Link { label, path } => {
                crate::links::validate(label, path)?;
                Ok(format!("hug.link({}, {})", quoted(label), quoted(path)))
            }
            Component::Image { path, alt } => {
                crate::images::validate(path, alt)?;
                Ok(format!("hug.image({}, alt={})", quoted(path), quoted(alt)))
            }
            Component::Heading { text, level } => {
                if !(1..=6).contains(level) || text.trim().is_empty() {
                    return Err("Use a heading with text and a level from 1 to 6.".into());
                }
                let option = if *level == 1 {
                    String::new()
                } else {
                    format!(", level={level}")
                };
                Ok(format!("hug.heading({}{option})", quoted(text)))
            }
            Component::Form {
                target,
                binding,
                button,
                clear_on_success,
                focus_on_success,
            } => {
                // Only previously validated forms from this exact module may
                // share an import. A reader or provider is a different role.
                if !self
                    .bindings
                    .values()
                    .any(|(prior, _)| prior.name == target.name && prior.path == target.path)
                {
                    self.select(target, Role::Form(self.guarded))?;
                }
                if !identifier(binding)
                    || self.saved.contains_key(binding)
                    || !self.names.insert(binding.clone())
                {
                    return Err("Choose a distinct public local name for each form.".into());
                }
                let mut args = vec![target.name.clone()];
                if let Some(button) = button {
                    if button.trim().is_empty() {
                        return Err("Supply a nonempty action label.".into());
                    }
                    args.push(format!("button={}", quoted(button)));
                }
                if !clear_on_success.is_empty() {
                    args.push(format!("clear_on_success={}", names(clear_on_success)));
                }
                if let Some(focus) = focus_on_success {
                    args.push(format!("focus_on_success={}", quoted(focus)));
                }
                self.bindings
                    .insert(binding.clone(), (target.clone(), args));
                Ok(binding.clone())
            }
            Component::Table {
                target,
                columns,
                page_size,
                refresh_on,
                refresh_every,
            } => {
                let ordinal = self
                    .readers
                    .get_mut(&(target.path.clone(), target.name.clone()))
                    .map(|count| {
                        *count += 1;
                        *count
                    });
                if ordinal.is_none_or(|n| n == 1) {
                    self.select(target, Role::Table(self.guarded))?;
                }
                if columns.is_empty()
                    || columns.iter().any(|c| !identifier(c))
                    || columns.iter().collect::<BTreeSet<_>>().len() != columns.len()
                {
                    return Err("Choose distinct public columns to display.".into());
                }
                if !(1..=100).contains(page_size) || *refresh_every == Some(0) {
                    return Err(
                        "Choose 1–100 rows and a positive polling interval or no polling.".into(),
                    );
                }
                let mut args = vec![
                    target.name.clone(),
                    format!("columns={}", names(columns)),
                    format!("page_size={page_size}"),
                ];
                if let Some(n) = ordinal {
                    let mut suffix = n;
                    let key = loop {
                        let candidate = format!("{}_{suffix}", target.name);
                        if self.keys.insert(candidate.clone()) {
                            break candidate;
                        }
                        suffix += 1;
                    };
                    args.insert(1, format!("key={}", quoted(&key)));
                    self.review.push(format!("Table {key} reads {} independently with its own pagination and refresh settings.",target.name));
                }
                if let Some(event) = refresh_on {
                    if !identifier(event) {
                        return Err("Use a form name to connect a successful submission.".into());
                    }
                    self.review
                        .push(format!("Refresh {} when {event} succeeds.", target.name));
                    self.events.insert(event.clone());
                    args.push(format!("refresh_on={event}.success"));
                }
                if let Some(seconds) = refresh_every {
                    self.review.push(format!(
                        "Poll {} every {seconds} seconds while visible.",
                        target.name
                    ));
                    args.push(format!("refresh_every={seconds}"));
                }
                self.review.push(format!(
                    "Read {}.{} on page load and refresh. Verify row access and columns {}.",
                    module(&target.path)?,
                    target.name,
                    names(columns)
                ));
                Ok(call("table", args, &indent))
            }
        }
    }
}

fn call(kind: &str, args: Vec<String>, indent: &str) -> String {
    let one = format!("hug.{kind}({})", args.join(", "));
    if indent.len() + one.len() <= 72 {
        return one;
    }
    format!(
        "hug.{kind}(\n{indent}    {},\n{indent})",
        args.join(&format!(",\n{indent}    "))
    )
}
