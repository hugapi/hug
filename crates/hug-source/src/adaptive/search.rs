//! Opt-in source search. Ordinary navigation remains lazy.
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
    if query.chars().nth(128).is_some() || !crate::printable(query) || query.trim().is_empty() {
        return Err("Enter 1 to 128 printable characters to search this project.".into());
    }
    let root = super::roots::directory(root)?;
    let files = Files::select(&root, "")?;
    let mut results = SearchResults::default();
    results.visit(&files, "", &query.trim().to_lowercase())?;
    Ok(results)
}

impl SearchResults {
    fn visit(&mut self, parent: &Files, prefix: &str, query: &str) -> Result<(), String> {
        for (name, files) in parent.list(None)? {
            if files.directory.as_ref().is_some_and(|dir| {
                matches!(name.as_str(), "build" | "dist" | "node_modules")
                    || !dir
                        .join("pyvenv.cfg")
                        .symlink_metadata()
                        .is_err_and(|error| error.kind() == std::io::ErrorKind::NotFound)
            }) {
                continue;
            }
            let module = files.describe(format!("{prefix}{name}"));
            if module.kind == "ambiguous" || !valid_module(&module.name) {
                self.skipped += 1;
                continue;
            }
            if let Some(path) = &files.source {
                if self
                    .collect(path, &module.name, files.directory.is_some(), query)
                    .is_err()
                {
                    self.skipped += 1;
                }
            }
            if !self.truncated
                && files.directory.is_some()
                && self
                    .visit(&files, &format!("{}.", module.name), query)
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
    ) -> Result<(), String> {
        let suffix = if package { "/__init__.py" } else { ".py" };
        let relative = module.replace('.', "/") + suffix;
        let path_match = relative.to_lowercase().contains(query);
        for call in source_callables(path, module, package)? {
            let Some(signature) = &call.signature else {
                continue;
            };
            if !path_match
                && ![&call.origin, signature, &call.doc]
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
                name: call.name.clone(),
                signature: signature.clone(),
                doc: call.doc.clone(),
            });
        }
        Ok(())
    }
}
