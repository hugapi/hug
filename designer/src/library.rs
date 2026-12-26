//! Static views of one library chosen by the launcher. The browser can
//! request a public module, never a root, interpreter or import expression.
use hug_source::library::{self, Callable};
use serde_json::{json, Value};
use sha2::{Digest, Sha256};
use std::{
    collections::BTreeMap,
    path::{Path, PathBuf},
};

mod composition;
pub(crate) use composition::{Form, Undo};

const ROOT: &str = "Choose an existing library directory without links.";
const SCOPE: &str = "Choose a public module in the selected package.";
const CHANGED: &str = "The selected function changed origin. Reopen the library to review it.";

pub(crate) struct Library {
    root: PathBuf,
    kind: String,
    module: String,
    selected: Option<Selection>,
    project: Option<PathBuf>,
    history: std::sync::Mutex<Option<Box<composition::History>>>,
}

struct Selection {
    name: String,
    origin: String,
    evidence: &'static str,
}

impl Library {
    pub fn open(root: &Path, kind: &str, target: &str) -> Result<Self, String> {
        if !matches!(kind, "project" | "stdlib" | "installed") || target.is_empty() {
            return Err(SCOPE.into());
        }
        if !root.is_absolute() || !root.symlink_metadata().is_ok_and(|m| m.is_dir()) {
            return Err(ROOT.into());
        }
        let root = root.canonicalize().map_err(|_| ROOT)?;
        // Follow the CLI's module-first selection. Only the trusted launch
        // target may name a leaf, including an unverified extension member.
        let (module, selected) = match library::browse(&root, target) {
            Ok(_) => (target, None),
            Err(error) => {
                let (module, _) = target.rsplit_once('.').ok_or(error)?;
                let call = library::resolve(&root, target)?;
                (
                    module,
                    Some(Selection {
                        name: call.name,
                        origin: call.origin,
                        evidence: call.evidence,
                    }),
                )
            }
        };
        Ok(Self {
            root,
            kind: kind.into(),
            module: module.into(),
            selected,
            project: None,
            history: Default::default(),
        })
    }

    pub fn catalog(&self, module: Option<&str>) -> Result<Value, String> {
        self.projection(module).map(|(json, _)| json)
    }

    fn projection(&self, module: Option<&str>) -> Result<(Value, library::Catalog), String> {
        let top = self.module.split('.').next().unwrap();
        let initial = module.is_none();
        let module = module.unwrap_or(&self.module);
        let selected = self.selected.as_ref().filter(|_| module == self.module);
        if module.split('.').next() != Some(top) {
            return Err(SCOPE.into());
        }
        if self.root.canonicalize().map_err(|_| ROOT)? != self.root {
            return Err(ROOT.into());
        }
        let mut catalog = match selected {
            None => library::browse(&self.root, module)?,
            Some(s) => library::browse_for(&self.root, &format!("{module}.{}", s.name))?,
        };
        let selected_module = catalog.selected.as_ref().ok_or(SCOPE)?;
        if let Some(selection) = selected {
            let target = format!("{module}.{}", selection.name);
            if catalog.modules.iter().any(|m| m.name == target) {
                return Err(CHANGED.into());
            }
            let call = catalog
                .callables
                .iter()
                .find(|c| c.name == selection.name)
                .ok_or(CHANGED)?;
            if call.origin != selection.origin || call.evidence != selection.evidence {
                return Err(CHANGED.into());
            }
        }

        let mut callables = Vec::new();
        // Re-exports can share a declaration. Bound the extra field data
        // expanded into each result, keeping a directly selected leaf visible.
        let mut remaining = 32_768usize;
        let mut partial = false;
        for call in &catalog.callables {
            let fields = call.symbol.as_ref().map_or(0, |symbol| symbol.fields.len());
            if fields > remaining && selected.is_none_or(|s| s.name != call.name) {
                partial = true;
                continue;
            }
            remaining = remaining.saturating_sub(fields);
            callables.push(describe(module, call));
        }
        if partial {
            catalog
                .warnings
                .push("Partial listing. Open a qualified function for details.".into());
        }
        // Freshness hint for this view only. A trusted operation must check
        // its own selection, origin and live signature before use.
        let mut result = json!({
            "kind": self.kind, "top": top, "module": module,
            "parent": module.rsplit_once('.').map(|(parent, _)| parent),
            "module_kind": selected_module.kind,
            "modules": catalog.modules, "warnings": catalog.warnings,
        });
        result["callables"] = Value::Array(callables);
        let mut hash = Sha256::new();
        hash.update(self.root.as_os_str().as_encoded_bytes());
        serde_json::to_writer(&mut hash, &catalog.revisions).map_err(|_| ROOT)?;
        serde_json::to_writer(&mut hash, &result).map_err(|_| ROOT)?;
        result["revision"] = json!(format!("{:x}", hash.finalize()));
        result["selected"] = json!(selected.filter(|_| initial).map(|s| &s.name));
        Ok((result, catalog))
    }

    pub fn plan(
        &self,
        module: &str,
        name: &str,
        revision: &str,
        types: &BTreeMap<String, String>,
    ) -> Result<Plan, String> {
        self.selection(module, name, revision, types)
            .map(|(plan, _)| plan)
    }

    pub(crate) fn selection(
        &self,
        module: &str,
        name: &str,
        revision: &str,
        types: &BTreeMap<String, String>,
    ) -> Result<(Plan, library::Catalog), String> {
        let (view, catalog) = self.projection(Some(module))?;
        if view["revision"] != revision
            || !view["callables"]
                .as_array()
                .is_some_and(|items| items.iter().any(|c| c["name"] == name))
        {
            return Err(
                "Library changed. Refresh the module and review this function again.".into(),
            );
        }
        let call = catalog
            .callables
            .iter()
            .find(|c| c.name == name)
            .ok_or(SCOPE)?;
        let target = format!("{module}.{name}");
        if catalog.modules.iter().any(|child| child.name == target) {
            return Err("A module also has this name. Choose an unambiguous function.".into());
        }
        let scalar = |value: &str| matches!(value, "str" | "bool" | "int" | "float");
        if types.len() > 128
            || types.iter().any(|(key, value)| {
                key.len() > 128
                    || !key.starts_with(|c: char| c.is_ascii_alphabetic())
                    || !key.chars().all(|c| c.is_ascii_alphanumeric() || c == '_')
                    || hug_source::hide_default(key)
                    || !scalar(value)
            })
        {
            return Err("Choose public input names and supported scalar types.".into());
        }
        if let Some(symbol) = call.symbol.as_ref() {
            if symbol.requires_private_input || !symbol.authored_surfaces.is_empty() {
                return Err("Use the registered application to preserve its access rules.".into());
            }
            if types
                .keys()
                .any(|key| !symbol.fields.iter().any(|field| field.name == *key))
            {
                return Err("Choose only inputs in the selected signature.".into());
            }
            for field in &symbol.fields {
                if matches!(field.binding, "var_positional" | "var_keyword") {
                    return Err("Select a function with named scalar inputs. Variadic inputs cannot be projected.".into());
                }
                if hug_source::hide_default(&field.name) || field.has_file_hint() {
                    return Err(
                        "Use an application with explicit handling for sensitive inputs and files."
                            .into(),
                    );
                }
                if symbol.evidence == "stub" && !types.contains_key(&field.name) {
                    return Err(format!(
                        "Choose an explicit scalar type for {} before running.",
                        field.name
                    ));
                }
            }
            // A declaration stub can inform a choice but never imposes a
            // runtime type. Check Python defaults separately from annotations.
            if symbol.evidence != "stub" {
                hug_author::check_library_inputs(symbol, types)?;
            }
        }
        let receipt = library::review(&self.root, &self.kind, &target, call, &catalog)?;
        Ok((
            Plan {
                root: self.root.clone(),
                receipt,
                target,
                origin: call.origin.clone(),
                kind: self.kind.clone(),
            },
            catalog,
        ))
    }
}

#[derive(PartialEq)]
pub(crate) struct Plan {
    pub root: PathBuf,
    pub receipt: String,
    pub target: String,
    pub origin: String,
    pub kind: String,
}

// A doc summary or a public Literal can itself quote a local path. Hide
// such display text without losing a positional-only '/' in a signature.
pub(crate) fn display(text: &str) -> Option<&str> {
    let path = text.contains('\\')
        || text
            .split(|c: char| c.is_whitespace() || "'\"()[]=:,<>`{}|".contains(c))
            .any(|word| word.starts_with('/') && word.len() > 1);
    (!path && !text.is_empty()).then_some(text)
}

// A missing declaration does not establish that a scalar will work.
// Give the same advice in both hosts and on the reviewed page, without
// changing type choices or treating a suggestion as a requirement.
fn scalar_guidance(call: &Callable) -> Option<&'static str> {
    let symbol = call.symbol.as_ref()?;
    if !symbol.library_bindable || symbol.requires_private_input || symbol.fields.len() > 32 {
        return None;
    }
    let unknown = symbol.fields.iter().enumerate().any(|(i, field)| {
        field.annotation.is_none()
            && !field.has_file_hint()
            && !hug_source::hide_default(&field.name)
            && !matches!(field.binding, "var_positional" | "var_keyword")
            && !call.suggestions.iter().any(|hint| hint.name == field.name)
            && !call
                .stub
                .as_ref()
                .is_some_and(|stub| stub.fields.get(i).is_some_and(|f| f.annotation.is_some()))
    });
    unknown.then_some("Check unknown input types in the library docs. Each field sends one value. Comma-separated text stays a string. Prepare numeric sequences in Python.")
}

fn describe(module: &str, call: &Callable) -> Value {
    let mut warnings = Vec::new();
    warnings.extend(scalar_guidance(call));
    let mut fields = Vec::new();
    if let Some(symbol) = &call.symbol {
        warnings.extend(symbol.warnings.iter().filter_map(|w| display(w)));
        if symbol.requires_private_input {
            warnings.push(hug_source::PRIVATE_INPUT_GUIDANCE);
        }
        if !symbol.authored_surfaces.is_empty() {
            warnings.push("Use the registered application to preserve its access rules.");
        }
        // StaticField.annotation contains both declarations and types
        // inferred from literal defaults. Keep that distinction on screen.
        for (index, field) in symbol.fields.iter().enumerate() {
            let inferred = field.inferred_from_default;
            let ty = field.annotation.as_deref().and_then(display);
            let stub = if symbol.evidence == "stub" {
                Some(field)
            } else {
                call.stub.as_ref().and_then(|s| s.fields.get(index))
            };
            fields.push(json!({
                "name": field.name, "binding": field.binding, "required": field.required,
                "type": ty.filter(|_| !inferred && symbol.evidence != "stub"),
                "inferred_type": ty.filter(|_| inferred),
                "default": field.default.as_deref().and_then(display),
                "control": field.control, "reason": display(&field.reason),
                "stub_type": stub.filter(|f| !f.inferred_from_default)
                    .and_then(|f| f.annotation.as_deref()).and_then(display),
            }));
        }
    }
    if call.evidence == "unverified" {
        warnings
            .push("Compiled member. Static inspection cannot verify its existence or signature.");
    }
    let mut result = json!({
        "name": call.name, "target": format!("{module}.{}", call.name), "origin": call.origin,
        "evidence": call.evidence, "doc": display(&call.doc).unwrap_or_default(),
        "signature": call.signature.as_deref().and_then(display),
        "stub_signature": call.stub_signature.as_deref().and_then(display),
        "overloads": call.overloads.iter().filter_map(|s| display(s)).collect::<Vec<_>>(),
        "suggestions": call.suggestions, "warnings": warnings,
    });
    result["fields"] = Value::Array(fields);
    result
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::fs;
    use tempfile::tempdir;

    #[test]
    fn selected_alias_keeps_origin_and_navigation_is_package_scoped() {
        let dir = tempdir().unwrap();
        let root = dir.path();
        let marker = root.join("imported");
        fs::create_dir_all(root.join("parcel/rates")).unwrap();
        fs::write(root.join("parcel/__init__.py"),
            format!("from .rates.box import quote as shipping\n__all__ = ['shipping']\nopen({marker:?}, 'w')\ndef hidden(): pass\n")).unwrap();
        fs::write(root.join("parcel/rates/box.py"),
            format!("open({marker:?}, 'w')\ndef quote(weight, /, *, express=False):\n    '''Price a parcel.'''\n    return weight * 1.25\n")).unwrap();
        fs::write(
            root.join("parcel/rates/box.pyi"),
            "def quote(weight: float, /, *, express: bool = ...) -> float: ...\n",
        )
        .unwrap();
        fs::write(root.join("parcel/rates/broken.py"), "syntax error").unwrap();
        fs::write(root.join("parcel/rates/_private.py"), "def private(): pass").unwrap();
        fs::write(root.join("parcel_other.py"), "def outside(): pass").unwrap();

        let lib = Library::open(root, "installed", "parcel.shipping").unwrap();
        let first = lib.catalog(None).unwrap();
        assert_eq!(first["kind"], "installed");
        assert_eq!(first["module_kind"], "package");
        assert_eq!(first["module"], "parcel");
        assert_eq!(first["top"], "parcel");
        assert!(first["parent"].is_null());
        assert_eq!(first["selected"], "shipping");
        assert_eq!(first["callables"].as_array().unwrap().len(), 1);
        let alias = &first["callables"][0];
        assert_eq!(alias["name"], "shipping");
        assert_eq!(alias["target"], "parcel.shipping");
        assert_eq!(alias["origin"], "parcel.rates.box.quote");
        assert_eq!(alias["evidence"], "reexport");
        assert_eq!(alias["doc"], "Price a parcel.");
        assert_eq!(alias["signature"], "(weight, /, *, express = False)");
        assert_eq!(alias["fields"][0]["binding"], "positional_only");
        assert!(alias["fields"][0]["type"].is_null());
        assert!(alias["fields"][0]["control"].is_null());
        assert_eq!(alias["fields"][0]["stub_type"], "float");
        assert_eq!(alias["suggestions"][0]["annotation"], "float");
        assert_eq!(alias["fields"][1]["binding"], "keyword_only");
        assert_eq!(alias["fields"][1]["default"], "False");
        assert_eq!(alias["fields"][1]["control"], "checkbox");
        assert!(alias["fields"][1]["type"].is_null());
        assert_eq!(alias["fields"][1]["inferred_type"], "bool");
        assert_eq!(alias["fields"][1]["stub_type"], "bool");
        assert_eq!(first["revision"], lib.catalog(None).unwrap()["revision"]);
        assert!(lib.catalog(Some("parcel")).unwrap()["selected"].is_null());
        let nested = lib.catalog(Some("parcel.rates")).unwrap();
        assert_eq!(nested["parent"], "parcel");
        assert_eq!(nested["modules"].as_array().unwrap().len(), 2);
        assert_eq!(nested["modules"][0]["name"], "parcel.rates.box");
        assert_eq!(nested["warnings"], json!([]));
        assert!(
            !lib.catalog(Some("parcel.rates.broken")).unwrap()["warnings"]
                .as_array()
                .unwrap()
                .is_empty()
        );
        for name in [
            "",
            "parcel_other",
            "parcel._private",
            "parcel..rates",
            "parcel.rates._private",
            "parcel.rates.box.quote",
            "parcel./etc",
            "../parcel",
        ] {
            assert!(lib.catalog(Some(name)).is_err(), "{name}");
        }
        assert!(!marker.exists());

        fs::write(
            root.join("parcel/rates/box.py"),
            "def quote(kilograms): pass\n",
        )
        .unwrap();
        let changed = lib.catalog(None).unwrap();
        assert_ne!(first["revision"], changed["revision"]);
        assert!(changed["callables"][0]["fields"][0]["stub_type"].is_null());
        assert!(!changed["warnings"].as_array().unwrap().is_empty());
        fs::write(root.join("parcel/__init__.py"), "def shipping(): pass\n").unwrap();
        assert_eq!(lib.catalog(None).unwrap_err(), CHANGED);
    }

    #[test]
    fn do_not_guess_members_or_load_a_binary() {
        let dir = tempdir().unwrap();
        let root = dir.path();
        fs::write(root.join("math.abi3.so"), b"opaque").unwrap();
        let listing = Library::open(root, "stdlib", "math")
            .unwrap()
            .catalog(None)
            .unwrap();
        assert_eq!(listing["module_kind"], "compiled");
        assert_eq!(listing["callables"], json!([]));
        let sqrt = Library::open(root, "stdlib", "math.sqrt").unwrap();
        let initial = sqrt.catalog(None).unwrap();
        assert_eq!(initial["selected"], "sqrt");
        let call = &initial["callables"][0];
        assert_eq!(call["evidence"], "unverified");
        assert!(call["signature"].is_null());
        assert_eq!(call["fields"], json!([]));
        assert!(!call["warnings"].as_array().unwrap().is_empty());
        assert!(sqrt.catalog(Some("math.unknown")).is_err());
        let refreshed = sqrt.catalog(Some("math")).unwrap();
        assert!(refreshed["selected"].is_null());
        assert_eq!(refreshed["revision"], initial["revision"]);
        assert_eq!(refreshed["callables"][0], *call);
        fs::write(
            root.join("math.pyi"),
            "def sqrt(n: float, /) -> float: ...\n",
        )
        .unwrap();
        assert_eq!(sqrt.catalog(None).unwrap_err(), CHANGED);
        let stub = Library::open(root, "stdlib", "math.sqrt")
            .unwrap()
            .catalog(None)
            .unwrap();
        let field = &stub["callables"][0]["fields"][0];
        assert!(field["type"].is_null());
        assert_eq!(field["stub_type"], "float");
        assert_eq!(fs::read(root.join("math.abi3.so")).unwrap(), b"opaque");
    }

    #[test]
    fn paths_private_inputs_and_rejected_defaults_stay_out_of_metadata() {
        let dir = tempdir().unwrap();
        let root = dir.path();
        fs::write(
            root.join("tools.py"),
            r#"
def save(name, _authority, password="password-canary", token=67890):
    """A local path at '/private/source-canary'."""
def copy(path="C:\\private\\destination-canary"):
    """See C:\\private\\destination-canary."""
def collect(*values, **kwargs): pass
"#,
        )
        .unwrap();
        let lib = Library::open(root, "project", "tools.save").unwrap();
        let view = lib.catalog(None).unwrap();
        let text = view.to_string();
        for denied in [
            root.file_name().unwrap().to_str().unwrap(),
            "canary",
            "_authority",
            "67890",
        ] {
            assert!(!text.contains(denied), "{denied}");
        }
        let collect = &view["callables"][0]["fields"];
        assert_eq!(collect[0]["binding"], "var_positional");
        assert!(collect[0]["control"].is_null());
        assert_eq!(collect[1]["binding"], "var_keyword");
        assert!(view["callables"][2]["warnings"]
            .as_array()
            .unwrap()
            .iter()
            .any(|w| w == hug_source::PRIVATE_INPUT_GUIDANCE));
        for target in [
            "",
            "tools.missing",
            "tools._private",
            "tools.save()",
            "tools/other.py",
        ] {
            assert!(Library::open(root, "project", target).is_err());
        }
        assert!(Library::open(root, "other", "tools").is_err());
        assert!(Library::open(&root.join("tools.py"), "project", "tools").is_err());
    }
}
