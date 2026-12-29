//! One saved assertion in a fresh worker. Results are redacted unless requested for this invocation.
use super::{Runner, Running, Surface, STALE, TTL};
use hug_source::{ExampleCase, ExampleExpectation};
use serde_json::{json, Value};
use std::{
    path::Path,
    process::Stdio,
    thread,
    time::{Duration, Instant},
};

const REVIEW: &str = "This runs one Python assertion on the saved function. Importing the project and calling it can use your account, files and network. Use a disposable project with test resources. Reset them yourself before another test. By default only the verdict is shown. No other adapter runs.";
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
        self.review(target, source, name, revision, Some(Surface::Web), None)?;
        let (mut review, example) = (self.review.take().ok_or(STALE)?, case.example);
        if review.kind != "web"
            || review.page
            || matches!(example.expectation, ExampleExpectation::Unspecified)
        {
            return Err("Choose a standalone example with an independent expectation.".into());
        }
        review.kind = "example";
        let mut summary = review.describe();
        summary["review"] = json!(review.test_notice(REVIEW));
        summary["approval"] = json!(review.approval);
        summary["expectation"] = json!(example.expectation);
        summary["inputs"] = json!(example.inputs);
        self.example = Some((review, selection.to_owned()));
        Ok(summary)
    }

    #[allow(clippy::too_many_arguments)]
    pub fn test_example(
        &mut self,
        target: usize,
        revision: &str,
        selection: &str,
        approval: &str,
        trust: bool,
        show_result: bool,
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
        command.args(["--example", &case.id]);
        if show_result {
            command.args(["--show-result", "--json"]);
            let (status, bytes) = super::receipt::collect(
                command,
                Duration::from_secs(10),
                FAILED,
                "The example timed out. Check for effects before trying again.",
            )?;
            return observation(status, &bytes, &case.example.expectation);
        }
        command.stdout(Stdio::null());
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

// The CLI suppresses worker output and applies its disclosure policy. Decode
// the versioned receipt only, never an error message or arbitrary JSON.
fn observation(status: i32, bytes: &[u8], expected: &ExampleExpectation) -> Result<Value, String> {
    #[derive(serde::Deserialize)]
    #[serde(deny_unknown_fields)]
    struct ResultReceipt {
        version: u8,
        passed: bool,
        observed: Observation,
    }
    #[derive(serde::Deserialize, serde::Serialize)]
    #[serde(tag = "kind", rename_all = "lowercase", deny_unknown_fields)]
    enum Observation {
        Returns { value: hug_source::ExampleValue },
        Raises { value: String },
        Withheld {},
    }
    if !hug_source::example_integers_fit(bytes) {
        return Err(FAILED.into());
    }
    let reply: ResultReceipt = serde_json::from_slice(bytes).map_err(|_| FAILED)?;
    if reply.version != 1 || !matches!((status, reply.passed), (0, true) | (1, false)) {
        return Err(FAILED.into());
    }
    if let Observation::Returns {
        value: hug_source::ExampleValue::Text(text),
    } = &reply.observed
    {
        if !reply.passed
            || !matches!(expected, ExampleExpectation::Returns(hug_source::ExampleValue::Text(t)) if t == text)
        {
            return Ok(json!({"passed":reply.passed,"observed":{"kind":"withheld"}}));
        }
    }
    if let Observation::Raises { value } = &reply.observed {
        if value.len() > 128 || !hug_render::public_identifier(value) {
            return Err(FAILED.into());
        }
    }
    Ok(json!({"passed":reply.passed,"observed":reply.observed}))
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn only_complete_matching_scalar_receipts_are_displayed() {
        let expected = ExampleExpectation::Returns(hug_source::ExampleValue::Int(45));
        let observation = |status, bytes: &[u8]| observation(status, bytes, &expected);
        let mismatch =
            br#"{"version":1,"passed":false,"observed":{"kind":"returns","value":47.5}}"#;
        assert_eq!(observation(1, mismatch).unwrap()["observed"]["value"], 47.5);
        for status in [0, 2, -1] {
            assert!(observation(status, mismatch).is_err());
        }
        let response = |observed: Value| {
            observation(
                0,
                &serde_json::to_vec(&json!({"version":1,"passed":true,"observed":observed}))
                    .unwrap(),
            )
        };
        for allowed in [
            json!({"kind":"returns","value":null}),
            json!({"kind":"raises","value":"ValueError"}),
            json!({"kind":"withheld"}),
        ] {
            assert_eq!(response(allowed.clone()).unwrap()["observed"], allowed);
        }
        assert_eq!(
            response(json!({"kind":"returns","value":"private"})).unwrap()["observed"],
            json!({"kind":"withheld"})
        );
        for forged in [
            json!({"kind":"withheld","value":"private"}),
            json!({"kind":"returns","value":["private"]}),
            json!({"kind":"raises","value":"error message"}),
            json!({"kind":"returns","value":true,"extra":"private"}),
        ] {
            assert_eq!(response(forged).unwrap_err(), FAILED);
        }
        assert!(observation(0, b"OK").is_err());
        let overflow=br#"{"version":1,"passed":true,"observed":{"kind":"returns","value":1267650600228229401496703205376}}"#;
        assert!(observation(0, overflow).is_err());
    }
}
