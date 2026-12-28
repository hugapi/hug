//! Opt-in source search. Ordinary navigation remains lazy.
use super::settings::Membership;
use crate::library::{source_callables, valid_module, Files};
use serde::Serialize;
use std::path::Path;

#[derive(Debug, Serialize)]
pub struct SearchMatch {
    pub module: String,
    pub name: String,
    pub signature: String,
    pub doc: String,
}

#[derive(Debug, Default, Serialize)]
pub struct SearchResults {
    pub matches: Vec<SearchMatch>,
    /// At least one further matching definition was found.
    pub truncated: bool,
    /// Unreadable, ambiguous or unsupported sources encountered before stopping.
    pub skipped: usize,
}

/// Search public project definitions, without importing code or resolving
/// re-exports. Results identify modules to browse, never authority to run them.
/// Search covers the dotted name, path, public signature and first doc line.
/// A query is 1–128 printable characters. Return at most 100 matches.
pub fn search(root: &Path, query: &str) -> Result<SearchResults, String> {
    search_in(root, "", query)
}

/// Keep scoped searches inside one public project package while returning
/// fully qualified module names and applying the ordinary discovery exclusions.
pub fn search_in(root: &Path, package: &str, query: &str) -> Result<SearchResults, String> {
    search_filtered(root, package, query, None)
}

/// Apply picker membership before parsing definitions and counting matches.
/// Ordinary source search remains available for restoring hidden modules.
pub fn search_filtered(
    root: &Path,
    package: &str,
    query: &str,
    membership: Option<&Membership>,
) -> Result<SearchResults, String> {
    if query.chars().nth(128).is_some() || !crate::printable(query) || query.trim().is_empty() {
        return Err("Enter 1 to 128 printable characters to search this project.".into());
    }
    if !package.is_empty() && membership.is_some_and(|m| !m.may_contain(package)) {
        return Err("Choose a visible project package.".into());
    }
    let root = super::roots::directory(root)?;
    let files = Files::select_in(&root, package, true)?;
    if files.directory.is_none() {
        return Err("Choose a public project package to search.".into());
    }
    let mut results = SearchResults::default();
    let query = query.trim().to_lowercase();
    let mut prefix = package.to_owned();
    if !prefix.is_empty() {
        if let Some(path) = &files.source {
            if results
                .collect(path, package, true, &query, membership)
                .is_err()
            {
                results.skipped += 1;
            }
        }
        prefix.push('.');
    }
    if !results.truncated {
        results.visit(&files, &prefix, &query, membership)?;
    }
    Ok(results)
}

impl SearchResults {
    fn visit(
        &mut self,
        parent: &Files,
        prefix: &str,
        query: &str,
        membership: Option<&Membership>,
    ) -> Result<(), String> {
        for (name, files) in parent.list(None, true)? {
            let module = files.describe(format!("{prefix}{name}"));
            if module.kind == "ambiguous" || !valid_module(&module.name) {
                self.skipped += 1;
                continue;
            }
            if let Some(path) = &files.source {
                if self
                    .collect(
                        path,
                        &module.name,
                        files.directory.is_some(),
                        query,
                        membership,
                    )
                    .is_err()
                {
                    self.skipped += 1;
                }
            }
            if !self.truncated
                && files.directory.is_some()
                && membership.is_none_or(|m| m.may_contain(&module.name))
                && self
                    .visit(&files, &format!("{}.", module.name), query, membership)
                    .is_err()
            {
                self.skipped += 1;
            }
            if self.truncated {
                break;
            }
        }
        Ok(())
    }

    fn collect(
        &mut self,
        path: &Path,
        module: &str,
        package: bool,
        query: &str,
        membership: Option<&Membership>,
    ) -> Result<(), String> {
        let suffix = if package { "/__init__.py" } else { ".py" };
        let relative = module.replace('.', "/") + suffix;
        if membership.is_some_and(|m| !m.allows(&relative)) {
            return Ok(());
        }
        let path_match = relative.to_lowercase().contains(query);
        for (name, call) in source_callables(path, module, package)? {
            let Some(signature) = &call.signature else {
                continue;
            };
            if !path_match
                && ![&format!("{module}.{name}"), signature, &call.doc]
                    .iter()
                    .any(|part| part.to_lowercase().contains(query))
            {
                continue;
            }
            if self.matches.len() == 100 {
                self.truncated = true;
                break;
            }
            self.matches.push(SearchMatch {
                module: module.to_owned(),
                name,
                signature: signature.clone(),
                doc: call.doc.clone(),
            });
        }
        Ok(())
    }
}

/// Limit navigation without changing the source catalog used for direct
/// launches. A package can be traversable even when its initializer is hidden.
pub fn filter_picker(
    root: &Path,
    catalog: &mut crate::library::Catalog,
    rules: &Membership,
) -> Result<(), String> {
    if !rules.active() {
        return Ok(());
    }
    let visible = |item: &crate::library::Module| {
        if matches!(item.kind, "package" | "namespace") {
            rules.may_contain(&item.name)
        } else {
            rules.allows(&(item.name.replace('.', "/") + ".py"))
        }
    };
    if catalog.selected.as_ref().is_some_and(|item| !visible(item)) {
        return Err("Choose a visible module in the project picker.".into());
    }
    catalog.modules.retain(visible);
    let selected = &catalog.module;
    let initializer = catalog
        .selected
        .as_ref()
        .is_some_and(|item| item.kind == "package");
    if initializer && !rules.allows(&(selected.replace('.', "/") + "/__init__.py")) {
        catalog.callables.clear();
    }
    // Alias labels must not bring a hidden origin back into the picker.
    catalog.callables.retain(|call| {
        let Some((module, _)) = call.origin.rsplit_once('.') else {
            return false;
        };
        if module == selected {
            return true;
        }
        Files::select_in(root, module, true).is_ok_and(|files| {
            let suffix = if files.directory.is_some() {
                "/__init__.py"
            } else {
                ".py"
            };
            rules.allows(&(module.replace('.', "/") + suffix))
        })
    });
    // Library diagnostics can quote excluded re-export paths.
    if !catalog.warnings.is_empty() {
        catalog.warnings = vec![
            "Some declarations could not be resolved. Inspect the module directly for details."
                .into(),
        ];
    }
    Ok(())
}
