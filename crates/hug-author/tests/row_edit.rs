use hug_author::{set_row_edit, RowEdit, Target, Workspace};

const WORKSHOP: &str = include_str!("../../../examples/workshop_team/app.py");

fn mapping() -> RowEdit {
    RowEdit {
        form: "change".into(),
        identity: "entry".into(),
        revision: "revision".into(),
        fields: ["note", "status"]
            .into_iter()
            .map(|k| (k.into(), k.into()))
            .collect(),
    }
}

fn actor() -> Target {
    Target {
        path: "app.py".into(),
        name: "identify".into(),
    }
}

fn before() -> Workspace {
    let mut s = WORKSHOP.to_owned();
    let start = s.find("            edit=change").unwrap();
    let end = s[start..].find("            ),").unwrap() + start + "            ),\n".len();
    s.replace_range(start..end, "");
    Workspace::from([("app.py".into(), s)])
}

#[test]
fn workshop_round_trip() {
    let original = before();
    let reviewed = set_row_edit(
        &original,
        "app.py",
        "workshop",
        &[4],
        Some(&mapping()),
        Some(&actor()),
    )
    .unwrap();
    let table = &reviewed.pages[0].root.children[4];
    assert_eq!(table.row_edit, Some(mapping()));
    assert_eq!(
        table.properties["refresh_on"].value,
        "begin.success, change.success"
    );
    assert!(reviewed.files["app.py"].contains("edit=change.from_row("));
    let off = set_row_edit(
        &reviewed.files,
        "app.py",
        "workshop",
        &[4],
        None,
        Some(&actor()),
    )
    .unwrap();
    assert_eq!(off.files, original);
}

#[test]
fn stale_and_missing_decisions_are_not_replaced() {
    let mut files = before();
    let apply = |files: &Workspace, edit: &RowEdit, provider: Option<&Target>| {
        set_row_edit(files, "app.py", "workshop", &[4], Some(edit), provider)
    };
    assert!(apply(&files, &mapping(), None).is_err());
    let mut bad = mapping();
    bad.fields.insert("note".into(), "_owner".into());
    assert!(apply(&files, &bad, Some(&actor())).is_err());
    let source = files.get_mut("app.py").unwrap();
    *source = source.replace("    note: str,", "    reason: str,");
    assert!(apply(&files, &mapping(), Some(&actor())).is_err());
}
