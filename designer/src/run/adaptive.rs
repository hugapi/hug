//! Explicitly trusted local module launches from an adaptive overview.
//! A saved file may contain several tools. Review the visible forms
//! and bind it to the same source and package revision as the CLI.
use super::{child_command, installation, nonce, Runner, Running, Surface, STALE, TTL};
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
    kind: &'static str,
    functions: Vec<String>,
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
        json!({"file":self.file,"name":self.module.module,"kind":self.kind,"functions":self.functions,"route":"/"})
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
    ) -> Result<Value, String> {
        self.reap()?;
        self.module = None;
        self.review = None;
        self.example = None;
        self.interfaces = None;
        if self.running.is_some() {
            return Err("Stop the current application before starting another.".into());
        }
        installation(&self.hug)?;
        let kind = match surface {
            Surface::Native => "native",
            Surface::Web => "web",
            Surface::FlutterNative | Surface::FlutterWeb => {
                return Err(super::flutter::UNSUPPORTED.into())
            }
            Surface::Dev => return Err("Choose a desktop or browser application.".into()),
        };
        let stem = file
            .strip_suffix(".py")
            .filter(|s| !s.contains('.'))
            .ok_or(STALE)?;
        let module = adaptive::review(root, &stem.replace('/', "."))?;
        let (mut symbols, page) = adaptive::module(&module.path).map_err(|_| STALE)?;
        if module.path != root.join(file) || page {
            return Err(STALE.into());
        }

        for symbol in &mut symbols {
            if symbol.path != module.path || !symbol.authored_surfaces.is_empty() {
                return Err("Open the authored application to review its registrations.".into());
            }
            symbol.path = PathBuf::from(file);
        }
        let bytes = crate::transaction::read_layout(root)?.unwrap_or_default();
        let text = std::str::from_utf8(&bytes).map_err(|_| STALE)?;
        let (plan, origins) =
            adaptive::settings::resolve_model(adaptive::project(&symbols), text, file, true)?;
        let functions: Vec<_> = adaptive::sections(&plan, &origins.organization)
            .into_iter()
            .flat_map(|s| s.names)
            .collect();
        if directory {
            check_directory(root)?;
        }
        if functions.is_empty()
            || functions != expected
            || adaptive::review(root, &module.module)?.revision != module.revision
        {
            return Err(STALE.into());
        }
        let approval = Approval {
            token: nonce()?,
            issued: Instant::now(),
            root: root.into(),
            file: file.into(),
            module,
            kind,
            functions,
            directory,
        };
        let mut result = approval.describe();
        result["approval"] = json!(approval.token);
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
        let desktop = a.kind == "native";
        let mut cmd = child_command(&self.hug, &a.root, desktop)?;
        if desktop {
            cmd.arg("ui");
        } else {
            cmd.args(["web", "--no-open"]);
        }
        cmd.args(["--project-review", &verified.revision, &a.file]);
        let run = Running::spawn(cmd, a.describe(), a.kind, None)?;
        let details = run.details.clone();
        self.running = Some(run);
        Ok(details)
    }
}
