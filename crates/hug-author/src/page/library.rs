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
    observation: Option<String>,
    pub used: bool,
}

impl LibraryForm<'_> {
    fn checked(
        &self,
        files: &Workspace,
        path: &str,
        receipt: Option<&[u8]>,
    ) -> Result<Binding, String> {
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
        if !(1..=32).contains(&self.types.len()) {
            return Err("Confirm a type for each of 1–32 public inputs.".into());
        }
        let mut arguments = vec![member.to_owned()];
        let mut add = |name: &str, expected: Option<&str>| -> Result<(), String> {
            let ty = self
                .types
                .get(name)
                .ok_or("Confirm the type of every public input.")?;
            if !identifier(name)
                || !matches!(ty.as_str(), "int" | "float" | "str" | "bool")
                || expected.is_some_and(|expected| expected != ty)
            {
                return Err(format!(
                    "Choose a compatible public scalar type for {name}."
                ));
            }
            arguments.push(format!("{name}={ty}"));
            Ok(())
        };
        let observation = if let Some(bytes) = receipt {
            if self.kind == "project"
                || call.evidence != "unverified"
                || self
                    .catalog
                    .selected
                    .as_ref()
                    .is_none_or(|m| m.kind != "compiled" || m.name != *module || m.stub)
                || call.origin != format!("{module}.{member}")
            {
                return Err(
                    "Choose a compiled function without a source declaration or stub.".into(),
                );
            }
            let live = hug_source::library::inspection::validate(
                bytes,
                &call.origin,
                &call.origin,
                self.kind,
            )?;
            if live.fields.len() != self.types.len() {
                return Err("Review all current signature inputs before saving.".into());
            }
            let mut observed = vec![];
            for field in live.fields {
                add(&field.name, field.annotation.as_str())?;
                let binding = field.binding.replace('_', " ");
                let required = if field.required {
                    "required"
                } else {
                    "optional"
                };
                observed.push(format!("{} ({binding}, {required})", field.name));
            }
            Some(format!("Trusted inspection observed {}. Check the installed signature again when changing environments.",observed.join(", ")))
        } else {
            let symbol = call
                .symbol
                .as_ref()
                .ok_or("Select a Python source function with explicit, reviewable inputs.")?;
            check_library_inputs(symbol, self.types)?;
            if symbol.fields.len() != self.types.len() {
                return Err(
                    "Confirm every input including optional parameters before saving.".into(),
                );
            }
            for field in &symbol.fields {
                arguments.push(format!("{}={}", field.name, self.types[&field.name]));
            }
            None
        };
        Ok(Binding {
            path: path.to_owned(),
            action: action.into(),
            module: module.clone(),
            member: member.into(),
            origin: call.origin.clone(),
            statement: format!("{action} = hug.library.bind({})", arguments.join(", ")),
            observation,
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
        self.review.extend(binding.observation);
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
    let binding = form.checked(files, path, None).map_err(|e| vec![e])?;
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
    let binding = form.checked(files, path, None).map_err(|e| vec![e])?;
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

/// Use an inspection receipt held by the host for the same reviewed interpreter, root and revision.
pub fn plan_inspected_library(
    files: &Workspace,
    intent: &Intent,
    form: &LibraryForm<'_>,
    receipt: &[u8],
    actor: Option<&Target>,
) -> Result<Proposal, Vec<String>> {
    let Intent::CreatePage {
        path,
        name,
        route,
        root,
    } = intent;
    let binding = form
        .checked(files, path, Some(receipt))
        .map_err(|e| vec![e])?;
    create(files, path, name, route, root, false, actor, Some(binding)).map_err(|e| vec![e])
}

#[allow(clippy::too_many_arguments)]
pub fn insert_inspected_library(
    files: &Workspace,
    path: &str,
    page: &str,
    parent: &[usize],
    index: usize,
    component: &Component,
    form: &LibraryForm<'_>,
    receipt: &[u8],
    actor: Option<&Target>,
) -> Result<Proposal, Vec<String>> {
    let binding = form
        .checked(files, path, Some(receipt))
        .map_err(|e| vec![e])?;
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

/// Recheck one freshly projected form against the selected library.
/// The host still verifies the interpreter, catalog revision and any
/// inspection receipt before use. No import takes place here.
pub fn check_library_binding(
    files: &Workspace,
    path: &str,
    node: &hug_source::LayoutNode,
    catalog: &Catalog,
    kind: &str,
    receipt: Option<&[u8]>,
) -> Result<(), String> {
    let (module, function) = node
        .library_target
        .as_deref()
        .and_then(|target| target.rsplit_once('.'))
        .filter(|(module, _)| *module == catalog.module)
        .ok_or("Select the reviewed library for this bound form.")?;
    let action = node
        .target
        .as_deref()
        .ok_or("Choose an explicit form action.")?;
    let mut types = BTreeMap::new();
    for field in node.form_fields() {
        let ty = field.annotation.clone().ok_or("Review each input type.")?;
        if types.insert(field.name.clone(), ty).is_some() {
            return Err("Each input must have one explicit type.".into());
        }
    }
    LibraryForm {
        catalog,
        kind,
        function,
        action,
        types: &types,
    }
    .checked(files, path, receipt)
    .map(|_| ())
    .map_err(|reason| format!("Review {module}.{function}. {reason}"))
}

/// Check explicit choices against known public scalar inputs without imports.
/// The live worker must still check computed defaults and the real signature.
pub fn check_library_inputs(
    symbol: &hug_source::Symbol,
    types: &BTreeMap<String, String>,
) -> Result<(), String> {
    if !symbol.library_bindable || !symbol.public || symbol.fields.len() > 32 {
        return Err("Choose an undecorated public function with at most 32 scalar inputs.".into());
    }
    if types
        .keys()
        .any(|name| !symbol.fields.iter().any(|field| field.name == *name))
    {
        return Err("The parameter names changed. Review the current signature.".into());
    }
    for field in &symbol.fields {
        let name = &field.name;
        let declared = field.annotation.as_deref();
        let ty = types
            .get(name)
            .map(String::as_str)
            .or(declared)
            .ok_or_else(|| format!("Confirm a scalar type for {name}."))?;
        if !identifier(name)
            || field.has_file_hint()
            || !matches!(ty, "int" | "float" | "str" | "bool")
            || (!field.inferred_from_default && declared.is_some_and(|t| t != ty))
        {
            return Err(format!(
                "Choose a compatible public scalar type for {name}."
            ));
        }
        if field
            .literal_default
            .is_some_and(|t| t != ty && !(t == "int" && ty == "float"))
        {
            return Err(format!(
                "The default for {name} is incompatible with {ty}. Review the current signature."
            ));
        }
    }
    Ok(())
}
