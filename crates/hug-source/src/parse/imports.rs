//! Conservative local file candidates for the reload supervisor. Python
//! decides what actually loads. No filesystem or import-system access here.

use ruff_python_ast::Stmt;
use std::{
    collections::BTreeSet,
    path::{Component, Path, PathBuf},
};

const LIMIT: usize = 1024;
// A long first identifier can otherwise be copied into every later candidate.
const MAX_PATH_BYTES: usize = 4096;

/// Analyze direct module-level imports relative to the worker's import root.
/// Include missing candidates so creating a module can repair a failed import.
/// The supervisor must still check for symlinks before reading any path.
pub fn local_imports(text: &str, module: &Path) -> Result<Vec<PathBuf>, String> {
    let module = module.strip_prefix(".").unwrap_or(module);
    if module.extension().is_none_or(|ext| ext != "py")
        || module
            .components()
            .any(|component| !matches!(component, Component::Normal(_)))
        || module.as_os_str().len() > MAX_PATH_BYTES
        || module.as_os_str().as_encoded_bytes().contains(&0)
    {
        return Err("Expected a project-relative Python module path for reload.".into());
    }
    let Ok(parsed) = ruff_python_parser::parse_module(text) else {
        // Let the worker report the syntax error. Keep watching the source.
        return Ok(Vec::new());
    };
    let mut files = Candidates::default();
    for statement in &parsed.syntax().body {
        match statement {
            Stmt::Import(import) => {
                for alias in &import.names {
                    files.extend(Path::new(""), &alias.name)?;
                }
            }
            Stmt::ImportFrom(import) => {
                let mut base = PathBuf::new();
                if import.level > 0 {
                    // One dot means the current package, two its parent.
                    let Some(package) = module
                        .ancestors()
                        .nth(import.level as usize)
                        .filter(|path| !path.as_os_str().is_empty())
                    else {
                        continue;
                    };
                    for part in package.components() {
                        base.push(part);
                        files.add(base.join("__init__.py"))?;
                    }
                }
                if let Some(name) = &import.module {
                    base = files.extend(&base, name)?;
                }
                // A name may denote an attribute or a submodule. Follow the
                // latter possibility without guessing what a star exports.
                for alias in &import.names {
                    if alias.name.as_str() != "*" {
                        files.extend(&base, &alias.name)?;
                    }
                }
            }
            _ => {}
        }
    }
    Ok(files.0.into_iter().collect())
}

#[derive(Default)]
struct Candidates(BTreeSet<PathBuf>);

impl Candidates {
    fn add(&mut self, path: PathBuf) -> Result<(), String> {
        if path.as_os_str().len() > MAX_PATH_BYTES {
            return Err("A local import candidate exceeds 4096 bytes.".into());
        }
        self.0.insert(path);
        if self.0.len() > LIMIT {
            return Err("More than 1024 local import candidates in one Python module.".into());
        }
        Ok(())
    }

    fn extend(&mut self, base: &Path, dotted: &str) -> Result<PathBuf, String> {
        let mut path = base.to_path_buf();
        for part in dotted.split('.') {
            if part.is_empty() || part.contains(['/', '\\', ':', '\0']) {
                return Err("Invalid Python import path.".into());
            }
            path.push(part);
            self.add(path.with_extension("py"))?;
            self.add(path.join("__init__.py"))?;
        }
        Ok(path)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn assert_files(module: &str, source: &str, expected: &[&str]) {
        let mut paths = expected.iter().map(PathBuf::from).collect::<Vec<_>>();
        paths.sort();
        assert_eq!(local_imports(source, Path::new(module)).unwrap(), paths);
    }

    #[test]
    fn absolute_candidates_include_prefixes_and_ignore_aliases() {
        let text = "import x.y as other, x\nfrom x.y import (z as first, z)\nfrom x import *";
        assert_files(
            "pkg/app.py",
            text,
            &[
                "x.py",
                "x/__init__.py",
                "x/y.py",
                "x/y/__init__.py",
                "x/y/z.py",
                "x/y/z/__init__.py",
            ],
        );
    }

    #[test]
    fn dots_are_relative_to_the_module_package() {
        for file in ["pkg/sub/app.py", "pkg/sub/__init__.py"] {
            assert_files(
                file,
                "from . import a\nfrom ..x import z as other\nfrom ...outside import surprise",
                &[
                    "pkg/__init__.py",
                    "pkg/sub/__init__.py",
                    "pkg/sub/a.py",
                    "pkg/sub/a/__init__.py",
                    "pkg/x.py",
                    "pkg/x/__init__.py",
                    "pkg/x/z.py",
                    "pkg/x/z/__init__.py",
                ],
            );
        }
        assert_files("app.py", "from . import a\nfrom .. import b", &[]);
        assert_files("./app.py", "from . import a", &[]);
        assert_files(
            "pkg/app.py",
            "from .. import a\nimport b",
            &["b.py", "b/__init__.py"],
        );
    }

    #[test]
    fn only_direct_statements_produce_candidates() {
        assert_files(
            "app.py",
            r#"
import café
"import text"
# from comment import x
__import__("unseen")
if condition:
    from optional import thing
def delayed():
    import inner
class Registry:
    import nested
"#,
            &["café.py", "café/__init__.py"],
        );
        assert_files("app.py", "import seen\ndef broken(", &[]);
    }

    #[test]
    fn reject_paths_outside_the_import_root() {
        for file in ["/absolute.py", "../app.py", "pkg/../app.py", "app.txt", ""] {
            assert!(local_imports("from . import child", Path::new(file)).is_err());
        }
    }

    #[test]
    fn bound_unique_candidates_and_repeated_long_prefixes() {
        let module = Path::new("app.py");
        let mut text = String::new();
        for i in 0..512 {
            text.push_str(&format!("import lib{i}\n"));
        }
        text.push_str("import lib0 as again\n");
        assert_eq!(local_imports(&text, module).unwrap().len(), 1024);
        text.push_str("import extra");
        assert!(local_imports(&text, module).unwrap_err().contains("1024"));
        let long = format!("from {} import a,b,c", "x".repeat(MAX_PATH_BYTES));
        assert!(local_imports(&long, module).is_err());
    }
}
