//! Explicitly trusted local module launches from an adaptive overview.
//! A saved file may contain several tools. Review the visible forms
//! and bind it to the same source and package revision as the CLI.
use super::{installation, nonce, Runner, Running, Surface, STALE, TTL};
use hug_source::adaptive;
use serde_json::{json, Value};
use std::{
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
}

// A directory overview yields to authored pages, including private ones.
// Module revisions only cover the selected module and its dependencies.
// Explicit file launches keep their narrower discovery scope.
fn check_directory(root: &Path) -> Result<(), String> {
    for path in adaptive::files(root).map_err(|_| STALE)? {
        if hug_source::has_page_declaration(&path).map_err(|_| STALE)? {
            return Err("An authored page was found. Refresh the project and review its application instead.".into());
        }
    }
    Ok(())
}

impl Approval {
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
        if directory {
            check_directory(root)?;
        }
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
        };
        let mut result = approval.describe();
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
        if a.directory {
            check_directory(&a.root)?;
        }
        let verified = adaptive::review(&a.root, &a.module.module)?;
        if verified.revision != a.module.revision || verified.path != a.module.path {
            return Err(STALE.into());
        }
        let mut cmd = a.surface.form_command(&self.hug, &a.root)?;
        cmd.args(["--project-review", &verified.revision]);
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
