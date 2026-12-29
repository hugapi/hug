//! A reviewed native surface selects this backend. Requests cannot supply flags,
//! executable names, environment values, or a different application path.
use super::{pages, Snapshot, STALE};
use std::{env, path::Path, process::Command};

pub(super) const FAILED: &str = "The native application exited with an error. Check hug[native], the local display and the saved application's imports and components. Review any effects before running it again.";
const PAGE: &str = "Run needs one verified component page. Check its route and provider in Python.";

// Ephemeral approval data. Never serialize this into running status or history.
#[derive(Debug, PartialEq)]
pub(super) struct Numeric {
    pub parameter: String,
    pub value: String,
    pub route: String,
}

#[derive(Debug, PartialEq, serde::Serialize)]
pub(super) struct PageContext {
    pub revision: String,
    pub actor: Option<serde_json::Value>,
    pub(super) focus: Option<super::focus::Placement>,
    #[serde(skip)]
    pub(super) numeric: Option<Numeric>,
    opaque: bool,
}

fn opaque(node: &serde_json::Value) -> bool {
    node["kind"] == "opaque"
        || node["children"]
            .as_array()
            .is_some_and(|children| children.iter().any(opaque))
}

pub(super) fn page_context(
    source: &Path,
    name: &str,
    path: &str,
    snapshot: &Snapshot,
    address: Option<&str>,
    value: Option<&str>,
) -> Result<PageContext, String> {
    let bytes = snapshot.source_bytes()?;
    let text = std::str::from_utf8(&bytes).map_err(|_| STALE)?;
    let mut claims = hug_author::routes::inspect("application", text).map_err(|_| PAGE)?;
    let index = claims
        .iter()
        .position(|r| r.path == path && r.name == name)
        .ok_or(PAGE)?;
    let selected = claims.remove(index);
    let opened = pages::describe(source, name, snapshot)?.ok_or(PAGE)?;
    let guarded = opened.get("actor").is_some();
    if selected.provider_declared != Some(guarded)
        || opened["page"]["root"]["kind"] == "opaque"
        || opened["page"]["route"] != path
    {
        return Err(PAGE.into());
    }
    // The parameter name and type come only from static page inspection.
    // Reject conflicting registrations across the template, even when the
    // particular ID requested would not itself hit the conflicting route.
    let numeric = match (opened["page_parameter"].as_str(), value) {
        (Some(parameter), Some(value)) if !guarded => {
            let route = hug_source::numeric_page_path(path, parameter, value)?;
            if !super::safe_route(&route)
                || claims.iter().any(|other| {
                    hug_core::route::overlaps(path, &other.path)
                        || (other.asset_prefix && hug_core::route::touches_mount(path, &other.path))
                })
            {
                return Err(PAGE.into());
            }
            Some(Numeric {
                parameter: parameter.into(),
                value: value.into(),
                route,
            })
        }
        (None, None) => None,
        _ => return Err(PAGE.into()),
    };
    let bound = numeric.as_ref().map_or(path, |id| &id.route);
    hug_author::routes::check_page(bound, &claims).map_err(|_| PAGE)?;
    let root = &opened["page"]["root"];
    let focus = address
        .map(|location| super::focus::placement(&opened, location))
        .transpose()?;
    Ok(PageContext {
        revision: opened["revision"].as_str().ok_or(STALE)?.to_owned(),
        actor: opened.get("actor").cloned(),
        focus,
        numeric,
        opaque: opaque(root),
    })
}

#[cfg(target_os = "linux")]
pub(super) fn local_x11(display: &str) -> bool {
    let digits = |s: &str| !s.is_empty() && s.bytes().all(|b| b.is_ascii_digit());
    let Some(number) = display.strip_prefix(':') else {
        return false;
    };
    match number.split_once('.') {
        Some((server, screen)) => digits(server) && digits(screen),
        None => digits(number),
    }
}

/// Preserve the local display only. Never inherit Qt plugin paths, platform
/// arguments, Python settings, the parent PATH or the whole environment.
pub(super) fn display(cmd: &mut Command) -> Result<(), String> {
    let platform = env::var("QT_QPA_PLATFORM").unwrap_or_default();
    if platform == "offscreen" {
        cmd.env("QT_QPA_PLATFORM", "offscreen");
        return Ok(());
    }
    #[cfg(target_os = "linux")]
    {
        let wayland = env::var("WAYLAND_DISPLAY").unwrap_or_default();
        let runtime = env::var_os("XDG_RUNTIME_DIR").unwrap_or_default();
        let x11 = env::var("DISPLAY").unwrap_or_default();
        if platform != "xcb"
            && Path::new(&runtime).is_absolute()
            && Path::new(&wayland).file_name() == Some(wayland.as_ref())
        {
            cmd.env("QT_QPA_PLATFORM", "wayland")
                .env("WAYLAND_DISPLAY", wayland)
                .env("XDG_RUNTIME_DIR", runtime);
        } else if platform != "wayland" && local_x11(&x11) {
            cmd.env("QT_QPA_PLATFORM", "xcb").env("DISPLAY", x11);
            if let Some(auth) = env::var_os("XAUTHORITY").filter(|p| Path::new(p).is_absolute()) {
                cmd.env("XAUTHORITY", auth);
            }
        } else {
            return Err(
                "No local Qt display is available. Reopen hug studio in a desktop session.".into(),
            );
        }
    }
    Ok(())
}

#[cfg(all(test, target_os = "linux"))]
mod tests {
    #[test]
    fn only_local_x11_servers_are_accepted() {
        for name in [":0", ":19.1"] {
            assert!(super::local_x11(name));
        }
        for name in [
            "",
            ":",
            "host:0",
            "127.0.0.1:0",
            ":1.",
            ":1.0.0",
            ":0;other",
        ] {
            assert!(!super::local_x11(name));
        }
    }
}

#[cfg(test)]
mod page_tests {
    use super::*;
    use std::fs;

    #[test]
    fn guarded_context_pins_exact_provider_and_placement_without_execution() {
        let dir = tempfile::tempdir().unwrap();
        let root = dir.path().canonicalize().unwrap();
        let file = root.join("workshop.py");
        let policy = root.join("policy.py");
        let source = "import hug
from policy import member
def save(title: str, *, _actor):
    raise RuntimeError
@hug.page('/work', provide={'_actor': member})
def home(*, _actor):
    entry = hug.form(save, key='task')
    return hug.column(hug.heading('private-canary'), entry)
";
        let provider = "def member(request) -> str:\n    raise PermissionError\n";
        fs::write(&policy, provider).unwrap();
        fs::write(&file, source).unwrap();
        let review = || {
            page_context(
                &file,
                "home",
                "/work",
                &Snapshot::read(&file).unwrap(),
                Some("0.1"),
                None,
            )
        };
        let context = review().unwrap();
        assert!(!context.opaque);
        assert_eq!(
            context.actor,
            Some(serde_json::json!({"name":"member","path":"policy.py","line":1}))
        );
        let data = serde_json::to_value(&context).unwrap();
        assert_eq!(data["focus"]["target"], "save");
        assert_eq!(data["focus"]["binding"], "entry");
        assert_eq!(data["focus"]["key"], "task");
        assert!(!data.to_string().contains("canary"));
        let part = |location| {
            page_context(
                &file,
                "home",
                "/work",
                &Snapshot::read(&file).unwrap(),
                Some(location),
                None,
            )
        };
        let field = part("0.1/field/title").unwrap();
        assert_eq!(field.actor, context.actor);
        assert_eq!(
            serde_json::to_value(&field).unwrap()["focus"],
            serde_json::json!({
                "kind":"form", "target":"save", "binding":"entry", "key":"task","section":null,
                "part":"field", "field":"title"
            })
        );
        assert_ne!(field, part("0.1/result").unwrap());
        for bad in [
            "0.1/field/_actor",
            "0.1/field/other",
            "0.1/field/title/action",
            "0.0/action",
            "0/result",
        ] {
            assert!(part(bad).is_err(), "{bad}");
        }
        fs::write(&file, source.replace("title: str", "label: str")).unwrap();
        assert!(part("0.1/field/title").is_err());
        fs::write(&file, source).unwrap();
        fs::write(&policy, format!("{provider}# changed\n")).unwrap();
        assert_ne!(part("0.1/field/title").unwrap(), field);
        assert_ne!(review().unwrap(), context);
        fs::write(
            &file,
            format!("{source}\n@hug.get('/{{slug}}')\ndef overlap(slug: str): return slug\n"),
        )
        .unwrap();
        assert!(review().is_err());
        fs::write(&file, source.replace("{'_actor': member}", "unknown")).unwrap();
        assert!(review().is_err());
    }

    #[test]
    fn keyed_section_writer_focus_is_relative_to_one_verified_call() {
        use serde_json::json;
        let dir = tempfile::tempdir().unwrap();
        let file = dir.path().canonicalize().unwrap().join("desk.py");
        let app = r#"import hug
raise RuntimeError('never import')
def identify(request) -> str: raise PermissionError
def send(note: str, *, _actor: str) -> str: return note

def notes(*, title: str):
    return hug.column(hug.heading(title), hug.form(send, key="message"))

@hug.page("/desk", provide={"_actor": identify})
def desk(*, _actor):
    return hug.column(notes(title="Report"))

@hug.page("/returns", provide={"_actor": identify})
def returns(*, _actor):
    return hug.column(hug.text("private-canary"), notes(title="Notify"), key="returning")
"#;
        fs::write(&file, app).unwrap();
        let review = |address: &str| {
            page_context(
                &file,
                "returns",
                "/returns",
                &Snapshot::read(&file).unwrap(),
                Some(address),
                None,
            )
        };
        let field = review("0.1.1/field/note").unwrap();
        let data = json!(field);
        assert_eq!(data["actor"]["name"], "identify");
        assert_eq!(
            data["focus"],
            json!({"kind":"form","target":"send","binding":null,"key":"message","section":"notes","part":"field","field":"note"})
        );
        assert!(!data.to_string().contains("canary"));
        let snapshot = Snapshot::read(&file).unwrap();
        let other = page_context(
            &file,
            "desk",
            "/desk",
            &snapshot,
            Some("0.0.1/field/note"),
            None,
        )
        .unwrap();
        assert_ne!(other.focus, field.focus);
        assert!(page_context(
            &file,
            "desk",
            "/desk",
            &snapshot,
            Some("0.1.1/field/note"),
            None
        )
        .is_err());
        let doc = pages::describe(&file, "returns", &snapshot)
            .unwrap()
            .unwrap();
        assert_eq!(doc["page"]["root"]["children"][1]["kind"], "form_section");
        assert_eq!(doc["sections"][0]["writer"]["node"], json!([1]));
        let outer = review("0.1").unwrap();
        assert_eq!(json!(outer)["focus"]["kind"], "form_section");
        let heading = review("0.1.0").unwrap().focus.unwrap();
        assert_eq!(heading.required_section(), Some("notes"));
        assert_eq!(json!(heading)["kind"], "heading");
        for (address, flags) in [
            ("0.1.1", vec![]),
            ("0.1.1/action", vec!["--focus-action"]),
            ("0.1.1/result", vec!["--focus-result"]),
            ("0.1.1/field/note", vec!["--focus-field", "note"]),
        ] {
            let focus = review(address).unwrap().focus.unwrap();
            assert!(!focus.in_scope(&Default::default()));
            assert!(focus.in_scope(&["notes".to_owned()].into()));
            let mut cmd = Command::new("hug");
            focus.append(&mut cmd);
            assert!(cmd
                .get_args()
                .eq(["--focus-node", "0.1.1"].into_iter().chain(flags)));
        }
        for bad in [
            "0.1/action",
            "0.1.0/action",
            "0.1.01",
            "0.1.2/result",
            "0.1.1.1/action",
            "0.1.1/field/_actor",
            "0.1.1/field/missing",
            "0.0.1",
        ] {
            assert!(review(bad).is_err(), "{bad}");
        }
        fs::write(&file, app.replace("message", "changed")).unwrap();
        assert_ne!(field, review("0.1.1/field/note").unwrap());
        assert!(page_context(
            &file,
            "returns",
            "/returns",
            &snapshot,
            Some("0.1.1/field/note"),
            None
        )
        .is_err());
        for bad in [
            app.replace(", key=\"message\"", ""),
            app.replace("note: str", "other: str"),
            app.replace("hug.heading(title)", "unknown(title)"),
            app.replace("provide={\"_actor\": identify}", "provide=unknown"),
        ] {
            fs::write(&file, bad).unwrap();
            assert!(review("0.1.1/field/note").is_err());
        }
        let public = app
            .replace(", *, _actor: str", "")
            .replace(", provide={\"_actor\": identify}", "")
            .replace("(*, _actor)", "()");
        fs::write(&file, public).unwrap();
        assert!(review("0.1.1/field/note").unwrap().actor.is_none());
    }

    #[test]
    fn public_record_form_subtargets_emit_separate_flags_without_importing() {
        let dir = tempfile::tempdir().unwrap();
        let file = dir.path().canonicalize().unwrap().join("parts.py");
        fs::write(
            &file,
            "from dataclasses import dataclass
import hug
raise RuntimeError('do not import')
@dataclass
class Parcel:
    weight: float

def ship(parcel: Parcel) -> str:
    return 'private-canary'

@hug.page('/')
def home():
    return hug.form(ship)
",
        )
        .unwrap();
        let snapshot = Snapshot::read(&file).unwrap();
        let review = |focus| page_context(&file, "home", "/", &snapshot, Some(focus), None);
        for (location, flags, part) in [
            ("0", vec![], None),
            ("0/action", vec!["--focus-action"], Some("action")),
            ("0/result", vec!["--focus-result"], Some("result")),
            (
                "0/field/parcel.weight",
                vec!["--focus-field", "parcel.weight"],
                Some("field"),
            ),
        ] {
            let placement = review(location).unwrap().focus.unwrap();
            let data = serde_json::to_value(&placement).unwrap();
            assert_eq!(data.get("part").and_then(serde_json::Value::as_str), part);
            assert_eq!(data.get("field").is_some(), part == Some("field"));
            assert!(!data.to_string().contains("canary"));
            let mut cmd = Command::new("hug");
            placement.append(&mut cmd);
            assert!(cmd
                .get_args()
                .eq(["--focus-node", "0"].into_iter().chain(flags)));
        }
        for bad in [
            "0/field/parcel",
            "0/field/weight",
            "0/field/parcel._weight",
            "0/field/parcel..weight",
            "0/field/",
            "0/field",
            "0/action/result",
            "0//action",
            "0/result/",
            "0.0/action",
        ] {
            assert!(review(bad).is_err(), "{bad}");
        }
    }

    #[test]
    fn warn_for_partial_page_but_never_focus_unverified_python() {
        let dir = tempfile::tempdir().unwrap();
        let file = dir.path().canonicalize().unwrap().join("view.py");
        fs::write(&file, "import hug\n@hug.page('/')\ndef home(): return hug.column(hug.text('Hello'), hug.row(unknown('private-canary')))\n").unwrap();
        let snapshot = Snapshot::read(&file).unwrap();
        let review = |focus| page_context(&file, "home", "/", &snapshot, focus, None);
        let context = review(None).unwrap();
        assert!(context.actor.is_none() && context.opaque);
        assert!(!serde_json::to_string(&context).unwrap().contains("canary"));
        assert!(review(Some("0.0")).unwrap().opaque);
        assert!(review(Some("0.1.0")).is_err());
        assert!(review(Some("0.2")).is_err());
    }
}
