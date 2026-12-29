//! One explicit adapter invocation. The plan contains no fixture values.
//! Keep the CLI revision private and consume the approval before dispatch.
use super::{receipt, Review, Runner, Snapshot, Surface, STALE, TTL};
use serde::{Deserialize, Serialize};
use serde_json::{json, Value};
use std::{
    collections::BTreeMap,
    path::Path,
    time::{Duration, Instant},
};

const INVALID: &str = "Could not verify the interface plan. Check the fixture, examples and display settings, then run hug test TARGET --interfaces --plan --json with a matching hug installation.";
const FAILED: &str = "Could not verify this interface check. Review the files and check the selected adapter dependencies before trying again.";
const EXPIRED: &str =
    "The interface check timed out. Check for external effects before trying again.";
const REVIEW: &str = "This runs only the selected case and adapter. Python imports the saved code and may call it in a fresh process and temporary directory. This does not isolate your account, files or network. External effects are unknown. Use test resources and reset them yourself before repeating the check. Only the verdict is shown.";

#[derive(Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
struct Case {
    index: usize,
    source: String,
    adapters: Vec<String>,
    expectation: String,
}
// Only this framework-authored note can cross the review boundary.
const INT_TO_FLOAT: &str = "Direct Python calls preserve this int. Typed adapters bind a float. Use a float literal such as 10.0 if you want float behavior across interfaces.";

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct BindingNote {
    case: usize,
    parameter: usize,
    message: String,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct BindingNote {
    case: usize,
    parameter: usize,
    message: String,
}

fn evidence(adapter: &str) -> Option<&'static str> {
    Some(match adapter {
        "python" => "direct_call",
        "cli" => "cli_process",
        "http" => "in_memory_http",
        "browser" => "rendered_html",
        "native" | "flutter" => "flutter_session",
        "tui" => "terminal_session",
        "flutter_web" => "flutter_web_loopback",
        "mcp" => "mcp_stdio",
        _ => return None,
    })
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Plan {
    #[serde(default)]
    notes: Vec<BindingNote>,
    version: u8,
    revision: String,
    executed: bool,
    requires_trust: bool,
    external_effects: String,
    reset: String,
    runtime_checked: bool,
    doctest: bool,
    docs: bool,
    presentation: bool,
    cases: Vec<Case>,
    #[serde(default)]
    notes: Vec<BindingNote>,
    evidence: Option<BTreeMap<String, String>>,
}
impl Plan {
    fn parse(bytes: &[u8]) -> Result<Self, String> {
        let plan: Self = serde_json::from_slice(bytes).map_err(|_| INVALID)?;
        if plan.version != 1
            || plan.executed
            || !plan.requires_trust
            || plan.runtime_checked
            || plan.external_effects != "unknown"
            || plan.reset != "fresh_process_and_directory_per_check"
            || plan.revision.len() != 64
            || !plan
                .revision
                .bytes()
                .all(|c| matches!(c,b'0'..=b'9'|b'a'..=b'f'))
            || plan.cases.is_empty()
            || plan.notes.iter().any(|note| {
                note.message != INT_TO_FLOAT
                    || note.parameter == 0
                    || note.case == 0
                    || !plan
                        .cases
                        .get(note.case - 1)
                        .is_some_and(|case| case.source == "example")
            })
            || !plan.cases.iter().enumerate().all(|(i, c)| {
                c.index == i + 1
                    && matches!(c.source.as_str(), "example" | "explicit")
                    && matches!(c.expectation.as_str(), "returns" | "error")
                    && !c.adapters.is_empty()
                    && c.adapters
                        .iter()
                        .enumerate()
                        .all(|(j, a)| evidence(a).is_some() && !c.adapters[..j].contains(a))
            })
        {
            return Err(INVALID.into());
        }
        let adapters = plan.cases.iter().flat_map(|c| &c.adapters);
        if let Some(map) = &plan.evidence {
            if map.keys().any(|key| !adapters.clone().any(|a| a == key))
                || adapters
                    .clone()
                    .any(|a| map.get(a).map(String::as_str) != evidence(a))
            {
                return Err(INVALID.into());
            }
        } else if adapters
            .clone()
            .any(|a| matches!(a.as_str(), "tui" | "flutter" | "flutter_web"))
        {
            return Err(INVALID.into());
        }
        Ok(plan)
    }
}

#[derive(PartialEq)]
struct Inputs {
    fixture: String,
    examples: Option<String>,
}

impl Inputs {
    fn read(review: &Review) -> Result<Self, String> {
        let snapshot = Snapshot::read(&review.source)?;
        if snapshot.revision() != review.revision {
            return Err(STALE.into());
        }
        Ok(Self {
            fixture: snapshot.fixture(&review.name)?,
            examples: snapshot.examples(&review.name)?,
        })
    }
}

pub(super) struct Approval {
    pub(super) review: Review,
    inputs: Inputs,
    plan: Plan,
}

impl Runner {
    pub fn plan_interfaces(
        &mut self,
        target: usize,
        source: &Path,
        name: &str,
        revision: &str,
    ) -> Result<Value, String> {
        self.review(target, source, name, revision, Some(Surface::Web), None)?;
        let mut review = self.review.take().ok_or(STALE)?;
        if review.kind != "web" || review.page {
            return Err("Choose a standalone function for interface checks.".into());
        }
        review.kind = "example";
        let inputs = Inputs::read(&review)?;
        let mut cmd = review.command(&self.hug)?;
        cmd.args(["--interfaces", "--plan", "--json"]);
        let (status, bytes) = receipt::collect(cmd, Duration::from_secs(10), INVALID, INVALID)?;
        if status != 0 {
            return Err(INVALID.into());
        }
        let plan = Plan::parse(&bytes)?;
        if Inputs::read(&review)? != inputs {
            return Err(STALE.into());
        }
        let mut notice = review.test_notice(REVIEW);
        if !plan.notes.is_empty() {
            notice.push_str(" Some examples supply integers for float parameters. Direct Python calls preserve integers. Typed adapters bind floats.");
        }
        let result = json!({"approval":review.approval,"review":notice,"cases":plan.cases,
            "docs":plan.docs,"doctest":plan.doctest,"presentation":plan.presentation});
        review.issued = Instant::now();
        self.interfaces = Some(Approval {
            review,
            inputs,
            plan,
        });
        Ok(result)
    }

    pub fn test_interface(
        &mut self,
        target: usize,
        revision: &str,
        approval: &str,
        case: Option<usize>,
        adapter: Option<&str>,
        trust: bool,
    ) -> Result<Value, String> {
        let Approval {
            review,
            inputs,
            plan,
        } = self.interfaces.take().ok_or(STALE)?;
        if !trust
            || target != review.target
            || revision != review.revision
            || review.approval != approval
            || review.issued.elapsed() >= TTL
            || self.running.is_some()
        {
            return Err(STALE.into());
        }
        let index = case.ok_or(STALE)?;
        let adapter = plan
            .cases
            .iter()
            .find(|c| c.index == index)
            .and_then(|c| {
                c.adapters
                    .iter()
                    .find(|name| Some(name.as_str()) == adapter)
            })
            .ok_or(STALE)?;
        let mut cmd = review.command(&self.hug)?;
        cmd.args([
            "--interfaces",
            "--case",
            &index.to_string(),
            "--adapter",
            adapter,
            "--review",
            &plan.revision,
            "--json",
        ]);
        if Inputs::read(&review)? != inputs {
            return Err(STALE.into());
        }
        // Allow the CLI's readiness check and disposable adapter to exit.
        if adapter == "browser" {
            // Only the launch environment can select the browser installation.
            // A relative cache would resolve inside the project or a scratch copy.
            if let Some(cache) = std::env::var_os("PLAYWRIGHT_BROWSERS_PATH") {
                let path = Path::new(&cache);
                if !path.is_absolute() {
                    return Err("Use an absolute Playwright browser cache path.".into());
                }
                cmd.env("PLAYWRIGHT_BROWSERS_PATH", path);
            }
            if let Some(browser) = std::env::var_os("HUG_BROWSER") {
                if !matches!(browser.to_str(), Some("chromium" | "firefox" | "webkit")) {
                    return Err("Set HUG_BROWSER to chromium, firefox or webkit.".into());
                }
                cmd.env("HUG_BROWSER", browser);
            }
        }
        let limit = match adapter.as_str() {
            "browser" => 80,
            "native" | "flutter" | "flutter_web" | "mcp" | "tui" => 30,
            _ => 15,
        };
        let (status, bytes) = receipt::collect(cmd, Duration::from_secs(limit), FAILED, EXPIRED)?;
        verdict(status, &bytes, index, adapter)
    }
}

fn verdict(status: i32, bytes: &[u8], index: usize, adapter: &str) -> Result<Value, String> {
    #[derive(Deserialize)]
    #[serde(deny_unknown_fields)]
    struct ResultReceipt {
        version: u8,
        case: usize,
        adapter: String,
        passed: bool,
    }
    let result: ResultReceipt = serde_json::from_slice(bytes).map_err(|_| FAILED)?;
    if result.version != 1
        || result.case != index
        || result.adapter != adapter
        || !matches!((status, result.passed), (0, true) | (1, false))
    {
        return Err(FAILED.into());
    }
    Ok(json!({"case":index,"adapter":adapter,"passed":result.passed}))
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn require_matching_session_evidence_and_bounded_note_references() {
        let mut plan = json!({"version":1,"revision":"a".repeat(64),"executed":false,
            "requires_trust":true,"external_effects":"unknown","runtime_checked":false,
            "reset":"fresh_process_and_directory_per_check","docs":false,"doctest":false,
            "presentation":false,"notes":[{"case":1,"parameter":1,"message":INT_TO_FLOAT}],
            "cases":[{"index":1,"source":"example","adapters":["tui","mcp"],"expectation":"returns"}]});
        let valid = |v: &Value| Plan::parse(&serde_json::to_vec(v).unwrap()).is_ok();
        assert!(!valid(&plan));
        plan["evidence"] = json!({"tui":"terminal_session","mcp":"mcp_stdio"});
        assert!(valid(&plan));
        plan["notes"][0]["case"] = json!(2);
        assert!(!valid(&plan));
        plan["notes"] = json!([]);
        plan["evidence"]["mcp"] = json!("direct_call");
        assert!(!valid(&plan));
    }

    #[test]
    fn binding_notes_are_limited_to_known_example_diagnostics() {
        let mut plan = json!({
            "version": 1, "revision": "a".repeat(64), "executed": false,
            "requires_trust": true, "external_effects": "unknown",
            "reset": "fresh_process_and_directory_per_check", "runtime_checked": false,
            "doctest": false, "docs": false, "presentation": false,
            "cases": [{"index": 1, "source": "example", "adapters": ["python"], "expectation": "returns"}],
            "notes": [{"case": 1, "parameter": 1, "message": INT_TO_FLOAT}]
        });
        let valid = |value: &Value| Plan::parse(&serde_json::to_vec(value).unwrap()).is_ok();
        assert!(valid(&plan));
        for (key, value) in [
            ("parameter", json!(0)),
            ("case", json!(0)),
            ("case", json!(2)),
            ("message", json!("private")),
            ("extra", json!("private")),
        ] {
            let mut invalid = plan.clone();
            invalid["notes"][0][key] = value;
            assert!(!valid(&invalid));
        }
        plan["cases"][0]["source"] = json!("explicit");
        assert!(!valid(&plan));
    }

    #[test]
    fn require_exact_selected_pair_and_exit_status() {
        let reply = br#"{"version":1,"case":2,"adapter":"http","passed":false}"#;
        assert_eq!(verdict(1, reply, 2, "http").unwrap()["passed"], false);
        assert!(verdict(0, reply, 2, "http").is_err());
        assert!(verdict(1, reply, 1, "http").is_err());
        assert!(verdict(1, reply, 2, "cli").is_err());
        let extra = br#"{"version":1,"case":2,"adapter":"http","passed":false,"output":"hidden"}"#;
        assert!(verdict(1, extra, 2, "http").is_err());
    }
}
