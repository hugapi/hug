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
