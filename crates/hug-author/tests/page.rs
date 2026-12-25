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

#[test]
fn attachment_is_explicit_and_reuses_imports_without_moving_user_code() {
    let (mut files, value) = board();
    let intent: Intent = serde_json::from_value(value).unwrap();
    assert!(hug_author::attach_page(&files, &intent).is_err());
    let old="import hug  # 🏠\r\nfrom board import create_post  # keep me\r\n\r\n@hug.page('/admin', provide={'_actor': identify})\r\ndef admin(*, _actor): return restricted(_actor)  # keep guard\r\n";
    files.insert("app.py".into(), old.into());
    assert!(plan(&files, &intent).is_err());
    let draft = hug_author::attach_page(&files, &intent).unwrap();
    let result = &draft.files["app.py"];
    assert!(result.starts_with(&old.replacen(
        "# keep me\r\n",
        "# keep me\r\nfrom board import recent_posts\r\n",
        1
    )));
    assert!(!result.replace("\r\n", "").contains('\n'));
    assert_eq!(draft.pages.len(), 2);
    files.extend(draft.files);
    assert!(hug_author::attach_page(&files, &intent).is_err());
}

#[test]
fn no_shadowing_or_replacing_existing_routes() {
    let (mut files, value) = board();
    let intent: Intent = serde_json::from_value(value).unwrap();
    for declaration in [
        "@hug.get('/')\ndef root(): pass",
        "home = other",
        "from other import recent_posts",
        "from board import recent_posts\ndef recent_posts(): return []",
        "from board import create_post\ndef create_post(email: str, text: str): pass",
        "def other(): return create_post()",
        "@hug.page(prefix)\ndef unknown(): pass",
        "from other import *",
    ] {
        files.insert("app.py".into(), format!("import hug\n{declaration}\n"));
        assert!(
            hug_author::attach_page(&files, &intent).is_err(),
            "{declaration}"
        );
    }
}

#[test]
fn local_functions_do_not_import_their_own_module() {
    let (mut files, mut value) = board();
    value["path"] = "board.py".into();
    value["name"] = "other".into();
    value["route"] = "/other".into();
    let intent = serde_json::from_value(value).unwrap();
    let proposal = hug_author::attach_page(&files, &intent).unwrap();
    assert!(proposal.files["board.py"].starts_with(&files.remove("board.py").unwrap()));
    assert!(!proposal.files["board.py"].contains("from board"));
}

#[test]
fn file_choosers_stay_out_of_page_proposals_and_suggestions() {
    let (mut files, mut value) = board();
    let source = "import hug\nfrom typing import Annotated\ndef create_post(data: Annotated[bytes, hug.File(max_bytes=1024)]): pass";
    files.insert("board.py".into(), source.into());
    value["root"] = json!({"kind":"form","binding":"composer","clear_on_success":[],"target":{"path":"board.py","name":"create_post"}});
    let intent = serde_json::from_value(value).unwrap();
    let errors = plan(&files, &intent).unwrap_err();
    assert!(errors.join(" ").contains("standalone UI"), "{errors:?}");
    let symbols = hug_source::symbols_from_text(std::path::Path::new("board.py"), source).unwrap();
    let suggestions = hug_author::suggest::suggest(&symbols);
    assert!(suggestions.candidates[0].layout.is_none());
    assert!(suggestions.candidates[0]
        .unknowns
        .join(" ")
        .contains("standalone UI"));
}

#[test]
fn unresolved_file_options_never_become_a_reader_with_defaults() {
    let (mut files, mut value) = board();
    let source = "import hug\nfrom typing import Annotated\ndef recent_posts(data: Annotated[bytes, hug.File(max_bytes=policy())] = b''): return []";
    files.insert("board.py".into(), source.into());
    value["root"] = json!({"kind":"table","target":{"path":"board.py","name":"recent_posts"},"columns":["title"],"page_size":1});
    let intent = serde_json::from_value(value).unwrap();
    let errors = plan(&files, &intent).unwrap_err();
    assert!(errors.join(" ").contains("standalone UI"), "{errors:?}");
    let symbols = hug_source::symbols_from_text(std::path::Path::new("board.py"), source).unwrap();
    assert!(hug_author::suggest::suggest(&symbols).candidates[0]
        .layout
        .is_none());
}
