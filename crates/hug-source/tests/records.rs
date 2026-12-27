use hug_source::{
    analyze_editor, analyze_editor_workspace, check_text, pages_from_text, symbols_from_text,
    StaticField,
};
use std::{collections::BTreeMap, path::Path};

const RECORDS: &str = r#"from dataclasses import dataclass
@dataclass(frozen=True)
class Address:
    zip_code: str
    _private: str = "hidden-value"

@dataclass
class Parcel:
    address: Address
    weight: int
    discount: int | None = 5
    express: bool = True

def quote(parcel: Parcel, other: int): pass
"#;

const PAGE: &str = r#"
import hug
@hug.page("/")
def home():
    return hug.form(quote, clear_on_success=["parcel.address.zip_code"], focus_on_success="parcel.weight")
"#;

fn fields(source: &str) -> Vec<StaticField> {
    let symbols = symbols_from_text(Path::new("actions.py"), source).unwrap();
    assert!(!format!("{symbols:?}").contains("hidden-value"));
    symbols
        .into_iter()
        .find(|f| f.name == "quote")
        .unwrap()
        .fields
}

#[test]
fn text_validation_reaches_nested_leaves_only_for_known_annotations() {
    let source = format!(
        "import hug\nfrom typing import Annotated\n{}",
        RECORDS.replace(
            "zip_code: str",
            "zip_code: Annotated[str, hug.NonEmpty(), hug.TextArea(rows=3)]\n    email: Annotated[str, hug.Email()] | None = None",
        )
    );
    let leaves = fields(&source);
    assert_eq!(leaves[0].name, "parcel.address.zip_code");
    assert_eq!(leaves[0].validation, Some("nonempty"));
    assert_eq!(leaves[0].rows, Some(3));
    assert_eq!(leaves[1].name, "parcel.address.email");
    assert_eq!(leaves[1].validation, Some("email"));
    assert_eq!(leaves[1].control, Some("nullable_email"));
    assert_eq!(leaves[2].validation, None);
    for opaque in [
        source.replace("import hug", "import other as hug"),
        source.replace("typing import", "other import"),
        source.replace("hug.NonEmpty()", "unknown('hidden-value')"),
        format!("{source}\nstr = object()"),
    ] {
        let unknown = fields(&opaque);
        assert_eq!(unknown[0].name, "parcel");
        assert_eq!(unknown[0].validation, None);
    }
}

#[test]
fn public_fields_match_across_source_page_and_editor() {
    let source = format!("{RECORDS}{PAGE}");
    let path = Path::new("shop.py");
    let values = fields(&source);
    let names = [
        "parcel.address.zip_code",
        "parcel.weight",
        "parcel.discount",
        "parcel.express",
        "other",
    ];
    assert_eq!(
        values.iter().map(|f| f.name.as_str()).collect::<Vec<_>>(),
        names
    );
    assert!(values[..4].iter().all(|f| f.named() && !f.table_filter()));
    assert_eq!(values[2].control, Some("nullable_number"));
    assert_eq!(values[3].default.as_deref(), Some("True"));
    let root = pages_from_text(path, &source).unwrap().remove(0).root;
    assert_eq!(root.fields, names);
    assert!(root.accepts_success_field("parcel.address.zip_code"));
    assert!(!root.accepts_success_field("parcel.address"));
    assert!(check_text(path, &source).is_empty());
    let editor = analyze_editor(&source);
    assert!(editor.diagnostics.is_empty());
    assert_eq!(editor.reset_targets.len(), 2);
    assert_eq!(editor.reset_targets[1].selected, Some(1));
    assert_eq!(&source[editor.fields[1].span.clone()], "parcel");
    assert_eq!(&source[editor.fields[4].span.clone()], "other");
    for wrong in [
        "parcel",
        "parcel.address",
        "parcel.address._private",
        "parcel.address.zip",
    ] {
        let edit = source.replace("parcel.address.zip_code", wrong);
        let report = analyze_editor(&edit);
        assert_eq!(report.diagnostics[0].code, "HUG-FORM-001", "{wrong}");
        assert!(report.diagnostics[0]
            .correction
            .contains("parcel.address.zip_code"));
        assert!(!report.diagnostics[0].correction.contains("_private"));
    }
}

#[test]
fn a_sibling_uses_its_own_record_declarations() {
    let page = format!("from actions import quote\n{PAGE}");
    let editor = analyze_editor_workspace(
        Path::new("shop.py"),
        &page,
        &BTreeMap::from([("actions.py", RECORDS)]),
    );
    assert!(editor.diagnostics.is_empty());
    let action = analyze_editor(RECORDS);
    let target = &editor.reset_targets[0];
    assert_eq!(target.sibling.as_deref(), Some("actions.py"));
    assert_eq!(
        action.fields[target.selected.unwrap()].name,
        "parcel.address.zip_code"
    );
}

#[test]
fn uncertain_records_do_not_publish_partial_paths() {
    for changed in [
        RECORDS.replace("from dataclasses", "from fake"),
        RECORDS.replace("class Address:", "class Address(Base):"),
        RECORDS.replace("@dataclass(frozen=True)", "@dataclass(init=False)"),
        RECORDS.replace(
            "zip_code: str",
            "zip_code: str = field(default_factory=make)",
        ),
        RECORDS.replace("zip_code: str", "zip_code: Address"),
        RECORDS.replace("zip_code: str", "zip_code: Parcel"),
        RECORDS.replace(
            "zip_code: str",
            "zip_code: str\n    def __init__(self): pass",
        ),
        RECORDS.replace("address: Address", "address: Address = make()"),
        RECORDS.replace("Address", "_Address"),
        RECORDS.replace("parcel: Parcel", "parcel: Parcel | None"),
        RECORDS.replace("zip_code: str", "zip_code: str\n    _missing: int"),
        RECORDS.replace("weight: int", "weight: int = compute()"),
        RECORDS.replace("express: bool = True", "express: bool = 1"),
        format!("{RECORDS}Parcel = other\n"),
        format!("{RECORDS}__all__ = ['quote']\n"),
        format!("{RECORDS}globals().update(values)\n"),
        format!("{RECORDS}dataclass = wrapper\n"),
        format!("{RECORDS}str = UserType\n"),
    ] {
        let values = fields(&changed);
        assert_eq!(values[0].name, "parcel", "{changed}");
        assert_eq!(values[0].control, None, "{changed}");
    }
    let source = format!(
        "{}{PAGE}",
        RECORDS.replace("zip_code: str", "zip_code: unknown")
    );
    let report = analyze_editor(&source);
    assert!(report.reset_targets.is_empty());
    assert!(report.diagnostics.iter().all(|d| d.code == "HUG-FORM-002"));
}

#[test]
fn excess_depth_and_repetition_stay_unresolved() {
    for (levels, copies) in [(17, 1), (11, 2)] {
        let mut source =
            "from dataclasses import dataclass\n@dataclass\nclass R1:\n    name: str\n".to_owned();
        for i in 2..=levels {
            source.push_str(&format!("@dataclass\nclass R{i}:\n"));
            for copy in 0..copies {
                source.push_str(&format!("    item{copy}: R{}\n", i - 1));
            }
        }
        source.push_str(&format!("def quote(parcel: R{levels}): pass"));
        let values = fields(&source);
        assert_eq!(values[0].name, "parcel");
        assert_eq!(values[0].control, None);
    }
}

const ACTIVITIES: &str = r#"from dataclasses import dataclass
from datetime import datetime
from typing import Annotated, Literal
import hug

FamilyMember = Literal["Alex", "Sam"]
Positive = Annotated[int, hug.Range(ge=0)]

@dataclass
class Activity:
    added_by: FamilyMember
    added_on: datetime
    timed_minutes: Positive = 0
    confirmed: bool = False
    notes: str = ""

def record(activity: Activity): pass
"#;

#[test]
fn adaptive_record_uses_verified_choice_timestamp_and_bounds() {
    let source = symbols_from_text(Path::new("activities.py"), ACTIVITIES).unwrap();
    let model = hug_source::adaptive::project(&source);
    assert!(model.entries[0].eligible, "{:?}", model.entries);
    let leaves = &source[0].fields;
    assert_eq!(
        leaves
            .iter()
            .map(|f| (f.name.as_str(), f.control.unwrap()))
            .collect::<Vec<_>>(),
        [
            ("activity.added_by", "select"),
            ("activity.added_on", "datetime-local"),
            ("activity.timed_minutes", "number"),
            ("activity.confirmed", "checkbox"),
            ("activity.notes", "text")
        ]
    );
    assert_eq!(leaves[0].choices, ["Alex", "Sam"]);
    assert_eq!(leaves[2].default.as_deref(), Some("0"));
    assert_eq!(leaves[2].bounds.as_ref().unwrap().schema()["minimum"], 0);
    assert_eq!(leaves[3].default.as_deref(), Some("False"));
}

#[test]
fn adaptive_record_with_uncertain_leaf_stays_opaque() {
    for source in [
        ACTIVITIES.replace("from datetime", "from fake"),
        ACTIVITIES.replace("from typing", "from fake"),
        ACTIVITIES.replace("ge=0", "ge=compute()"),
        ACTIVITIES.replace("import hug", "import fake as hug"),
        ACTIVITIES.replace("Positive = 0", "Positive = now()"),
        ACTIVITIES.replace("FamilyMember = Literal", "FamilyMember = choose"),
        format!("{ACTIVITIES}\nFamilyMember = other"),
        format!("{ACTIVITIES}\ndatetime = other"),
    ] {
        let symbols = symbols_from_text(Path::new("activities.py"), &source).unwrap();
        assert_eq!(symbols[0].fields[0].name, "activity", "{source}");
        assert!(!hug_source::adaptive::project(&symbols).entries[0].eligible);
    }
}
