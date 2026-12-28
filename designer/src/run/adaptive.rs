//! Explicitly trusted local module launches from an adaptive overview.
//! A saved file may contain several tools. Review the visible forms
//! and bind it to the same source and package revision as the CLI.
use super::{installation, nonce, Runner, Running, Surface, STALE, TTL};
use hug_source::adaptive;
use serde_json::{json, Value};
use sha2::{Digest, Sha256};
use std::{
    io::{self, Read},
    path::{Path, PathBuf},
    time::Instant,
};

pub(super) struct Approval {
    token: String,
    issued: Instant,
    file: String,
    root: PathBuf,
    module: adaptive::ReviewedModule,
    surface: Surface,
    functions: Vec<String>,
    focus: Option<super::Focus>,
    dependencies: Option<Imports>,
}

const IMPORTS: &str =
    "Check that direct project imports are readable, regular Python files and reopen the module.";
const CHANGED: &str =
    "A local import changed. Reopen the module and review the saved dependencies again.";

// The CLI revision covers the selected module and its package initializers.
// Seal direct import candidates in the same inventory already checked for
// authored pages. Do not discover extra files for explicit file launches.
type Imports = Vec<(PathBuf, [u8; 32])>;

fn directory_imports(root: &Path, source: &Path) -> Result<Imports, String> {
    let files = adaptive::files(root).map_err(|_| STALE)?;
    for path in &files {
        if hug_source::has_page_declaration(path).map_err(|_| STALE)? {
            return Err("An authored page was found. Refresh the project and review its application instead.".into());
        }
    }
    if files.binary_search_by(|f| f.as_path().cmp(source)).is_err() {
        return Err(STALE.into());
    }
    // As in adaptive::review, a namespace directory becomes the base
    // for the regular package (or standalone file) below it.
    let mut base = source.parent().ok_or(STALE)?;
    while base != root && files.binary_search(&base.join("__init__.py")).is_ok() {
        base = base.parent().ok_or(STALE)?;
    }
    let relative = source.strip_prefix(base).map_err(|_| STALE)?;
    let text = super::Snapshot::read(source)?.source_bytes()?;
    let text =
        std::str::from_utf8(&text).map_err(|_| "Use UTF-8 Python to review project imports.")?;
    let mut imports = Vec::new();
    for candidate in hug_source::local_imports(text, relative)? {
        let path = base.join(&candidate);
        if path == source || files.binary_search(&path).is_err() {
            continue;
        }
        if path.canonicalize().as_ref().ok() != Some(&path) {
            return Err(IMPORTS.into());
        }
        let file = hug_core::companion::open(&path).map_err(|_| IMPORTS)?;
        let meta = file.metadata().map_err(|_| IMPORTS)?;
        if !meta.is_file() {
            return Err(IMPORTS.into());
        }
        let mut digest = Sha256::new();
        let size = io::copy(&mut file.take(meta.len().saturating_add(1)), &mut digest)
            .map_err(|_| IMPORTS)?;
        if size != meta.len() {
            return Err(CHANGED.into());
        }
        imports.push((candidate, digest.finalize().into()));
    }
    Ok(imports)
}

impl Approval {
    fn verify(&self) -> Result<(), String> {
        if let Some(expected) = &self.dependencies {
            if &directory_imports(&self.root, &self.module.path)? != expected {
                return Err(CHANGED.into());
            }
        }
        let current = adaptive::review(&self.root, &self.module.module)?;
        if current.revision != self.module.revision || current.path != self.module.path {
            return Err(STALE.into());
        }
        Ok(())
    }

    fn describe(&self) -> Value {
        let mut data = json!({"file":self.file,"name":self.module.module,"kind":self.surface.kind(),"functions":self.functions,"route":"/"});
        if let Some(focus) = &self.focus {
            data["focus"] = json!(focus);
        }
        data
    }
}

impl Runner {
    pub(crate) fn module_review(
        &mut self,
        root: &Path,
        file: &str,
        surface: Surface,
        expected: &[String],
        directory: bool,
        selection: (Option<&str>, Option<super::Focus>),
    ) -> Result<Value, String> {
        let (visual_revision, focus) = selection;
        self.reap()?;
        self.module = None;
        self.browser = None;
        self.review = None;
        self.example = None;
        self.interfaces = None;
        if self.running.is_some() {
            return Err("Stop the current application before starting another.".into());
        }
        installation(&self.hug)?;
        if surface == Surface::Dev {
            return Err("Choose a desktop or browser application.".into());
        }
        let stem = file
            .strip_suffix(".py")
            .filter(|s| !s.contains('.'))
            .ok_or(STALE)?;
        let module = adaptive::review(root, &stem.replace('/', "."))?;
        if visual_revision.is_some_and(|id| {
            id != module.revision
                || !matches!(surface, Surface::FlutterWeb | Surface::FlutterNative)
        }) {
            return Err(STALE.into());
        }
        let (mut symbols, page) = adaptive::module(&module.path).map_err(|_| STALE)?;
        if module.path != root.join(file) || page {
            return Err(STALE.into());
        }

        for symbol in &mut symbols {
            if symbol.path != module.path || !symbol.authored_surfaces.is_empty() {
                return Err("Open the authored application to review its registrations.".into());
            }
            if let Some(line) = symbol.placeholder_line.filter(|_| symbol.public) {
                return Err(super::placeholder(file, &symbol.name, line));
            }
            symbol.path = PathBuf::from(file);
        }
        let bytes = crate::transaction::read_layout(root)?.unwrap_or_default();
        let text = std::str::from_utf8(&bytes).map_err(|_| STALE)?;
        let visual = adaptive::visual::describe(&symbols, text, file)?;
        let (plan, origins) =
            adaptive::settings::resolve_model(adaptive::project(&symbols), text, file, true)?;
        let sections = adaptive::sections(&plan, &origins.organization);
        let functions: Vec<_> = adaptive::visual::visible(&visual, file, &sections)
            .into_iter()
            .flat_map(|s| s.names)
            .collect();
        let dependencies = directory
            .then(|| directory_imports(root, &module.path))
            .transpose()?;
        let content_only = matches!(surface, Surface::FlutterNative | Surface::FlutterWeb)
            && visual.design != adaptive::visual::Design::default();
        if (functions.is_empty() && !content_only)
            || functions != expected
            || adaptive::review(root, &module.module)?.revision != module.revision
        {
            return Err(STALE.into());
        }
        if let Some(item) = &focus {
            if visual_revision.is_none() {
                return Err(STALE.into());
            }
            item.verify(file, &symbols, &functions, &visual)?;
        }
        let approval = Approval {
            focus,
            token: nonce()?,
            issued: Instant::now(),
            root: root.into(),
            file: file.into(),
            module,
            surface,
            functions,
            dependencies,
        };
        let mut result = approval.describe();
        let coverage = match &approval.dependencies {
            Some(imports) => format!(
                "hug studio rechecks direct top-level Python import candidates in the project inventory ({} files). Nested, conditional, transitive, dynamic and external imports can still change.",
                imports.len()
            ),
            None => "For a single file, hug studio does not track changes in imported modules.".into(),
        };
        result["review"] = json!(format!(
            "Opening imports saved Python, package initializers and dependencies. This can read or change files, use the network or start programs with your permissions. {coverage}"
        ));
        result["approval"] = json!(approval.token);
        if visual_revision.is_some() {
            result["visual_revision"] = json!(approval.module.revision);
        }
        self.module = Some(approval);
        Ok(result)
    }

    pub(crate) fn module_start(
        &mut self,
        file: &str,
        approval: &str,
        trust: bool,
    ) -> Result<Value, String> {
        let a = self.module.take().ok_or(STALE)?;
        self.reap()?;
        if !trust
            || approval != a.token
            || file != a.file
            || a.issued.elapsed() >= TTL
            || self.running.is_some()
        {
            return Err(STALE.into());
        }
        a.verify()?;
        let mut cmd = a.surface.form_command(&self.hug, &a.root)?;
        cmd.args(["--project-review", &a.module.revision]);
        if let Some(focus) = &a.focus {
            focus.append(&mut cmd);
        }
        cmd.arg(&a.file);
        let run = Running::spawn(cmd, a.describe(), a.surface.kind(), None)?;
        let details = run.details.clone();
        self.running = Some(run);
        Ok(details)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::fs;

    fn approval(root: &Path, name: &str) -> Approval {
        let module = adaptive::review(root, name).unwrap();
        Approval {
            token: "reviewed".into(),
            issued: Instant::now(),
            file: format!("{}.py", name.replace('.', "/")),
            root: root.into(),
            dependencies: Some(directory_imports(root, &module.path).unwrap()),
            module,
            surface: Surface::FlutterWeb,
            functions: vec!["quote".into()],
            focus: None,
        }
    }

    #[test]
    fn recheck_only_direct_project_imports_before_module_launch() {
        let dir = tempfile::tempdir().unwrap();
        let root = dir.path().canonicalize().unwrap();
        fs::write(
            root.join("app.py"),
            "from prices import rate\ndef quote(n: int): return rate * n\n",
        )
        .unwrap();
        let prices = root.join("prices.py");
        let moved = root.join("others.py");
        let original = "raise RuntimeError('never import')\nrate = 7\n";
        fs::write(&prices, original).unwrap();
        let a = approval(&root, "app");
        fs::write(root.join("unrelated.py"), "rate = 8\n").unwrap();
        a.verify().unwrap();
        fs::write(&prices, original.replace("7", "8")).unwrap();
        assert_eq!(a.verify().unwrap_err(), CHANGED);
        fs::write(&prices, original).unwrap();
        a.verify().unwrap();
        fs::rename(&prices, &moved).unwrap();
        assert_eq!(a.verify().unwrap_err(), CHANGED);
        let absent = approval(&root, "app");
        fs::rename(&moved, &prices).unwrap();
        assert_eq!(absent.verify().unwrap_err(), CHANGED);
        a.verify().unwrap();
        fs::remove_file(&prices).unwrap();
        assert_eq!(a.verify().unwrap_err(), CHANGED);
        let mut runner = Runner::new(Path::new("unavailable"));
        runner.module = Some(a);
        assert_eq!(
            runner.module_start("app.py", "reviewed", true).unwrap_err(),
            CHANGED
        );
        assert!(runner.running.is_none() && runner.module.is_none());
        fs::write(&prices, original).unwrap();
        assert_eq!(
            runner.module_start("app.py", "reviewed", true).unwrap_err(),
            STALE
        );
        approval(&root, "app").verify().unwrap();
    }

    #[test]
    fn nested_imports_are_outside_the_top_level_check() {
        let dir = tempfile::tempdir().unwrap();
        let root = dir.path().canonicalize().unwrap();
        let source = root.join("app.py");
        fs::write(&source, "try:\n    import regional\nexcept ImportError:\n    pass\ndef quote(n: int):\n    from prices import rate\n    return rate * n\n").unwrap();
        for name in ["prices.py", "regional.py"] {
            fs::write(root.join(name), "raise RuntimeError('never import')\n").unwrap();
        }
        assert!(directory_imports(&root, &source).unwrap().is_empty());
    }

    #[test]
    fn resolve_relative_imports_under_namespace_base() {
        let dir = tempfile::tempdir().unwrap();
        let root = dir.path().canonicalize().unwrap();
        let pkg = root.join("tools/sales");
        fs::create_dir_all(&pkg).unwrap();
        fs::write(pkg.join("__init__.py"), "").unwrap();
        fs::write(
            pkg.join("app.py"),
            "from .prices import rate\nimport discounts\ndef quote(n: int): return rate * n\n",
        )
        .unwrap();
        fs::write(pkg.join("prices.py"), "rate = 7\n").unwrap();
        let a = approval(&root, "tools.sales.app");
        fs::write(root.join("discounts.py"), "rate = 6\n").unwrap();
        a.verify().unwrap();
        fs::write(pkg.join("prices.py"), "rate = 8\n").unwrap();
        assert_eq!(a.verify().unwrap_err(), CHANGED);
        fs::write(pkg.join("prices.py"), "rate = 7\n").unwrap();
        fs::write(root.join("tools/discounts.py"), "rate = 6\n").unwrap();
        assert_eq!(a.verify().unwrap_err(), CHANGED);
    }
}
