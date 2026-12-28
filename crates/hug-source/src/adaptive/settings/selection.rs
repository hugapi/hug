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
    Ok(rules(parse(text)?))
}

/// Resolve all other scopes for a picker preview, including when comments
/// prevent automatic edits. The supplied scope itself is ignored.
pub fn membership_without(text: &str, scope: &str) -> Result<Membership, String> {
    scope_check(scope)?;
    let mut doc = parse(text)?;
    if scope == "project" {
        doc.project = None;
    } else {
        doc.packages.remove(super::package_path(scope));
    }
    Ok(rules(doc))
}

fn rules(doc: Document) -> Membership {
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
    result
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
    fn ignore_one_scope_for_inheritance_without_editing_comments() {
        let text = "[project]\nexcluded_modules=['project/a.py']\n[packages.project]\nincluded_modules=[\n# keep\n]";
        let rules = membership_without(text, "project:").unwrap();
        assert!(!rules.allows("project/a.py"));
        assert!(rules.allows("project/b.py"));
        assert!(!membership_without(text, "project")
            .unwrap()
            .may_contain("project"));
        assert!(membership_without(text, "file.py").is_err());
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

/// Return candidate text for one picker scope. This does not check existence,
/// write settings, or alter the separate choices on other scopes.
pub fn plan_selection(
    text: &str,
    scope: &str,
    selection: &ModuleSelection,
) -> Result<String, String> {
    selection.check(scope)?;
    let doc = parse(text)?;
    let section = doc.section(scope);
    let newline = if text.contains("\r\n") { "\r\n" } else { "\n" };
    let mut candidate = text.to_owned();
    let desired = if let Some(files) = &selection.included_modules {
        Some(("included_modules", files))
    } else if !selection.excluded_modules.is_empty() {
        Some(("excluded_modules", &selection.excluded_modules))
    } else {
        None
    };
    let Some(section) = section else {
        if let Some((key, files)) = desired {
            if !candidate.is_empty() && !candidate.ends_with('\n') {
                candidate.push_str(newline);
            }
            candidate.push_str(&format!(
                "{}{newline}{key} = {}{newline}",
                super::edit::header(scope),
                serde_json::to_string(files).unwrap()
            ));
        }
        return checked(candidate, scope, selection);
    };

    let old = section.get_ref();
    let mut existing = [
        ("included_modules", old.included_modules.as_ref()),
        ("excluded_modules", old.excluded_modules.as_ref()),
    ]
    .into_iter()
    .filter_map(|(key, value)| value.map(|v| (key, v)))
    .collect::<Vec<_>>();
    existing.sort_by_key(|(_, v)| std::cmp::Reverse(v.span().start));
    let header = section.span().start;
    if existing.is_empty() {
        if let Some((key, files)) = desired {
            if !text[header..].starts_with('[') {
                return Err("Use a separate table before adding picker settings.".into());
            }
            let line = format!("{key} = {}{newline}", serde_json::to_string(files).unwrap());
            if let Some(end) = text[header..].find('\n') {
                candidate.insert_str(header + end + 1, &line);
            } else {
                candidate.push_str(newline);
                candidate.push_str(&line);
            }
        }
    } else {
        // When changing modes, replace the key in place to retain its comment.
        let single = existing.len() == 1;
        for (key, value) in existing {
            let span = value.span();
            let start = text[..span.start].rfind('\n').map_or(0, |i| i + 1);
            let prefix = &text[start..span.start];
            let replacement = desired.filter(|(name, _)| single || *name == key);
            if replacement == Some((key, value.get_ref())) {
                continue;
            }
            if text[span.clone()].contains('#') {
                return Err(
                    "Edit picker membership manually to preserve comments inside the list.".into(),
                );
            }
            if prefix.trim_end().strip_suffix('=').map(str::trim) != Some(key) {
                return Err(
                    "Use a separate unquoted picker setting to preserve this declaration.".into(),
                );
            }
            if let Some((name, files)) = replacement {
                candidate.replace_range(span, &serde_json::to_string(files).unwrap());
                if name != key {
                    let at = start + prefix.find(key).unwrap();
                    candidate.replace_range(at..at + key.len(), name);
                }
            } else {
                let end = text[span.end..]
                    .find('\n')
                    .map_or(text.len(), |i| span.end + i + 1);
                let tail = &text[span.end..end];
                if let Some(comment) = tail.find('#') {
                    candidate
                        .replace_range(start + prefix.find(key).unwrap()..span.end + comment, "");
                } else {
                    candidate.replace_range(start..end, "");
                }
            }
        }
        // A generated, otherwise empty table can disappear with its last setting.
        // Preserve manual headers with comments, and every following table.
        if desired.is_none() {
            let heading = format!("{}{newline}", super::edit::header(scope));
            if candidate[header..] == heading {
                candidate.truncate(header);
            }
        }
    }
    checked(candidate, scope, selection)
}

fn checked(candidate: String, scope: &str, selection: &ModuleSelection) -> Result<String, String> {
    if module_selection(&candidate, scope)? != *selection {
        return Err("Check the picker settings before applying these changes.".into());
    }
    Ok(candidate)
}

#[cfg(test)]
mod planning {
    use super::*;

    #[test]
    fn sparse_choices_restore_automatic_and_keep_unrelated_bytes() {
        let unrelated = "# settings\r\n[project]\r\nlayout = 'grid'\r\n";
        let empty = ModuleSelection {
            included_modules: Some(vec![]),
            ..Default::default()
        };
        let changed = plan_selection(unrelated, "project:", &empty).unwrap();
        assert_eq!(
            changed,
            format!("{unrelated}[packages.\"project\"]\r\nincluded_modules = []\r\n")
        );
        assert!(!membership(&changed).unwrap().allows("project/sub/a.py"));
        assert_eq!(
            plan_selection(&changed, "project:", &ModuleSelection::default()).unwrap(),
            unrelated
        );
        let changed = plan_selection("", "project", &empty).unwrap();
        assert_eq!(
            plan_selection(&changed, "project", &ModuleSelection::default()).unwrap(),
            ""
        );
        let changed = plan_selection(unrelated, "project", &empty).unwrap();
        assert_eq!(
            plan_selection(&changed, "project", &ModuleSelection::default()).unwrap(),
            unrelated
        );
    }

    #[test]
    fn picker_edits_preserve_comments_and_refuse_lossy_changes() {
        let old = "[packages.tools] # settings\n  included_modules=[] # start here\n[project]\norder=[]\n";
        let exclude = ModuleSelection {
            excluded_modules: vec!["tools/a.py".into()],
            ..Default::default()
        };
        let changed = plan_selection(old, "tools", &exclude).unwrap();
        assert_eq!(
            changed,
            old.replace("included_modules=[]", "excluded_modules=[\"tools/a.py\"]")
        );
        assert_eq!(
            plan_selection(&changed, "tools", &ModuleSelection::default()).unwrap(),
            old.replace("included_modules=[] ", "")
        );
        let commented = "[project]\nincluded_modules = [\n # keep\n]\n";
        assert!(plan_selection(commented, "project", &exclude).is_err());
        assert!(plan_selection(old, "other", &exclude).is_err());
        assert!(plan_selection(old, "file.py", &exclude).is_err());
    }
}
