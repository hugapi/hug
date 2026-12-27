use hug_author::{change_route, set_success_destination, Workspace};
const APP:&str="import hug\ndef save(name:str): pass\n@hug.page('/')\ndef home(): return hug.form(save)\n@hug.page('/all')\ndef history(): return hug.text('Recorded')\n";
#[test]
fn checked_visit_has_a_stable_destination() {
    let files = Workspace::from([("app.py".into(), APP.into())]);
    let visit =
        |f: &Workspace, d: Option<&str>| set_success_destination(f, "app.py", "home", &[], d, None);
    for path in ["/", "/absent", "//external", "/all?key=value"] {
        assert!(visit(&files, Some(path)).is_err());
    }
    let connected = visit(&files, Some("/all")).unwrap().files;
    assert!(connected["app.py"].contains("navigate_on_success="));
    assert!(change_route(&connected, "app.py", "history", "/other").is_err());
    let detached = visit(&connected, None).unwrap().files;
    assert_eq!(files, detached);
    let locked = Workspace::from([(
        "app.py".into(),
        APP.replace(
            "import hug",
            "import hug\ndef member(request)->str: return 'A'",
        )
        .replace("'/all')", "'/all', provide={'_actor': member})")
        .replace("history()", "history(*, _actor)"),
    )]);
    assert!(visit(&locked, Some("/all")).is_err());
}
