//! Explicit permission to inspect one live signature. Keep the CLI receipt
//! in this session. Neither review nor inspection starts an application.
use super::{child_command, installation, nonce, Runner, Running, TTL};
use crate::library::{Library, Plan};
use hug_source::library::inspection::validate;
use serde_json::{json, Value};
use std::{
    io::Read,
    path::{Path, PathBuf},
    process::Command,
    sync::mpsc,
    thread,
    time::{Duration, Instant, SystemTime},
};

const REVIEW: &str = "Inspecting imports this library and its dependencies in a separate Python process. Import and signature code can change files, use the network or access your account. Trust the code and its source before continuing. Inspection does not call the function, start an app or save a form.";
const STALE: &str = "Refresh the library and review this function again before inspecting.";
const FAILED: &str =
    "Could not inspect the function. Check the installation, library origin and live signature.";
const TIMEOUT: &str =
    "Inspection timed out. Check for effects from importing the library before retrying.";
const LIMIT: u64 = 64 * 1024;

// Preserve the selected venv path while detecting a replaced interpreter
// or a retargeted symlink. Never expose either path in a receipt.
#[derive(PartialEq)]
struct Interpreter {
    selected: PathBuf,
    canonical: PathBuf,
    bytes: u64,
    modified: SystemTime,
}

impl Interpreter {
    fn read(selected: &Path) -> Result<Self, String> {
        let canonical = selected.canonicalize().map_err(|_| STALE)?;
        let meta = canonical.metadata().map_err(|_| STALE)?;
        if !meta.is_file() {
            return Err(STALE.into());
        }
        Ok(Self {
            selected: selected.to_owned(),
            canonical,
            bytes: meta.len(),
            modified: meta.modified().map_err(|_| STALE)?,
        })
    }

    fn verify(&self) -> Result<(), String> {
        if *self != Self::read(&self.selected)? {
            return Err(STALE.into());
        }
        Ok(())
    }
}

pub(super) struct Approval {
    interpreter: Interpreter,
    plan: Plan,
    revision: String,
    token: String,
    issued: Instant,
}

pub(crate) struct Receipt {
    interpreter: Interpreter,
    token: String,
    plan: Plan,
    stdout: Vec<u8>,
}

impl Receipt {
    pub(crate) fn verified(&self, token: &str, plan: &Plan) -> Result<&[u8], String> {
        if token != self.token || plan != &self.plan {
            return Err(STALE.into());
        }
        self.interpreter.verify()?;
        Ok(&self.stdout)
    }
}

impl Runner {
    pub fn review_inspection(
        &mut self,
        lib: &Library,
        module: String,
        name: String,
        revision: String,
    ) -> Result<Value, String> {
        self.inspection = None;
        self.inspected = None;
        self.reap()?;
        if self.running.is_some() {
            return Err("Stop the running application before inspecting a library.".into());
        }
        let (_, python) = installation(&self.hug)?;
        let interpreter = Interpreter::read(&python)?;
        let (plan, catalog) = lib.selection(&module, &name, &revision, &Default::default())?;
        if !matches!(plan.kind.as_str(), "stdlib" | "installed")
            || plan.origin != plan.target
            || !catalog
                .selected
                .is_some_and(|m| m.kind == "compiled" && !m.stub)
            || !catalog
                .callables
                .iter()
                .any(|call| call.name == name && call.evidence == "unverified")
        {
            return Err("Choose an unverified compiled function in the standard library or an installed package.".into());
        }
        let token = nonce()?;
        let response = json!({
            "target":plan.target, "origin":plan.origin, "source":plan.kind,
            "review":REVIEW, "approval":token,
        });
        self.inspection = Some(Approval {
            interpreter,
            plan,
            revision,
            token,
            issued: Instant::now(),
        });
        Ok(response)
    }

    pub fn inspect_library(
        &mut self,
        lib: &Library,
        approval: &str,
        trust: bool,
    ) -> Result<Value, String> {
        let a = self.inspection.take().ok_or(STALE)?;
        if !trust || approval != a.token || a.issued.elapsed() >= TTL || self.running.is_some() {
            return Err(STALE.into());
        }
        let (module, name) = a.plan.target.rsplit_once('.').ok_or(STALE)?;
        let current = || lib.plan(module, name, &a.revision, &Default::default());
        let plan = current()?;
        if plan != a.plan {
            return Err(STALE.into());
        }
        let mut command = child_command(
            &self.hug,
            &std::env::current_dir().map_err(|_| STALE)?,
            false,
        )?;
        command
            .args(["library", &plan.target, "--root"])
            .arg(&plan.root)
            .args([
                "--inspect",
                "--trust-library",
                "--json",
                "--library-review",
                &plan.receipt,
            ]);
        // The CLI gives the Python worker 10 seconds, then stops and reaps it.
        a.interpreter.verify()?;
        let stdout = collect(command, Duration::from_secs(15))?;
        let live = validate(&stdout, &plan.target, &plan.origin, &plan.kind)?;
        if current()? != plan {
            return Err(STALE.into());
        }
        let token = nonce()?;
        let response = json!({
            "target":plan.target, "origin":plan.origin, "source":plan.kind,
            "fields":live.fields, "inspection":token,
        });
        a.interpreter.verify()?;
        self.inspected = Some(Receipt {
            interpreter: a.interpreter,
            token,
            plan,
            stdout,
        });
        Ok(response)
    }
}

fn read_receipt(output: impl Read) -> Result<Vec<u8>, &'static str> {
    let mut bytes = Vec::new();
    output
        .take(LIMIT + 1)
        .read_to_end(&mut bytes)
        .map_err(|_| FAILED)?;
    if bytes.len() as u64 > LIMIT {
        return Err(FAILED);
    }
    Ok(bytes)
}

fn collect(mut command: Command, timeout: Duration) -> Result<Vec<u8>, String> {
    // Running owns shutdown and reaping on every early return, including a
    // full pipe, a stalled read, or shutdown that blocks after closing stdout.
    let mut worker = Running {
        id: String::new(),
        details: Value::Null,
        child: command.spawn().map_err(|_| FAILED)?,
    };
    let start = Instant::now();
    let stdout = worker.child.stdout.take().ok_or(FAILED)?;
    let (tx, rx) = mpsc::sync_channel(1);
    thread::Builder::new()
        .spawn(move || {
            let _ = tx.send(read_receipt(stdout));
        })
        .map_err(|_| FAILED)?;
    let bytes = rx.recv_timeout(timeout).map_err(|error| match error {
        mpsc::RecvTimeoutError::Timeout => TIMEOUT,
        mpsc::RecvTimeoutError::Disconnected => FAILED,
    })??;
    loop {
        match worker.child.try_wait().map_err(|_| FAILED)? {
            Some(status) if status.success() => return Ok(bytes),
            Some(_) => return Err(FAILED.into()),
            None if start.elapsed() >= timeout => return Err(TIMEOUT.into()),
            None => thread::sleep(Duration::from_millis(10)),
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn bounded_output() {
        let content = vec![b'x'; LIMIT as usize];
        assert_eq!(read_receipt(&content[..]).unwrap(), content);
        assert!(read_receipt(std::io::repeat(b'x')).is_err());
    }

    #[cfg(unix)]
    #[test]
    fn late_shutdown_and_failed_output_are_not_receipts() {
        use std::{os::unix::process::CommandExt, process::Stdio};
        let python = Path::new("/usr/bin/python3");
        if !python.is_file() {
            return;
        }
        let run = |script: &str| {
            let mut command = Command::new(python);
            command
                .args(["-ISB", "-c", script])
                .env_clear()
                .process_group(0)
                .stdin(Stdio::null())
                .stdout(Stdio::piped())
                .stderr(Stdio::null());
            collect(command, Duration::from_secs(1))
        };
        assert_eq!(
            run("print('private'); raise SystemExit(1)").unwrap_err(),
            FAILED
        );
        assert_eq!(
            run("import os,time; os.close(1); time.sleep(30)").unwrap_err(),
            TIMEOUT
        );
    }

    #[test]
    fn receipt_requires_an_unchanged_selection_and_interpreter() {
        let plan = || Plan {
            root: PathBuf::from("lib"),
            kind: "stdlib".into(),
            target: "math.sqrt".into(),
            origin: "math.sqrt".into(),
            receipt: "first".into(),
        };
        let dir = tempfile::tempdir().unwrap();
        let python = dir.path().join("python");
        std::fs::write(&python, "initial").unwrap();
        let receipt = Receipt {
            interpreter: Interpreter::read(&python).unwrap(),
            token: "session".into(),
            plan: plan(),
            stdout: b"checked".to_vec(),
        };
        let mut current = plan();
        assert_eq!(receipt.verified("session", &current).unwrap(), b"checked");
        assert!(receipt.verified("other", &current).is_err());
        current.receipt = "second".into();
        assert!(receipt.verified("session", &current).is_err());
        current = plan();
        let file = std::fs::File::options().write(true).open(&python).unwrap();
        file.set_modified(receipt.interpreter.modified - Duration::from_secs(120))
            .unwrap();
        drop(file);
        assert!(receipt.verified("session", &current).is_err());
        std::fs::write(&python, "updated environment").unwrap();
        assert!(receipt.verified("session", &current).is_err());
        std::fs::remove_file(python).unwrap();
        assert!(receipt.verified("session", &current).is_err());
    }
}
