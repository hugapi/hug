//! One saved assertion in a fresh worker. The editor only receives a verdict.
use super::{Runner, Running, Surface, STALE, TTL};
use hug_source::{ExampleCase, ExampleExpectation};
use serde_json::{json, Value};
use std::{
    path::Path,
    process::Stdio,
    thread,
    time::{Duration, Instant},
};

const REVIEW: &str = "This runs one Python assertion on the saved function. Importing the project and calling it can use your account, files and network. Use a disposable project with test resources. Reset them yourself before another test. Only the verdict is shown. No other adapter runs.";
const FAILED: &str =
    "Could not verify the example. Check the saved signature and imports before testing again.";

impl Runner {
    pub fn review_example(
        &mut self,
        target: usize,
        source: &Path,
        name: &str,
        revision: &str,
        selection: &str,
        case: ExampleCase,
    ) -> Result<Value, String> {
        // Share registration, path and interpreter checks with a normal run.
        self.review(target, source, name, revision, Some(Surface::Web))?;
        let (mut review, example) = (self.review.take().ok_or(STALE)?, case.example);
        if review.kind != "web"
            || review.page
            || matches!(example.expectation, ExampleExpectation::Unspecified)
        {
            return Err("Choose a standalone example with an independent expectation.".into());
        }
        review.kind = "example";
        let mut summary = review.describe();
        summary["review"] = json!(REVIEW);
        summary["approval"] = json!(review.approval);
        summary["expectation"] = json!(example.expectation);
        summary["inputs"] = json!(example.inputs);
        self.example = Some((review, selection.to_owned()));
        Ok(summary)
    }

    pub fn test_example(
        &mut self,
        target: usize,
        revision: &str,
        selection: &str,
        approval: &str,
        trust: bool,
        check: impl FnOnce() -> Result<ExampleCase, String>,
    ) -> Result<Value, String> {
        let (review, id) = self.example.take().ok_or(STALE)?;
        if !trust
            || id != selection
            || review.target != target
            || review.revision != revision
            || review.approval != approval
            || review.issued.elapsed() >= TTL
            || self.running.is_some()
        {
            return Err(STALE.into());
        }
        let mut command = review.command(&self.hug)?;
        // Derive the selector from reviewed files. Never pass literal values
        // or browser-supplied names to the CLI.
        let case = check()?;
        command.args(["--example", &case.id]).stdout(Stdio::null());
        let mut worker = Running {
            id: String::new(),
            details: Value::Null,
            child: command.spawn().map_err(|_| FAILED)?,
        };
        let deadline = Instant::now() + Duration::from_secs(10);
        loop {
            if let Some(status) = worker.child.try_wait().map_err(|_| FAILED)? {
                return match status.code() {
                    Some(0) => Ok(json!({"passed":true})),
                    Some(1) => Ok(json!({"passed":false})),
                    _ => Err(FAILED.into()),
                };
            }
            if Instant::now() >= deadline {
                worker.stop()?;
                return Err("The example timed out. Check for effects before trying again.".into());
            }
            thread::sleep(Duration::from_millis(20));
        }
    }
}
