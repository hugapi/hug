//! Picker membership is independent of direct file launch and runtime access.
use super::{check_scope, includes, package_scope, parse, Document, Settings};
use crate::library::valid_module;
use serde::{Deserialize, Serialize};
use std::collections::{BTreeMap, BTreeSet};

/// Explicit settings at one project or package, using root-relative file paths.
/// An absent inclusion list admits future modules. An empty one admits none.
#[derive(Clone, Debug, Default, Eq, PartialEq, Serialize, Deserialize)]
#[serde(default, deny_unknown_fields)]
pub struct ModuleSelection {
    pub included_modules: Option<Vec<String>>,
    pub excluded_modules: Vec<String>,
}

fn package(path: &str) -> bool {
    !path.contains('.') && valid_module(&path.replace('/', "."))
}

fn source(file: &str) -> bool {
    file.strip_suffix("/__init__.py")
        .or_else(|| file.strip_suffix(".py"))
        .is_some_and(package)
}

fn scope_check(scope: &str) -> Result<(), String> {
    check_scope(scope)?;
    if scope != "project" && !package(super::package_path(scope)) {
        return Err("Select the project or a public package for picker membership.".into());
    }
    Ok(())
}

impl Settings {
    fn has_selection(&self) -> bool {
        self.included_modules.is_some() || self.excluded_modules.is_some()
    }

    fn selection(&self) -> ModuleSelection {
        ModuleSelection {
            included_modules: self.included_modules.as_ref().map(|v| v.get_ref().clone()),
            excluded_modules: self
                .excluded_modules
                .as_ref()
                .map(|v| v.get_ref().clone())
                .unwrap_or_default(),
        }
    }
}

impl ModuleSelection {
    fn check(&self, scope: &str) -> Result<(), String> {
        scope_check(scope)?;
        if self.included_modules.is_some() && !self.excluded_modules.is_empty() {
            return Err("Choose included_modules or excluded_modules in each scope.".into());
        }
        let mut seen = BTreeSet::new();
        for file in self
            .included_modules
            .as_ref()
            .unwrap_or(&self.excluded_modules)
        {
            if !source(file) || !includes(scope, file) || !seen.insert(file) {
                return Err(format!("Check picker membership in {scope}. List each public root-relative .py path inside this scope once."));
            }
        }
        Ok(())
    }
}

pub(super) fn validate(document: &Document) -> Result<(), String> {
    if document
        .modules
        .values()
        .any(|s| s.get_ref().has_selection())
    {
        return Err(
            "Use included_modules and excluded_modules only on projects and packages.".into(),
        );
    }
    if let Some(project) = &document.project {
        project.get_ref().selection().check("project")?;
    }
    for (path, section) in &document.packages {
        if section.get_ref().has_selection() {
            super::check_path(path)?;
            section.get_ref().selection().check(&package_scope(path))?;
        }
    }
    Ok(())
}

/// Read just the local choice, keeping inherited exclusions separate.
pub fn module_selection(text: &str, scope: &str) -> Result<ModuleSelection, String> {
    scope_check(scope)?;
    Ok(parse(text)?
        .section(scope)
        .map(|s| s.get_ref().selection())
        .unwrap_or_default())
}

/// Validated rules for a single picker session. These never grant access.
#[derive(Clone, Debug, Default)]
pub struct Membership {
    included: BTreeMap<String, BTreeSet<String>>,
    excluded: BTreeSet<String>,
}

/// Read project and package choices without touching project files.
pub fn membership(text: &str) -> Result<Membership, String> {
    let doc = parse(text)?;
    let mut result = Membership::default();
    for (path, section) in doc
        .packages
        .into_iter()
        .chain(doc.project.map(|s| (String::new(), s)))
    {
        let settings = section.into_inner();
        if let Some(files) = settings.included_modules {
            result
                .included
                .insert(path, files.into_inner().into_iter().collect());
        }
        if let Some(files) = settings.excluded_modules {
            result.excluded.extend(files.into_inner());
        }
    }
    Ok(result)
}

fn ancestors(path: &str) -> impl Iterator<Item = &str> {
    std::iter::once("").chain(path.match_indices('/').map(|(i, _)| &path[..i]))
}

impl Membership {
    /// Whether any rule can narrow automatic discovery.
    pub fn active(&self) -> bool {
        !self.included.is_empty() || !self.excluded.is_empty()
    }

    /// Intersect all ancestor rules for a slash-separated source path.
    pub fn allows(&self, file: &str) -> bool {
        source(file)
            && !self.excluded.contains(file)
            && ancestors(file)
                .filter_map(|path| self.included.get(path))
                .all(|files| files.contains(file))
    }

    /// Can the dotted package (empty for the root) contain any allowed source?
    /// Automatic branches stay open without an eager filesystem walk.
    pub fn may_contain(&self, package: &str) -> bool {
        if !package.is_empty() && !valid_module(package) {
            return false;
        }
        let prefix = if package.is_empty() {
            String::new()
        } else {
            format!("{}/", package.replace('.', "/"))
        };
        let included = ancestors(&prefix).find_map(|path| self.included.get(path));
        included.is_none_or(|files| {
            files
                .range(prefix.clone()..)
                .take_while(|file| file.starts_with(&prefix))
                .any(|file| self.allows(file))
        })
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn nested_picker_intersects_ancestors_and_keeps_package_sources_distinct() {
        let rules = membership(
            r#"[project]
included_modules = ["tools/a.py", "tools/sub/__init__.py", "tools/sub/b.py", "tools2/c.py"]
[packages.tools]
excluded_modules = ["tools/sub/b.py"]
[packages."tools/sub"]
included_modules = ["tools/sub/b.py", "tools/sub/new.py"]
"#,
        )
        .unwrap();
        assert!(rules.active());
        assert!(rules.may_contain(""));
        assert!(rules.may_contain("tools"));
        assert!(rules.allows("tools/a.py"));
        assert!(!rules.may_contain("tools.sub"));
        assert!(!rules.allows("tools/sub/new.py"));
        assert!(!rules.allows("tools/sub/__init__.py"));
        assert!(rules.allows("tools2/c.py"));
        assert!(!rules.may_contain("tool"));
        assert!(membership("").unwrap().allows("tools/__init__.py"));
        assert!(!membership("[project]\nincluded_modules=[]")
            .unwrap()
            .may_contain(""));
    }

    #[test]
    fn reject_conflicts_and_invalid_identities() {
        for choice in [
            "['other/a.py']",
            "['tools/../a.py']",
            "['tools/a.py','tools/a.py']",
            "['tools/foo.bar.py']",
            "['tools/a']",
            "[]\nexcluded_modules=['tools/a.py']",
        ] {
            assert!(membership(&format!("[packages.tools]\nincluded_modules={choice}")).is_err());
        }
        assert!(membership("[modules.'file.py']\nexcluded_modules=[]").is_err());
        assert!(module_selection("", "file.py").is_err());
    }
}
