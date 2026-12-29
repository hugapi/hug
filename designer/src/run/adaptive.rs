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
    directory: bool,
    dependencies: Imports,
}

const IMPORTS: &str =
    "Check that direct project imports are readable, regular Python files and reopen the module.";
const CHANGED: &str =
    "A local import changed. Reopen the module and review the saved dependencies again.";

// The CLI revision covers the selected module and its package initializers.
// Seal direct import candidates in the same inventory already checked for
// authored pages. For explicit files follow only exact import candidates,
// without listing the folder or inspecting unrelated applications.
type Imports = Vec<(PathBuf, [u8; 32])>;

fn inventory(root: &Path, source: &Path) -> Result<Vec<PathBuf>, String> {
    let files = adaptive::files(root).map_err(|_| STALE)?;
    for path in &files {
        if hug_source::has_page_declaration(path).map_err(|_| STALE)? {
            return Err("An authored page was found. Refresh the project and review its application instead.".into());
        }
    }
    if files.binary_search_by(|f| f.as_path().cmp(source)).is_err() {
        return Err(STALE.into());
    }
    Ok(files)
}

fn local_candidate(base: &Path, candidate: &Path) -> Result<bool, String> {
    let mut path = base.to_path_buf();
    let target = base.join(candidate);
    for part in candidate.components() {
        let std::path::Component::Normal(name) = part else {
            return Err(IMPORTS.into());
        };
        path.push(name);
        let meta = match path.symlink_metadata() {
            Err(e) if e.kind() == io::ErrorKind::NotFound => return Ok(false),
            result => result.map_err(|_| IMPORTS)?,
        };
        if meta.is_symlink() || path.canonicalize().as_ref().ok() != Some(&path) {
            return Err(IMPORTS.into());
        }
        if path == target {
            return meta.is_file().then_some(true).ok_or_else(|| IMPORTS.into());
        }
        if !meta.is_dir() {
            return Ok(false);
        }
        if matches!(name.to_str(), Some("node_modules" | "build" | "dist"))
            || path.join("pyvenv.cfg").try_exists().map_err(|_| IMPORTS)?
        {
            return Err(IMPORTS.into());
        }
    }
    Err(IMPORTS.into())
}

fn direct_imports(root: &Path, source: &Path, directory: bool) -> Result<Imports, String> {
    let files = directory.then(|| inventory(root, source)).transpose()?;
    // As in adaptive::review, a namespace directory becomes the base
    // for the regular package (or standalone file) below it.
    let mut base = source.parent().ok_or(STALE)?;
    while base != root
        && files
            .as_ref()
            .is_some_and(|files| files.binary_search(&base.join("__init__.py")).is_ok())
    {
        base = base.parent().ok_or(STALE)?;
    }
    let relative = source.strip_prefix(base).map_err(|_| STALE)?;
    let text = super::Snapshot::read(source)?.source_bytes()?;
    let text =
        std::str::from_utf8(&text).map_err(|_| "Use UTF-8 Python to review project imports.")?;
    let mut imports = Vec::new();
    let mut remaining = 8 * 1024 * 1024;
    for candidate in hug_source::local_imports(text, relative)? {
        let path = base.join(&candidate);
        let present = match &files {
            Some(files) => files.binary_search(&path).is_ok(),
            None => local_candidate(base, &candidate)?,
        };
        if path == source || !present {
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
        if !directory {
            if meta.len() > remaining.min(2 * 1024 * 1024) {
                return Err("Direct imports exceed the single-file review limit. Open the project directory instead.".into());
            }
            remaining -= meta.len();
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
        if direct_imports(&self.root, &self.module.path, self.directory)? != self.dependencies {
            return Err(CHANGED.into());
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
        if matches!(surface, Surface::Dev | Surface::Terminal) {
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
        let dependencies = direct_imports(root, &module.path, directory)?;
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
            directory,
            dependencies,
        };
        let mut result = approval.describe();
        let scope = if directory {
            "in the project inventory"
        } else {
            "beside the selected file"
        };
        let coverage = format!(
            "hug studio rechecks direct top-level Python import candidates {scope} ({} files). Nested, conditional, transitive, dynamic and external imports can still change.",
            approval.dependencies.len()
        );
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
            directory: true,
            dependencies: direct_imports(root, &module.path, true).unwrap(),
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
    fn selected_file_tracks_only_direct_candidates() {
        let dir = tempfile::tempdir().unwrap();
        let root = dir.path().canonicalize().unwrap();
        let source = root.join("app.py");
        fs::write(
            &source,
            "from prices import rate\nfrom stock import items\ndef quote(n:int): return n*rate\n",
        )
        .unwrap();
        let mut a = approval(&root, "app");
        a.directory = false;
        a.dependencies = direct_imports(&root, &source, false).unwrap();
        fs::write(
            root.join("unrelated.py"),
            "import hug\n@hug.page('/')\ndef page(): pass\n",
        )
        .unwrap();
        a.verify().unwrap();
        let prices = root.join("prices.py");
        fs::write(&prices, "raise RuntimeError('never imported')\nrate=2\n").unwrap();
        assert_eq!(a.verify().unwrap_err(), CHANGED);
        a.dependencies = direct_imports(&root, &source, false).unwrap();
        fs::write(&prices, "rate=3\n").unwrap();
        assert_eq!(a.verify().unwrap_err(), CHANGED);
        a.dependencies = direct_imports(&root, &source, false).unwrap();
        let stock = root.join("stock");
        fs::create_dir(&stock).unwrap();
        fs::write(stock.join("items.py"), "value=0").unwrap();
        assert_eq!(a.verify().unwrap_err(), CHANGED);
        a.dependencies = direct_imports(&root, &source, false).unwrap();
        fs::write(stock.join("__init__.py"), "").unwrap();
        assert_eq!(a.verify().unwrap_err(), CHANGED);
    }

    #[cfg(unix)]
    #[test]
    fn selected_file_refuses_linked_import_candidates() {
        let dir = tempfile::tempdir().unwrap();
        let root = dir.path().canonicalize().unwrap();
        let source = root.join("app.py");
        fs::write(&source, "import stock.items\n").unwrap();
        fs::create_dir(root.join("other")).unwrap();
        std::os::unix::fs::symlink(root.join("other"), root.join("stock")).unwrap();
        assert_eq!(direct_imports(&root, &source, false).unwrap_err(), IMPORTS);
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
        assert!(direct_imports(&root, &source, true).unwrap().is_empty());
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
