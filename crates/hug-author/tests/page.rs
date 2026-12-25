use hug_author::{plan, Intent, Workspace};
use serde_json::{json, Value};

fn board() -> (Workspace, Value) {
    let files = Workspace::from([(
        "board.py".into(),
        include_str!("../../../examples/board/board.py").into(),
    )]);
    let intent = json!({
        "kind":"create_page","path":"app.py","name":"home","route":"/",
        "root":{"kind":"column","children":[
            {"kind":"heading","level":1,"text":"Board \"📌\"\nA second line"},
            {"kind":"form","target":{"path":"board.py","name":"create_post"},
             "binding":"composer","button":"Share","clear_on_success":["text"],"focus_on_success":"text"},
            {"kind":"table","target":{"path":"board.py","name":"recent_posts"},
             "columns":["created","text"],"page_size":20,"refresh_on":"composer","refresh_every":30}
        ]}
    });
    (files, intent)
}

#[test]
fn one_new_file_round_trips_through_the_workspace_inspector() {
    let (files, value) = board();
    let intent: Intent = serde_json::from_value(value).unwrap();
    let proposal = plan(&files, &intent).unwrap();
    let output = &proposal.files["app.py"];
    assert_eq!(proposal.files.len(), 1);
    assert_eq!(proposal.files, plan(&files, &intent).unwrap().files);
    assert!(output.starts_with("import hug\nfrom board import create_post, recent_posts\n"));
    assert_eq!(
        proposal.pages[0].root.children[0].properties["text"].value,
        "Board \"📌\"\nA second line"
    );
    assert!(output.contains("refresh_on=composer.success"));
    assert!(!output.contains("_email"));
    assert!(proposal
        .review
        .iter()
        .any(|s| s.contains("No access provider")));
    let mut saved = files;
    saved.extend(proposal.files);
    assert!(plan(&saved, &intent).is_err());
}

#[test]
fn refuse_unknown_authority_paths_and_invalid_edges() {
    let (files, value) = board();
    for (pointer, replacement) in [
        ("/path", "../app.py"),
        ("/path", "Hug.py"),
        ("/path", "BOARD.py"),
        ("/name", "class"),
        ("/route", "//other"),
        ("/root/children/1/binding", "recent_posts"),
        ("/root/children/1/target/name", "_private"),
        ("/root/children/1/target/path", "../board.py"),
        ("/root/children/1/focus_on_success", "missing"),
        ("/root/children/2/columns/0", "_email"),
        ("/root/children/2/columns/0", "text"),
        ("/root/children/2/refresh_on", "missing"),
        ("/root/children/2/refresh_on", "call()"),
    ] {
        let mut next = value.clone();
        *next.pointer_mut(pointer).unwrap() = replacement.into();
        let intent = serde_json::from_value(next).unwrap();
        assert!(plan(&files, &intent).is_err(), "{pointer} = {replacement}");
    }
    let mut unknown = value;
    unknown["root"]["children"][1]["provide"] = json!({"actor":"guess"});
    assert!(serde_json::from_value::<Intent>(unknown).is_err());
}
