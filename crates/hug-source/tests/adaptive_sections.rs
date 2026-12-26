use hug_source::{
    adaptive::{project, sections, settings::Organization},
    symbols_from_text,
};
use std::path::Path;

#[test]
fn groups_preserve_first_appearance_and_keep_unlisted_tools_together() {
    let symbols = symbols_from_text(Path::new("tools.py"),
        "def quote(): pass\ndef new(): pass\ndef old(): pass\ndef track(): pass\ndef recent(): pass\ndef other(): pass\n").unwrap();
    let model = project(&symbols);
    let mut org = Organization::default();
    org.hidden.push("tools.py:old".into());
    for name in ["quote", "track", "old"] {
        org.groups
            .insert(format!("tools.py:{name}"), "Shipping".into());
    }
    org.groups
        .insert("tools.py:other".into(), "Other tools".into());
    let groups = sections(&model, &org);
    assert_eq!(groups.len(), 3);
    assert_eq!(groups[0].label.as_deref(), Some("Shipping"));
    assert_eq!(groups[0].names, ["quote", "track"]);
    assert_eq!(groups[1].names, ["new", "recent"]);
    assert_ne!(groups[1].label, groups[2].label);
    assert_eq!(groups[2].names, ["other"]);
    org.hidden.clear();
    assert_eq!(sections(&model, &org)[0].names, ["quote", "old", "track"]);
    let reset = sections(&model, &Organization::default());
    assert_eq!(reset.len(), 1);
    assert_eq!(reset[0].label, None);
    assert_eq!(reset[0].names.len(), 6);
}
