//! Add one explicit Python import and reviewed scalar binding to an app.
//! The host owns the root, rechecks library::review before save and run,
//! and supplies the complete application workspace for import checks.
use super::{
    create, entry, identifier, insert, Component, Draft, Intent, Proposal, Target, Workspace,
};
use hug_source::library::Catalog;
use std::collections::{BTreeMap, BTreeSet};

pub struct LibraryForm<'a> {
    pub catalog: &'a Catalog,
    pub kind: &'a str,
    pub function: &'a str,
    pub action: &'a str,
    pub types: &'a BTreeMap<String, String>,
}

pub(super) struct Binding {
    pub path: String,
    pub action: String,
    module: String,
    member: String,
    origin: String,
    statement: String,
    pub used: bool,
}

impl LibraryForm<'_> {
    fn checked(&self, files: &Workspace, path: &str) -> Result<Binding, String> {
        let module = &self.catalog.module;
        let member = self.function;
        let action = self.action;
        if !module.split('.').all(identifier)
            || !identifier(member)
            || !identifier(action)
            || ["hug", "int", "float", "bool", "str", member].contains(&action)
            || ["hug", "int", "float", "bool", "str"].contains(&member)
        {
            return Err("Choose separate public Python names for the library function and its typed binding.".into());
        }
        crate::check_library_import(files, path, module, self.kind)?;
        let mut matches = self.catalog.callables.iter().filter(|f| f.name == member);
        let call = matches
            .next()
            .filter(|_| matches.next().is_none())
            .ok_or("Choose a unique public library member.")?;
        let (definition, _) = call
            .origin
            .rsplit_once('.')
            .ok_or("Choose a qualified definition.")?;
        if definition != module {
            crate::check_library_import(files, path, definition, self.kind)?;
        }
        let symbol = call
            .symbol
            .as_ref()
            .ok_or("Select a Python source function with explicit, reviewable inputs.")?;
        if !symbol.library_bindable
            || !symbol.public
            || symbol.fields.len() != self.types.len()
            || !(1..=32).contains(&self.types.len())
        {
            return Err("Choose an undecorated function with 1–32 public scalar parameters. Confirm a type for each input.".into());
        }
        let mut arguments = vec![member.to_owned()];
        for field in &symbol.fields {
            let name = &field.name;
            let ty = self
                .types
                .get(name)
                .ok_or("Confirm the type of every public input.")?;
            if !identifier(name)
                || !matches!(ty.as_str(), "int" | "float" | "str" | "bool")
                || field.has_file_hint()
                || field.annotation.as_deref().is_some_and(|expected| {
                    expected != ty
                        && !(field.inferred_from_default && expected == "int" && ty == "float")
                })
            {
                return Err(format!(
                    "Choose a compatible public scalar type for {name}."
                ));
            }
            arguments.push(format!("{name}={ty}"));
        }
        Ok(Binding {
            path: path.to_owned(),
            action: action.into(),
            module: module.clone(),
            member: member.into(),
            origin: call.origin.clone(),
            statement: format!("{action} = hug.library.bind({})", arguments.join(", ")),
            used: false,
        })
    }
}

impl Draft<'_> {
    pub(super) fn apply_library(&mut self, text: String) -> Result<String, String> {
        let Some(binding) = self.library.take() else {
            return Ok(text);
        };
        if !binding.used || self.names.contains(&binding.member) {
            return Err("Place the chosen action in a form with distinct names for its import, action and placement.".into());
        }
        let imports = BTreeMap::from([(
            binding.module.clone(),
            BTreeSet::from([binding.member.clone()]),
        )]);
        let next = entry::with_binding(
            &text,
            Some(&binding.action),
            imports,
            Some(&binding.statement),
        )?;
        self.review.push(format!("Import {}.{} (definition {}). {}. Review import effects, input names and returned data. Submission runs this shared action without passing an account.",binding.module,binding.member,binding.origin,binding.statement));
        Ok(next)
    }
}

pub fn plan_library(
    files: &Workspace,
    intent: &Intent,
    form: &LibraryForm<'_>,
    actor: Option<&Target>,
) -> Result<Proposal, Vec<String>> {
    let Intent::CreatePage {
        path,
        name,
        route,
        root,
    } = intent;
    let binding = form.checked(files, path).map_err(|e| vec![e])?;
    create(files, path, name, route, root, false, actor, Some(binding)).map_err(|e| vec![e])
}

#[allow(clippy::too_many_arguments)]
pub fn insert_library(
    files: &Workspace,
    path: &str,
    page: &str,
    parent: &[usize],
    index: usize,
    component: &Component,
    form: &LibraryForm<'_>,
    actor: Option<&Target>,
) -> Result<Proposal, Vec<String>> {
    let binding = form.checked(files, path).map_err(|e| vec![e])?;
    insert::insert(
        files,
        path,
        page,
        parent,
        index,
        component,
        actor,
        Some(binding),
    )
    .map_err(|e| vec![e])
}
