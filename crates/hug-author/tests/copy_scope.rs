//! The destination may already use the same function under an implicit key.
use hug_author::{copy_component, Workspace};

#[test]
fn pin_only_the_destination_peer_across_transparent_groups() {
    for (kind, target) in [("form", "save"), ("table", "recent")] {
        for explicit in [false, true] {
            let option = if explicit { ", key='draft'" } else { "" };
            let source = format!(
                r#"import hug
def save(text: str): pass
def recent(): return []

@hug.page("/")
def home():
    original = hug.{kind}({target}{option})  # A
    peer = hug.{kind}({target})  # B
    other = hug.{kind}({target})  # C
    return hug.row(
        hug.column(original, key="a"),
        hug.column(hug.row(peer), hug.row(hug.text("Here")), key="b"),
        hug.column(other, key="c"),
    )
"#
            );
            let files = Workspace::from([("app.py".into(), source.clone())]);
            let edit = copy_component(&files, "app.py", "home", &[0, 0], &[1, 1], 0, None).unwrap();
            let result = &edit.files["app.py"];
            assert!(result.contains(&format!("original = hug.{kind}({target}{option})  # A")));
            assert!(result.contains(&format!(
                "peer = hug.{kind}({target}, key=\"{target}\")  # B"
            )));
            assert!(result.contains(&format!("other = hug.{kind}({target})  # C")));
            let dest = &edit.pages[0].root.children[1];
            let peer = &dest.children[0].children[0];
            let copy = &dest.children[1].children[0];
            assert_eq!(peer.properties["key"].value, target);
            assert_ne!(copy.properties["key"].value, target);
            assert_eq!(copy.target.as_deref(), Some(target));
            assert_eq!(copy.binding.as_deref(), Some("original_copy"));
            assert_eq!(files["app.py"], source);
        }
    }
}

#[test]
fn no_pinning_across_an_intervening_keyed_namespace() {
    let source = r#"import hug
def save(text: str): pass

@hug.page("/")
def home():
    return hug.row(
        hug.column(hug.form(save), key="a"),
        hug.column(hug.row(hug.form(save), key="inner"), key="b"),
    )
"#;
    let files = Workspace::from([("app.py".into(), source.into())]);
    let edit = copy_component(&files, "app.py", "home", &[0, 0], &[1], 1, None).unwrap();
    let groups = &edit.pages[0].root.children;
    assert!(!groups[0].children[0].properties.contains_key("key"));
    assert!(!groups[1].children[0].children[0]
        .properties
        .contains_key("key"));
    assert!(groups[1].children[1].properties.contains_key("key"));
    assert_eq!(edit.files["app.py"].matches("hug.form(save)").count(), 2);
}
