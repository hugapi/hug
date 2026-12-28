//! A focus request narrows the initial location inside the reviewed module.
//! It never creates an entry point or changes which tools may be invoked.
use super::STALE;
use hug_source::{adaptive::visual, Symbol};
use serde::{Deserialize, Serialize};
use serde_json::Value;
use std::process::Command;

#[derive(Clone, Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct Focus {
    pub kind: String,
    pub name: String,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub field: Option<String>,
}
impl Focus {
    pub(crate) fn scalar_result(symbol: &Symbol) -> bool {
        matches!(
            symbol.return_type.as_deref(),
            Some("str" | "float" | "bool" | "int")
        )
    }

    pub(super) fn verify(
        &self,
        file: &str,
        symbols: &[Symbol],
        functions: &[String],
        visual: &visual::Description,
    ) -> Result<(), String> {
        if self.name.is_empty()
            || self.name.starts_with('-')
            || self.name.chars().any(char::is_control)
            || (self.kind == "field") != self.field.is_some()
        {
            return Err(STALE.into());
        }
        if self.kind == "block" {
            let mut pending = visual.design.blocks.iter().collect::<Vec<_>>();
            while let Some(item) = pending.pop() {
                if item.id == self.name && item.kind != "tool" {
                    return Ok(());
                }
                pending.extend(item.children.iter());
            }
            return Err(STALE.into());
        }
        if !functions.contains(&self.name) {
            return Err(STALE.into());
        }
        let symbol = symbols
            .iter()
            .find(|s| s.name == self.name && s.public)
            .ok_or(STALE)?;
        let result = visual
            .results
            .contains_key(&format!("{file}:{}", self.name));
        // A zero-input list reader without a visible writer still has a
        // submit action. Paged readers require a writer and never have one.
        let reader = symbol.display_rows().is_some_and(|rows| {
            rows.page_size.is_some()
                || rows
                    .after
                    .iter()
                    .chain(&rows.passive_after)
                    .any(|writer| functions.contains(writer))
        });
        match self.kind.as_str() {
            "tool" => Ok(()),
            "result" if result || Self::scalar_result(symbol) => Ok(()),
            "action" if !reader => Ok(()),
            "field"
                if !reader
                    && symbol.adaptive_fields().any(|f| {
                        Some(&f.name) == self.field.as_ref()
                            && f.control.is_some()
                            && !f.name.split('.').any(|part| part.starts_with('_'))
                    }) =>
            {
                Ok(())
            }
            _ => Err("Refresh the module and choose a visible field, action or result.".into()),
        }
    }
    pub(super) fn append(&self, command: &mut Command) {
        if self.kind == "block" {
            command.args(["--focus-block", &self.name]);
            return;
        }
        command.args(["--focus-tool", &self.name]);
        match self.kind.as_str() {
            "result" => {
                command.arg("--focus-result");
            }
            "action" => {
                command.arg("--focus-action");
            }
            "field" => {
                command.args([
                    "--focus-field",
                    self.field.as_deref().expect("verified field"),
                ]);
            }
            _ => {}
        }
    }
}

/// The address remains a page-relative path. A form subtarget changes
/// only the initial focus within that placement, never the callable.
#[derive(Debug, PartialEq, Serialize)]
pub(super) struct Placement {
    #[serde(skip)]
    address: String,
    kind: String,
    target: Option<String>,
    binding: Option<String>,
    key: Option<String>,
    section: Option<String>,
    #[serde(flatten)]
    part: Option<Part>,
}

#[derive(Debug, PartialEq, Serialize)]
#[serde(tag = "part", content = "field", rename_all = "lowercase")]
enum Part {
    Field(String),
    Action,
    Result,
}

impl Placement {
    pub(super) fn required_section(&self) -> Option<&str> {
        if !matches!(
            self.kind.as_str(),
            "section" | "form_section" | "table_section"
        ) {
            self.section.as_deref()
        } else {
            None
        }
    }

    pub(super) fn in_scope(&self, sections: &std::collections::BTreeSet<String>) -> bool {
        self.required_section().is_none_or(|s| sections.contains(s))
    }

    pub(super) fn matches_numeric(&self, root: &Value) -> bool {
        let Ok(indices) = page_indices(&self.address) else {
            return false;
        };
        let mut node = root;
        for index in indices {
            let Some(child) = node["children"].get(index) else {
                return false;
            };
            node = child;
        }
        node["kind"] == self.kind
            && self.key.as_deref() == node["key"].as_str()
            && match &self.part {
                Some(Part::Field(name)) => node["fields"]
                    .as_array()
                    .is_some_and(|items| items.iter().any(|item| item == name)),
                _ => true,
            }
    }

    pub(super) fn append(&self, cmd: &mut Command) {
        cmd.args(["--focus-node", &self.address]);
        match &self.part {
            Some(Part::Field(name)) => {
                cmd.args(["--focus-field", name]);
            }
            Some(Part::Action) => {
                cmd.arg("--focus-action");
            }
            Some(Part::Result) => {
                cmd.arg("--focus-result");
            }
            None => {}
        }
    }
}

// Match the inert form preview. A partially projected form is an opaque
// unit in the canvas and cannot offer any of its individual controls.
fn supported_input(input: &Value) -> bool {
    if !input["name"].as_str().is_some_and(|name| {
        name.len() <= 2048
            && name.split('.').all(|p| {
                !p.is_empty() && !p.starts_with(['_', '-']) && !p.chars().any(char::is_control)
            })
    }) {
        return false;
    }
    let Some(kind) = input["control"].as_str() else {
        return false;
    };
    match kind.strip_prefix("nullable_").unwrap_or(kind) {
        "text" | "textarea" | "email" | "number" | "integer" | "date" | "time"
        | "datetime-local" | "checkbox" => true,
        "select" => {
            input["choices"].as_array().is_some_and(|c| !c.is_empty())
                || matches!(input["type"].as_str(), Some("bool" | "bool | None"))
        }
        "repeatable_text" => input["max_items"].is_u64(),
        "repeatable_record" => {
            input["max_items"].is_u64()
                && input["item_fields"].as_array().is_some_and(|items| {
                    !items.is_empty()
                        && items.iter().all(|item| {
                            item["item_fields"].is_null()
                                && item["reference"] != true
                                && supported_input(item)
                        })
                })
        }
        _ => false,
    }
}

fn form_part(node: &Value, suffix: Option<&str>) -> Result<Option<Part>, String> {
    const CHOOSE: &str =
        "Reopen the page and choose a visible input, action or result on a supported form.";
    let inputs = node["preview_inputs"].as_array().ok_or(CHOOSE)?;
    let names = node["fields"].as_array().ok_or(CHOOSE)?;
    if node["kind"] != "form"
        || !node["library_target"].is_null()
        || !node["target"].is_string()
        || names.len() != inputs.len()
        || !names
            .iter()
            .zip(inputs)
            .all(|(name, input)| *name == input["name"] && supported_input(input))
    {
        return Err(CHOOSE.into());
    }
    match suffix {
        None => Ok(None),
        Some("action") => Ok(Some(Part::Action)),
        Some("result") => Ok(Some(Part::Result)),
        Some(suffix) => {
            let field = suffix
                .strip_prefix("field/")
                .filter(|s| names.iter().any(|name| name == *s))
                .ok_or(CHOOSE)?;
            Ok(Some(Part::Field(field.into())))
        }
    }
}

// Numeric pages can mix statically known components with expressions that
// depend on the chosen ID. Only project fixed leaves at their exact addresses.
pub(crate) fn numeric_focus(
    module: &std::path::Path,
    source: &str,
    root: &hug_source::LayoutNode,
    model: &Value,
) -> Vec<String> {
    let mut addresses = Vec::new();
    let mut pending = vec![(root, model, "0".to_owned())];
    let writers: std::collections::BTreeSet<_> =
        hug_source::adaptive::module_from_text(module, source)
            .map(|(symbols, _)| {
                symbols
                    .into_iter()
                    .filter(|s| {
                        s.public
                            && s.authored_surfaces.is_empty()
                            && !s.has_private_input
                            && s.placeholder_line.is_none()
                    })
                    .map(|s| s.name)
                    .collect()
            })
            .unwrap_or_default();
    while let Some((node, data, address)) = pending.pop() {
        match node.kind.as_str() {
            "heading" | "text" if node.properties.contains_key("text") => addresses.push(address),
            "form"
                if node
                    .form_source()
                    .is_some_and(|file| std::path::Path::new(file) == module)
                    && node
                        .target
                        .as_ref()
                        .is_some_and(|target| writers.contains(target))
                    && node
                        .properties
                        .get("key")
                        .is_some_and(|p| hug_source::valid_component_key(&p.value))
                    && form_part(data, None).is_ok() =>
            {
                addresses.push(address)
            }
            "row" | "column" => {
                for (i, child) in node.children.iter().enumerate().rev() {
                    pending.push((child, &data["children"][i], format!("{address}.{i}")));
                }
            }
            _ => (),
        }
    }
    addresses
}

// The editable tree stops at the helper call. Runtime expands its root
// at that same address. Only follow a definition used at this exact call.
fn shared_child<'a>(
    doc: &'a Value,
    call: &Value,
    parent: &[usize],
    relative: &[usize],
) -> Result<(&'a Value, String), String> {
    let name = call["properties"]["section"]["value"]
        .as_str()
        .ok_or(STALE)?;
    let mut definitions = doc["sections"]
        .as_array()
        .ok_or(STALE)?
        .iter()
        .filter(|s| s["name"] == name);
    let section = definitions.next().ok_or(STALE)?;
    let usage = serde_json::json!(parent);
    if definitions.next().is_some()
        || !section["uses"].as_array().is_some_and(|uses| {
            uses.iter()
                .any(|u| u["page"] == doc["name"] && u["path"] == usage)
        })
    {
        return Err(STALE.into());
    }
    let root = &section["root"];
    let mut child = root;
    for &index in relative {
        if !matches!(child["kind"].as_str(), Some("row" | "column")) {
            return Err(STALE.into());
        }
        child = child["children"].get(index).ok_or(STALE)?;
    }
    match call["kind"].as_str() {
        Some("section") if section.get("reader").is_none() && section.get("writer").is_none() => {
            if !matches!(
                child["kind"].as_str(),
                Some("row" | "column" | "heading" | "text" | "image" | "link")
            ) {
                return Err(STALE.into());
            }
        }
        Some("table_section") => verify_control(doc, parent, root, &section["reader"], "table")?,
        Some("form_section") => verify_control(doc, parent, root, &section["writer"], "form")?,
        _ => return Err(STALE.into()),
    }
    Ok((child, name.to_owned()))
}

// Control sections are exactly a heading and a keyed control. Even focusing
// the heading opens that control in the same page and provider context.
fn verify_control(
    doc: &Value,
    parent: &[usize],
    root: &Value,
    control: &Value,
    kind: &str,
) -> Result<(), String> {
    let [heading, child] = root["children"].as_array().ok_or(STALE)?.as_slice() else {
        return Err(STALE.into());
    };
    if root["kind"] != "column"
        || heading["kind"] != "heading"
        || child["kind"] != kind
        || control["node"] != serde_json::json!([1])
        || !control["target"].is_string()
        || child["target"] != control["target"]
        || !child["properties"]["key"]["value"]
            .as_str()
            .is_some_and(hug_source::valid_component_key)
    {
        return Err(STALE.into());
    }
    if doc.get("actor").is_some() {
        let mut path = parent.to_owned();
        path.push(1);
        let path = serde_json::json!(path);
        if !doc["controls"].as_array().is_some_and(|controls| {
            controls.iter().any(|c| {
                c["node"] == path
                    && c["kind"] == kind
                    && ["target", "path", "line", "receives_actor"]
                        .iter()
                        .all(|field| c[*field] == control[*field])
            })
        }) {
            return Err(STALE.into());
        }
    } else if control["receives_actor"] != false {
        return Err(STALE.into());
    }
    Ok(())
}

pub(super) fn placement(doc: &Value, location: &str) -> Result<Placement, String> {
    let root = &doc["page"]["root"];
    let (address, suffix) = location
        .split_once('/')
        .map_or((location, None), |(a, s)| (a, Some(s)));
    if doc.get("page_parameter").is_some()
        && !doc["numeric_focus"]
            .as_array()
            .is_some_and(|allowed| allowed.iter().any(|item| item == address))
    {
        return Err(
            "Choose literal text, a heading or a keyed local form on this saved page.".into(),
        );
    }
    let indices = page_indices(address)?;
    let mut node = root;
    let mut helper = None;
    for (depth, &index) in indices.iter().enumerate() {
        if matches!(
            node["kind"].as_str(),
            Some("section" | "form_section" | "table_section")
        ) {
            if doc.get("page_parameter").is_some() {
                return Err(STALE.into());
            }
            let (parent, relative) = indices.split_at(depth);
            let (child, name) = shared_child(doc, node, parent, relative)?;
            node = child;
            helper = Some(name);
            break;
        }
        node = node["children"].get(index).ok_or(STALE)?;
    }
    if matches!(node["kind"].as_str(), None | Some("opaque")) {
        return Err("Choose a visible component on the saved page.".into());
    }
    // Even whole-form focus requires a fully projected shared writer.
    let part = if (helper.is_some() && node["kind"] == "form") || suffix.is_some() {
        form_part(node, suffix)?
    } else {
        None
    };
    // Never echo defaults, examples, page content or provider values.
    let text = |value: &Value| value.as_str().map(str::to_owned);
    Ok(Placement {
        address: address.to_owned(),
        kind: text(&node["kind"]).ok_or(STALE)?,
        target: text(&node["target"]),
        binding: text(&node["binding"]),
        key: text(&node["properties"]["key"]["value"]),
        section: helper.or_else(|| text(&node["properties"]["section"]["value"])),
        part,
    })
}

fn page_indices(address: &str) -> Result<Vec<usize>, String> {
    let mut indices = Vec::new();
    let mut parts = address.split('.');
    if parts.next() != Some("0") {
        return Err(STALE.into());
    }
    // Flutter accepts at most 64 page steps, each up to six digits.
    for (depth, part) in parts.enumerate() {
        if depth >= 64 || part.len() > 6 {
            return Err(STALE.into());
        }
        let index = part.parse::<usize>().map_err(|_| STALE)?;
        if index.to_string() != part {
            return Err(STALE.into());
        }
        indices.push(index);
    }
    Ok(indices)
}

#[test]
fn page_focus_requires_a_known_canonical_position() {
    let tree = serde_json::json!({"kind":"column","children":[{"kind":"form"},{"kind":"opaque"}]});
    let page = |root: &Value, location: &str| {
        placement(&serde_json::json!({"page":{"root":root}}), location)
    };
    for path in ["0", "0.0"] {
        assert!(page(&tree, path).is_ok());
    }
    for path in ["1", "0.", "0.-1", "0.00", "0.+0", "0.0.0", "0.1", "0.2"] {
        assert!(page(&tree, path).is_err());
    }
    let deep = (0..65).fold(
        tree,
        |child, _| serde_json::json!({"kind":"column","children":[child]}),
    );
    assert!(page(&deep, &format!("0{}", ".0".repeat(64))).is_ok());
    assert!(page(&deep, &format!("0{}", ".0".repeat(65))).is_err());
}

#[test]
fn refuse_individual_targets_on_incomplete_or_indirect_forms() {
    use serde_json::json;
    let placement =
        |root: &Value, location: &str| placement(&json!({"page":{"root":root}}), location);
    let mut form = json!({"kind":"form", "target":"store", "fields":["note"], "preview_inputs":[{"name":"note", "control":"text"}]});
    for patch in [
        json!({"kind":"form_section"}),
        json!({"kind":"table"}),
        json!({"library_target":"pkg.store"}),
        json!({"preview_inputs":[]}),
        json!({"preview_inputs":[{"name":"note"}]}),
        json!({"preview_inputs":[{"name":"note","control":"other"}]}),
        json!({"preview_inputs":[{"name":"other","control":"text"}]}),
        json!({"fields":["parcel._id"],"preview_inputs":[{"name":"parcel._id","control":"text"}]}),
    ] {
        let mut invalid = form.clone();
        invalid
            .as_object_mut()
            .unwrap()
            .extend(patch.as_object().unwrap().clone());
        assert!(placement(&invalid, "0").is_ok());
        for location in ["0/field/note", "0/field/parcel._id", "0/action", "0/result"] {
            assert!(
                placement(&invalid, location).is_err(),
                "{location} {invalid}"
            );
        }
    }
    form["preview_inputs"][0] = json!({"name":"note","control":"repeatable_record","max_items":32,"item_fields":[{"name":"title","control":"text"}]});
    assert!(placement(&form, "0/field/note").is_ok());
    assert!(placement(&form, "0/field/note.title").is_err());
    form["preview_inputs"][0]["item_fields"][0] = Value::Null;
    assert!(placement(&form, "0/action").is_err());
}

#[test]
fn scalar_focus_needs_a_visible_tool_with_a_supported_return_annotation() {
    let file = "quotes.py";
    let name = "quote";
    let focus = Focus {
        kind: "result".into(),
        name: name.into(),
        field: None,
    };
    for (suffix, scalar) in [
        (" -> str", true),
        (" -> bool", true),
        (" -> float", true),
        (" -> int", true),
        ("", false),
        (" -> None", false),
        (" -> int | None", false),
        (" -> list[str]", false),
        (" -> dict[str, int]", false),
        (" -> bytes", false),
    ] {
        // The body is deliberately identical. Never infer a result from it.
        let source = format!("def {name}(){suffix}:\n    return 10\n");
        let (symbols, _) =
            hug_source::adaptive::module_from_text(std::path::Path::new(file), &source).unwrap();
        let visual = visual::describe(&symbols, "", file).unwrap();
        let visible = [name.to_owned()];
        assert_eq!(Focus::scalar_result(&symbols[0]), scalar, "{suffix}");
        assert_eq!(
            focus.verify(file, &symbols, &visible, &visual).is_ok(),
            scalar,
            "{suffix}"
        );
        assert!(focus.verify(file, &symbols, &[], &visual).is_err());
        let forged = Focus {
            field: Some("value".into()),
            ..focus.clone()
        };
        assert!(forged.verify(file, &symbols, &visible, &visual).is_err());
        let action = Focus {
            kind: "action".into(),
            ..focus.clone()
        };
        assert!(action.verify(file, &symbols, &visible, &visual).is_ok());
    }
}

#[test]
fn zero_input_reader_action_requires_a_visible_manual_form() {
    let file = "activities.py";
    let source = r#"from dataclasses import dataclass
from pathlib import Path

@dataclass
class Activity:
    title: str

_items = []
def create_activity(activity: Activity):
    _items.append(activity)

def activities() -> list[Activity]:
    return _items

def export_log() -> list[Activity]:
    Path("calls").touch()
    return _items
"#;
    let (symbols, _) =
        hug_source::adaptive::module_from_text(std::path::Path::new(file), source).unwrap();
    let visual = visual::describe(&symbols, "", file).unwrap();
    let all = [
        "create_activity".to_owned(),
        "activities".to_owned(),
        "export_log".to_owned(),
    ];
    let action = |name: &str| Focus {
        kind: "action".into(),
        name: name.into(),
        field: None,
    };
    for name in ["activities", "export_log"] {
        assert!(visual.results.contains_key(&format!("{file}:{name}")));
        assert!(action(name).verify(file, &symbols, &[], &visual).is_err());
        assert!(action(name)
            .verify(file, &symbols, &all[1..], &visual)
            .is_ok());
    }
    assert!(action("activities")
        .verify(file, &symbols, &all, &visual)
        .is_err());
    let manual = action("export_log");
    manual.verify(file, &symbols, &all, &visual).unwrap();
    let mut command = Command::new("hug");
    manual.append(&mut command);
    assert!(command
        .get_args()
        .eq(["--focus-tool", "export_log", "--focus-action"]));
}

#[test]
fn nested_display_and_guarded_table_use_exact_section_addresses() {
    use super::{native::page_context, pages, Snapshot};
    use serde_json::json;
    let dir = tempfile::tempdir().unwrap();
    let file = dir.path().canonicalize().unwrap().join("desk.py");
    let source = r#"import hug
raise AssertionError("no import")
def identify(request) -> str: raise PermissionError
def rows(*, _actor, cursor=None, limit=10): raise AssertionError("no reads")

def intro(*, title: str):
    return hug.column(hug.heading(title), hug.row(hug.text("private-canary")))

def inventory(*, title: str):
    return hug.column(hug.heading(title), hug.table(rows, key="stock", columns=["title"]))

@hug.page("/desk", provide={"_actor": identify})
def desk(*, _actor):
    return hug.column(intro(title="One"), hug.row(inventory(title="Books")), intro(title="Two"))
"#;
    std::fs::write(&file, source).unwrap();
    let snapshot = Snapshot::read(&file).unwrap();
    let doc = pages::describe(&file, "desk", &snapshot).unwrap().unwrap();
    let review = |address| page_context(&file, "desk", "/desk", &snapshot, Some(address), None);
    for (address, kind, helper) in [
        ("0.0.1", "row", "intro"),
        ("0.0.1.0", "text", "intro"),
        ("0.2.1.0", "text", "intro"),
        ("0.1.0.0", "heading", "inventory"),
        ("0.1.0.1", "table", "inventory"),
    ] {
        let context = review(address).unwrap();
        let data = json!(context);
        assert_eq!(data["actor"]["name"], "identify");
        assert_eq!(data["focus"]["kind"], kind);
        assert!(!data.to_string().contains("canary"));
        let focus = context.focus.unwrap();
        assert!(!focus.in_scope(&Default::default()));
        assert!(focus.in_scope(&[helper.to_owned()].into()));
        let mut cmd = Command::new("hug");
        focus.append(&mut cmd);
        assert!(cmd.get_args().eq(["--focus-node", address]));
    }
    assert_ne!(review("0.0.1.0").unwrap(), review("0.2.1.0").unwrap());
    let table = "0.1.0.1";
    let data = json!(review(table).unwrap());
    assert_eq!(
        data["focus"],
        json!({"kind":"table","target":"rows","key":"stock","binding":null,"section":"inventory"})
    );
    for bad in [
        "0.2.1.1",
        "0.1.0.1.0",
        "0.1.0.1/action",
        "0.1.0.1/result",
        "0.0.1/field/title",
    ] {
        assert!(review(bad).is_err(), "{bad}");
    }
    for pointer in [
        "/sections/1/reader/node",
        "/sections/1/uses/0/path",
        "/sections/1/reader/target",
        "/controls/0/receives_actor",
        "/controls/0/node",
    ] {
        let mut incomplete = doc.clone();
        *incomplete.pointer_mut(pointer).unwrap() = Value::Null;
        assert!(placement(&incomplete, table).is_err(), "{pointer}");
        assert!(placement(&incomplete, "0.1.0.0").is_err(), "{pointer}");
    }
    let mut numeric = doc.clone();
    numeric["page_parameter"] = json!("number");
    numeric["numeric_focus"] = json!([table]);
    assert!(placement(&numeric, table).is_err());
    std::fs::write(&file, source.replace("stock", "changed")).unwrap();
    assert!(review(table).is_err());
}
