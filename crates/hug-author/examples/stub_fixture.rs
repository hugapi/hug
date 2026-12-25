//! In-memory tool library fixture for tests/test_generated_stubs.py.
//! The caller owns all Python edits and filesystem decisions.
use hug_author::stubs::{generate_with_choices, Field, Kind};
use hug_author::{plan, propose, reconcile, Target, Workspace};
use serde_json::{json, Value};
use std::io;

fn draft() -> Result<Value, String> {
    let field = |name: &str, kind, nullable, default| Field {
        name: name.into(),
        kind,
        nullable,
        default,
    };
    let stub = generate_with_choices(
        "lend",
        &[
            field("tool", Kind::Text, false, None),
            field("branch", Kind::Text, false, Some("Café 📚".into())),
            field("days", Kind::Integer, false, None),
            field("remind", Kind::Boolean, false, Some(false.into())),
            field("extras", Kind::Strings, true, Some(Value::Null)),
        ],
        Some(Kind::Text),
        &std::collections::BTreeMap::from([(
            "tool".into(),
            vec![
                "Bike pump".into(),
                "Fruit picker".into(),
                "Tile cutter".into(),
            ],
        )]),
    )?;
    let mut files = Workspace::from([("loans.py".into(), stub.source)]);
    let selected = Target {
        path: "loans.py".into(),
        name: "lend".into(),
    };
    let batch = propose(&files, "app.py", "library", "/", &[selected]).map_err(|e| e.join("\n"))?;
    let intent = batch.intent.ok_or("Expected a form proposal")?;
    let proposal = plan(&files, &intent).map_err(|e| e.join("\n"))?;
    files.extend(proposal.files);
    Ok(json!({"files":files,"body":stub.body,"review":proposal.review}))
}

fn main() -> Result<(), String> {
    let result = match std::env::args().nth(1).as_deref() {
        Some("draft") => draft()?,
        Some("review") => {
            let [before, after]: [Workspace; 2] =
                serde_json::from_reader(io::stdin()).map_err(|e| e.to_string())?;
            json!(reconcile(&before, &after))
        }
        _ => return Err("Choose draft or review.".into()),
    };
    serde_json::to_writer(io::stdout(), &result).map_err(|e| e.to_string())
}
