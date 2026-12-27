//! Inspect one explicit Python search root. No interpreter, .pth processing,
//! import hooks, extension loading, or implicit environment selection.
mod declarations;
mod environment;
pub use environment::{roots, Root};
mod files;
pub use files::public as public_identifier;
mod inference;
pub mod inspection;
pub use inference::Suggestion;
pub(crate) mod review;
pub use review::review;

use crate::Symbol;
use declarations::{Binding, Names};
pub(crate) use files::Files;
use serde::Serialize;
use std::collections::BTreeMap;
use std::path::Path;
use std::rc::Rc;
use std::sync::Arc;

#[derive(Clone, Debug, Serialize)]
pub struct Catalog {
    pub module: String,
    pub selected: Option<Module>,
    pub modules: Vec<Module>,
    pub callables: Vec<Callable>,
    pub warnings: Vec<String>,
    pub revisions: Vec<Revision>,
}

#[derive(Clone, Debug, Serialize)]
pub struct Module {
    pub name: String,
    pub kind: &'static str,
    pub stub: bool,
}

#[derive(Clone, Debug, Serialize)]
pub struct Callable {
    pub name: String,
    pub origin: String,
    pub evidence: &'static str,
    pub signature: Option<String>,
    pub doc: String,
    pub stub_signature: Option<String>,
    #[serde(skip_serializing_if = "Vec::is_empty")]
    pub overloads: Vec<String>,
    #[serde(skip_serializing_if = "Vec::is_empty")]
    pub suggestions: Vec<Suggestion>,
    #[serde(skip)]
    pub symbol: Option<Arc<Symbol>>,
    #[serde(skip)]
    pub stub: Option<Arc<Symbol>>,
}

impl Callable {
    fn match_stub(&mut self, stub: &Callable) -> Option<&'static str> {
        if !stub.overloads.is_empty() {
            self.overloads.clone_from(&stub.overloads);
            return None;
        }
        let (source, typed) = (self.symbol.as_ref()?, stub.symbol.as_ref()?);
        fn shape(field: &crate::StaticField) -> (&str, &str, bool) {
            (&field.name, field.binding, field.required)
        }
        if source.requires_private_input != typed.requires_private_input
            || source.has_private_input != typed.has_private_input
            || source.is_async != typed.is_async
            || !source
                .fields
                .iter()
                .map(shape)
                .eq(typed.fields.iter().map(shape))
        {
            return Some("has a different stub signature. Using source only.");
        }
        let mut conflict = false;
        for (field, stub_field) in source.fields.iter().zip(&typed.fields) {
            let Some(annotation) = stub_field.annotation.as_deref() else {
                continue;
            };
            conflict |= field
                .annotation
                .as_deref()
                .is_some_and(|ty| ty != annotation);
            for hint in self.suggestions.iter_mut().filter(|h| h.name == field.name) {
                hint.conflict |= annotation.trim_end_matches(" | None") != hint.annotation;
            }
        }
        self.stub_signature.clone_from(&stub.signature);
        self.stub.clone_from(&stub.symbol);
        conflict.then_some("has conflicting annotations. Source declarations take precedence.")
    }
}

/// Freshness hints only. Never authorize execution from these fields.
#[derive(Clone, Debug, Serialize, Eq, PartialEq)]
pub struct Revision {
    pub module: String,
    pub kind: &'static str,
    pub bytes: u64,
    pub modified_ns: Option<u128>,
    /// A change hint for decoded Python text, never a security guarantee.
    pub fingerprint: Option<String>,
}

fn include_revision(revisions: &mut Vec<Revision>, revision: Revision) -> Result<(), String> {
    if let Some(previous) = revisions
        .iter()
        .find(|r| r.module == revision.module && r.kind == revision.kind)
    {
        if previous != &revision {
            return Err("The package changed while reading it. Refresh the catalog.".into());
        }
    } else if revisions.len() >= 128 {
        return Err("Too many source files. Inspect a smaller package.".into());
    } else {
        revisions.push(revision);
    }
    Ok(())
}

struct Search<'a> {
    project: bool,
    root: &'a Path,
    cache: BTreeMap<String, Names>,
    warnings: Vec<String>,
    revisions: Vec<Revision>,
}

impl Search<'_> {
    fn new(root: &Path) -> Search<'_> {
        Search {
            project: false,
            root,
            cache: BTreeMap::new(),
            warnings: vec![],
            revisions: vec![],
        }
    }

    fn record(
        &mut self,
        module: &str,
        kind: &'static str,
        path: &Path,
    ) -> Result<Option<String>, String> {
        if self.revisions.len() >= 128 {
            return Err("Too many source files. Inspect a smaller package.".into());
        }
        let meta = path
            .symlink_metadata()
            .map_err(|_| "A library file disappeared. Refresh the catalog.")?;
        if !meta.is_file() {
            return Err("Select ordinary library files without links.".into());
        }
        let source = if kind == "compiled" {
            None
        } else if meta.len() > 2 * 1024 * 1024 {
            self.warnings.push(format!(
                "{module} {kind} exceeds the 2 MiB inspection limit."
            ));
            None
        } else {
            crate::source::read(path)
                .map_err(|_| {
                    self.warnings
                        .push(format!("Could not read {module} {kind}."))
                })
                .ok()
        };
        let revision = Revision {
            module: module.to_owned(),
            kind,
            bytes: meta.len(),
            modified_ns: meta
                .modified()
                .ok()
                .and_then(|t| t.duration_since(std::time::UNIX_EPOCH).ok())
                .map(|d| d.as_nanos()),
            fingerprint: source.as_ref().map(|text| {
                review::fingerprint(&[
                    path.file_name().unwrap_or_default().as_encoded_bytes(),
                    text.as_bytes(),
                ])
            }),
        };
        include_revision(&mut self.revisions, revision)?;
        Ok(source)
    }

    fn declarations(
        &mut self,
        module: &str,
        files: &Files,
        only: Option<&str>,
    ) -> Result<(), String> {
        if self.cache.len() >= 32 {
            return Err("Too many linked modules. Inspect a more specific module.".into());
        }
        // Importing a nested member runs each package initializer, including
        // those on a re-export's defining path. Record them without parsing.
        for (parent, path) in &files.parents {
            let reviewed = match self
                .revisions
                .iter()
                .find(|r| r.module == *parent && r.kind == "source")
            {
                Some(previous) => previous.fingerprint.is_some(),
                None => self.record(parent, "source", path)?.is_some(),
            };
            if !reviewed {
                return Err("Cannot review a parent package initializer.".into());
            }
        }
        let mut names = Names::new();
        for (kind, path) in [
            ("compiled", &files.compiled),
            ("source", &files.source),
            ("stub", &files.stub),
        ] {
            let Some(path) = path else {
                continue;
            };
            let Some(text) = self.record(module, kind, path)? else {
                continue;
            };
            let stub = kind == "stub";
            let entries =
                match declarations::read(path, module, files.directory.is_some(), stub, text) {
                    Ok(entries) => entries,
                    Err(error) => {
                        self.warnings.push(format!("{module} {kind}: {error}"));
                        continue;
                    }
                };
            if !stub || files.source.is_none() {
                names = entries;
                continue;
            }
            for (name, entry) in entries {
                if only.is_some_and(|key| key != name) {
                    continue;
                }
                let (Some(Binding::Function(source)), Binding::Function(stub)) =
                    (names.get_mut(&name), entry)
                else {
                    continue;
                };
                if let Some(warning) = Rc::make_mut(source).match_stub(&stub) {
                    self.warnings.push(format!("{module}.{name} {warning}"));
                }
            }
        }
        self.cache.insert(module.to_owned(), names);
        Ok(())
    }

    fn lookup(
        &mut self,
        module: &str,
        name: &str,
        depth: usize,
        focused: bool,
    ) -> Option<Callable> {
        if depth > 8 {
            return None;
        }
        // Focused reads match stubs only for the requested binding. A
        // re-export can return to a cached module under a different name.
        if (focused && depth > 0) || !self.cache.contains_key(module) {
            if self.cache.len() >= 32 {
                return None;
            }
            if Files::select_in(self.root, module, self.project)
                .and_then(|files| self.declarations(module, &files, focused.then_some(name)))
                .is_err()
            {
                self.cache.insert(module.to_owned(), Names::new());
            }
        }
        match self.cache.get(module)?.get(name)?.clone() {
            Binding::Function(f) => {
                let mut result = (*f).clone();
                if result.name != name {
                    result.name = name.into();
                    result.evidence = "alias";
                }
                Some(result)
            }
            Binding::Import(target, original) => {
                let mut result = self.lookup(&target, &original, depth + 1, focused)?;
                result.name = name.into();
                result.evidence = "reexport";
                Some(result)
            }
        }
    }
}

fn unverified(module: &str, name: &str) -> String {
    format!("Could not verify {module}.{name} as a public function.")
}

pub(crate) fn valid_module(name: &str) -> bool {
    files::validate(name).is_ok()
}

/// Public definitions in one ordinary project source, without following
/// re-exports into other modules or consulting stubs or extension binaries.
pub(crate) fn source_callables(
    path: &Path,
    module: &str,
    package: bool,
) -> Result<impl Iterator<Item = (String, Rc<Callable>)>, String> {
    let meta = path.symlink_metadata().map_err(|e| e.to_string())?;
    if !meta.is_file() || crate::reparse_point(&meta) || meta.len() > 2 * 1024 * 1024 {
        return Err("Choose a regular source file up to 2 MiB.".into());
    }
    let names = declarations::read(path, module, package, false, crate::source::read(path)?)?;
    Ok(names.into_iter().filter_map(|(name, entry)| match entry {
        Binding::Function(call) => Some((name, call)),
        Binding::Import(..) => None,
    }))
}

/// The empty module lists only immediate children. Opening a package reads
/// its own declarations and referenced exports, never the bodies of siblings.
pub fn browse(root: &Path, module: &str) -> Result<Catalog, String> {
    browse_in(root, module, false)
}

pub(crate) fn browse_in(root: &Path, module: &str, project: bool) -> Result<Catalog, String> {
    let files = Files::select_in(root, module, project)?;
    let modules = files
        .list(None, project)?
        .into_iter()
        .map(|(name, files)| {
            files.describe(if module.is_empty() {
                name
            } else {
                format!("{module}.{name}")
            })
        })
        .collect();
    let mut search = Search::new(root);
    search.project = project;
    search.declarations(module, &files, None)?;
    let names = search.cache[module].keys().cloned().collect::<Vec<_>>();
    let mut callables = Vec::new();
    // Bound repeated display data even if thousands of names alias one
    // declaration. Full source descriptions remain shared.
    let mut display_bytes = 0;
    for name in names {
        if let Some(call) = search.lookup(module, &name, 0, false) {
            display_bytes += call.signature.as_ref().map_or(0, String::len)
                + call.stub_signature.as_ref().map_or(0, String::len)
                + call.overloads.iter().map(String::len).sum::<usize>()
                + call
                    .suggestions
                    .iter()
                    .map(|h| h.name.len() + 128)
                    .sum::<usize>()
                + call.doc.len()
                + call.origin.len()
                + call.name.len();
            if display_bytes > 8 * 1024 * 1024 {
                search
                    .warnings
                    .push("Partial listing. Select a qualified name for details.".into());
                break;
            }
            callables.push(call);
        } else {
            search.warnings.push(unverified(module, &name));
        }
    }
    Ok(Catalog {
        module: module.into(),
        selected: (!module.is_empty()).then(|| files.describe(module.into())),
        modules,
        callables,
        warnings: search.warnings,
        revisions: search.revisions,
    })
}

/// Browse the enclosing module and include a specific public callable.
/// Normal selections already have their evidence in the listing. A binary
/// without stubs or a truncated listing needs a separate targeted read.
pub fn browse_for(root: &Path, target: &str) -> Result<Catalog, String> {
    files::validate(target)?;
    let (module, name) = target
        .rsplit_once('.')
        .ok_or("Choose a dotted module and callable.")?;
    let mut catalog = browse(root, module)?;
    if catalog.callables.iter().any(|entry| entry.name == name) {
        return Ok(catalog);
    }
    let selection = focused(root, target)?;
    for revision in selection.revisions {
        include_revision(&mut catalog.revisions, revision)?;
    }
    // A late export may have been skipped when the shared lookup budget
    // ran out. Replace only its stale warning, preserving sibling evidence.
    let stale = unverified(module, name);
    catalog.warnings.retain(|warning| *warning != stale);
    for warning in selection.warnings {
        if !catalog.warnings.contains(&warning) {
            catalog.warnings.push(warning);
        }
    }
    catalog.callables.extend(selection.callables);
    Ok(catalog)
}

/// A requested member of an opaque extension is an explicit *unverified*
/// target. Never populate a browsing list from guesses about a binary.
pub fn resolve(root: &Path, target: &str) -> Result<Callable, String> {
    let mut search = Search::new(root);
    let (_, call) = selected(&mut search, target)?;
    Ok(call)
}

/// Inspect a single named callable without listing siblings or following
/// unrelated re-exports. The narrower revisions are for browsing only.
/// Rebuild the full catalog before reviewing a launch.
pub fn focused(root: &Path, target: &str) -> Result<Catalog, String> {
    let mut search = Search::new(root);
    let (module, call) = selected(&mut search, target)?;
    Ok(Catalog {
        module: module.name.clone(),
        selected: Some(module),
        modules: vec![],
        callables: vec![call],
        warnings: search.warnings,
        revisions: search.revisions,
    })
}

fn selected(search: &mut Search<'_>, target: &str) -> Result<(Module, Callable), String> {
    files::validate(target)?;
    let (module, name) = target
        .rsplit_once('.')
        .ok_or("Choose a dotted module and callable.")?;
    let files = Files::select(search.root, module)?;
    search.declarations(module, &files, Some(name))?;
    let call = if let Some(call) = search.lookup(module, name, 0, true) {
        call
    } else if files.compiled.is_some() && files.stub.is_none() {
        Callable {
            name: name.into(),
            origin: target.into(),
            evidence: "unverified",
            signature: None,
            doc: String::new(),
            stub_signature: None,
            overloads: vec![],
            suggestions: vec![],
            symbol: None,
            stub: None,
        }
    } else {
        return Err("No public callable declaration found for this target.".into());
    };
    Ok((files.describe(module.into()), call))
}
