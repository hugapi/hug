//! A library selection binds a single form to a reviewed source origin.
use super::{child_command, installation, nonce, Runner, Running, Surface, TTL};
use crate::library::{Library, Plan};
use serde_json::{json, Value};
use std::{collections::BTreeMap, time::Instant};

const STALE: &str = "Refresh the library and review this function again before running.";
const REVIEW: &str = "Starting this form imports the selected library and its dependencies. Importing can change files, use the network or access your account. Submitting calls the selected function. Trust the code and its source before continuing. The worker checks the live signature. Type choices apply only to this run.";

pub(super) struct Approval {
    plan: Plan,
    module: String,
    name: String,
    revision: String,
    kind: &'static str,
    types: BTreeMap<String, String>,
    token: String,
    issued: Instant,
}

impl Runner {
    pub fn review_library(
        &mut self,
        lib: &Library,
        module: String,
        name: String,
        revision: String,
        surface: Surface,
        types: BTreeMap<String, String>,
    ) -> Result<Value, String> {
        self.library = None;
        self.reap()?;
        if self.running.is_some() {
            return Err("Stop the current application before starting another.".into());
        }
        let kind = match surface {
            Surface::Native => "native",
            Surface::Web => "web",
            Surface::Dev => {
                return Err("Choose desktop or web for a single library function.".into())
            }
        };
        installation(&self.hug)?;
        let plan = lib.plan(&module, &name, &revision, &types)?;
        let token = nonce()?;
        let response = json!({"approval":token,"review":REVIEW,"kind":kind,"source":plan.kind,"target":plan.target,"origin":plan.origin,"types":types});
        self.library = Some(Box::new(Approval {
            plan,
            module,
            name,
            revision,
            kind,
            types,
            token,
            issued: Instant::now(),
        }));
        Ok(response)
    }

    pub fn run_library(
        &mut self,
        lib: &Library,
        token: &str,
        trust: bool,
    ) -> Result<Value, String> {
        let a = self.library.take().ok_or(STALE)?;
        if !trust || token != a.token || a.issued.elapsed() >= TTL || self.running.is_some() {
            return Err(STALE.into());
        }
        let plan = lib.plan(&a.module, &a.name, &a.revision, &a.types)?;
        if plan != a.plan {
            return Err(STALE.into());
        }
        let native = a.kind == "native";
        let mut cmd = child_command(
            &self.hug,
            &std::env::current_dir().map_err(|_| STALE)?,
            native,
        )?;
        if native {
            cmd.arg("ui");
        } else {
            cmd.args(["web", "--no-open"]);
        }
        cmd.arg("--library-root").arg(&plan.root).args([
            "--trust-library",
            "--library-review",
            &plan.receipt,
            &plan.target,
        ]);
        for (name, ty) in &a.types {
            cmd.arg("--type").arg(format!("{name}={ty}"));
        }
        let details = json!({"kind":a.kind,"target":plan.target,"origin":plan.origin});
        let run = Running::spawn(cmd, details, a.kind, None)?;
        let result = run.details.clone();
        self.running = Some(run);
        Ok(result)
    }
}

// A bound form records the import spelling, not a durable identity.
#[derive(PartialEq)]
pub(super) struct Import {
    pub label: String,
    receipt: String,
}
pub(super) fn imports(
    source: &std::path::Path,
    hug: &std::path::Path,
) -> Result<Vec<Import>, String> {
    use hug_source::library::{self, Root};
    use std::collections::BTreeSet;
    const CHANGED:&str="Cannot verify a library import. Check the selected interpreter, local names and function signature before running.";
    let snapshot = super::Snapshot::read(source)?;
    let bytes = snapshot.source_bytes()?;
    if !bytes.windows(b"library".len()).any(|w| w == b"library") {
        return Ok(vec![]);
    }
    let file = source.file_name().and_then(|s| s.to_str()).ok_or(CHANGED)?;
    let text = std::str::from_utf8(&bytes).map_err(|_| CHANGED)?;
    let project = source.parent().ok_or(CHANGED)?;
    let (_, files) = super::pages::workspace(source, &snapshot)?;
    let names = crate::library_workspace::targets(file, text, &files)?;
    if names.is_empty() {
        return Ok(vec![]);
    }
    let (_, python) = installation(hug)?;
    let mut roots = vec![Root {
        path: project.to_owned(),
        kind: "project",
    }];
    roots.extend(
        library::roots(&python)?
            .into_iter()
            .filter(|r| r.path != project),
    );
    let mut imports = vec![];

    for target in names {
        let mut matches = roots.iter().filter_map(|root| {
            library::focused(&root.path, &target)
                .ok()
                .map(|c| (root, c))
        });
        let (root, catalog) = matches.next().ok_or(CHANGED)?;
        if matches.next().is_some() {
            return Err(CHANGED.into());
        }
        let call = catalog.callables.first().ok_or(CHANGED)?;
        let kind = root.kind();
        let compiled = call.evidence == "unverified"
            && kind != "project"
            && catalog
                .selected
                .as_ref()
                .is_some_and(|m| m.kind == "compiled" && !m.stub);
        if !compiled
            && !call
                .symbol
                .as_ref()
                .is_some_and(|symbol| symbol.library_bindable)
        {
            return Err(CHANGED.into());
        }
        let definition = call.origin.rsplit_once('.').ok_or(CHANGED)?.0;
        for module in BTreeSet::from([definition, catalog.module.as_str()]) {
            crate::library_workspace::check(project, &root.path, &files, file, module, kind)?;
        }
        let receipt = library::review(&root.path, kind, &target, call, &catalog)?;
        let label = if call.origin == target {
            format!("{target} ({})", kind)
        } else {
            format!("{target} → {} ({})", call.origin, kind)
        };
        let label = if compiled {
            format!("{label} · compiled, signature checked at launch")
        } else {
            label
        };
        imports.push(Import { label, receipt });
    }
    Ok(imports)
}
