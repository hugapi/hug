//! Offline import preflight for standalone entry points. The worker loads
//! the entry by path but Python resolves each generated sibling import.
use crate::{entry::Imports, Workspace};
use ruff_python_ast::{
    visitor::{self, Visitor},
    Stmt,
};

// The boot interpreter and Hug itself can populate sys.modules before the
// project directory reaches sys.path. This covers startup dependencies,
// not every standard-library module or every possible environment.
fn reserved(stem: &str) -> bool {
    const BOOTSTRAP: &[&str] = &[
        "abc",
        "atexit",
        "builtins",
        "codecs",
        "encodings",
        "errno",
        "faulthandler",
        "gc",
        "genericpath",
        "io",
        "itertools",
        "marshal",
        "nt",
        "ntpath",
        "os",
        "posix",
        "posixpath",
        "pwd",
        "runpy",
        "site",
        "stat",
        "sys",
        "time",
        "winreg",
        "zipimport",
    ];
    const WORKER: &[&str] = &[
        "annotationlib",
        "asyncio",
        "collections",
        "contextlib",
        "contextvars",
        "dataclasses",
        "datetime",
        "enum",
        "functools",
        "hug",
        "importlib",
        "inspect",
        "json",
        "math",
        "pathlib",
        "threading",
        "types",
        "typing",
    ];
    BOOTSTRAP
        .iter()
        .chain(WORKER)
        .any(|name| name.eq_ignore_ascii_case(stem))
}

/// A native extension or package initializer can win over a sibling .py.
/// Compare case-insensitively to avoid planning host-dependent identities.
pub(super) fn ambiguous(files: &Workspace, stem: &str) -> bool {
    if reserved(stem) {
        return true;
    }
    let expected = format!("{stem}.py");
    files.keys().any(|key| {
        if key == &expected {
            return false;
        }
        let (module, file) = match key.split_once(['/', '\\']) {
            Some((dir, file)) if !file.contains(['/', '\\']) => (dir, file),
            Some(_) => return false,
            None => ("", key.as_str()),
        };
        let Some((base, suffix)) = file.split_once('.') else {
            return false;
        };
        let native = suffix
            .rsplit('.')
            .next()
            .is_some_and(|ext| ext.eq_ignore_ascii_case("so") || ext.eq_ignore_ascii_case("pyd"));
        if module.is_empty() {
            base.eq_ignore_ascii_case(stem) && (suffix.eq_ignore_ascii_case("py") || native)
        } else {
            module.eq_ignore_ascii_case(stem)
                && base.eq_ignore_ascii_case("__init__")
                && (suffix.eq_ignore_ascii_case("py")
                    || suffix.eq_ignore_ascii_case("pyc")
                    || native)
        }
    })
}

pub(super) fn check(files: &Workspace, entry: &str, imports: &Imports) -> Result<(), String> {
    if !files.contains_key(&format!("{entry}.py")) && ambiguous(files, entry) {
        return Err(format!(
            "Choose a distinct entry name. {entry}.py could shadow an existing module."
        ));
    }
    for module in imports.keys() {
        if ambiguous(files, module) {
            return Err(format!("Python may resolve {module} to a different module. Rename {module}.py or resolve the conflicting import before generating this page."));
        }
        let source = files
            .get(&format!("{module}.py"))
            .ok_or("Supply the selected sibling source.")?;
        let parsed = ruff_python_parser::parse_module(source)
            .map_err(|_| "Review the selected sibling syntax.")?;
        if parsed
            .syntax()
            .body
            .iter()
            .any(|s| matches!(s, Stmt::ImportFrom(i) if i.level > 0))
        {
            return Err(format!("{module}.py uses a package-relative import. Select a standalone module or keep package composition in Python."));
        }
        let mut review = ImportsEntry {
            entry,
            found: false,
        };
        review.visit_body(&parsed.syntax().body);
        if review.found {
            return Err(format!("{module}.py imports {entry}. Choose a different page module to avoid shadowing or importing the entry twice."));
        }
    }
    Ok(())
}

struct ImportsEntry<'a> {
    entry: &'a str,
    found: bool,
}

impl<'a> Visitor<'a> for ImportsEntry<'_> {
    fn visit_stmt(&mut self, stmt: &'a Stmt) {
        let matches = |module: &str| {
            module
                .split('.')
                .next()
                .is_some_and(|name| name.eq_ignore_ascii_case(self.entry))
        };
        match stmt {
            Stmt::Import(i) => {
                self.found |= i.names.iter().any(|alias| matches(alias.name.as_str()))
            }
            Stmt::ImportFrom(i) => {
                self.found |= i.level == 0 && i.module.as_ref().is_some_and(|m| matches(m.as_str()))
            }
            _ if !self.found => visitor::walk_stmt(self, stmt),
            _ => {}
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn worker_startup_imports_are_covered_without_running_python() {
        for source in [
            include_str!("../../../python/hug/_worker.py"),
            include_str!("../../../python/hug/_projection.py"),
            include_str!("../../../python/hug/_registry.py"),
            include_str!("../../../python/hug/_components.py"),
            include_str!("../../../python/hug/_lifespan.py"),
            include_str!("../../../python/hug/_pages.py"),
            include_str!("../../../python/hug/_signatures.py"),
        ] {
            let check = |name: &str| {
                let root = name.split('.').next().unwrap();
                assert!(reserved(root), "Review new startup dependency {root}");
            };
            let parsed = ruff_python_parser::parse_module(source).unwrap();
            for stmt in &parsed.syntax().body {
                match stmt {
                    Stmt::Import(i) => {
                        for alias in &i.names {
                            check(&alias.name)
                        }
                    }
                    Stmt::ImportFrom(i) if i.level == 0 => check(i.module.as_ref().unwrap()),
                    _ => {}
                }
            }
        }
    }
}
