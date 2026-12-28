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

fn stamped(factory: bool) -> String {
    ACTIVITIES.replace("import dataclass\n", "import dataclass, field\n")
        .replace("added_on: datetime", if factory {"added_time: datetime = field(init=False, default_factory=datetime.now)"} else {"added_time: datetime = field(init=False)"})
        .replace("def record", if factory {"def record"} else {"    def __post_init__(self):\n        self.added_time = datetime.now()\n\ndef record"})
}

#[test]
fn timestamp_is_not_a_constructor_input() {
    for factory in [true, false] {
        let source =
            stamped(factory).replace("    timed_minutes", "    category: str\n    timed_minutes");
        let symbols = symbols_from_text(Path::new("events.py"), &source).unwrap();
        assert!(
            hug_source::adaptive::project(&symbols).entries[0].eligible,
            "{source}"
        );
        let leaves = &symbols[0].fields;
        assert_eq!(
            leaves.iter().map(|f| f.name.as_str()).collect::<Vec<_>>(),
            [
                "activity.added_by",
                "activity.category",
                "activity.timed_minutes",
                "activity.confirmed",
                "activity.notes"
            ]
        );
        assert_eq!(leaves[0].choices, ["Alex", "Sam"]);
        assert!(leaves[2].bounds.is_some());
    }
}

#[test]
fn opaque_timestamp_initialization_preserves_no_partial_inputs() {
    let hook = stamped(false);
    let factory = stamped(true);
    for source in [
        hook.replace("self.added_time", "self.confirmed"),
        hook.replace("datetime.now()", "datetime.now(zone)"),
        hook.replace("__post_init__", "__init__"),
        hook.replace("__post_init__(self)", "__post_init__(self, more)"),
        hook.replace("datetime.now()", "datetime.now()\n        publish()"),
        hook.replace("@dataclass", "@dataclass(frozen=True)"),
        hook.replace("init=False", "init=True"),
        hook.replace("from datetime", "from other"),
        hook.replace(", field", "\nfrom other import field"),
        hook.replace("import dataclass, field", "import dataclass"),
        factory.replace("datetime.now", "datetime.now()"),
        factory.replace("datetime.now", "custom"),
        factory.replace("init=False", "**options"),
        factory.replace("init=False", "init=False, repr=False"),
        format!("{factory}\nfield = other"),
        format!("{factory}\ndatetime = other"),
    ] {
        let symbols = symbols_from_text(Path::new("events.py"), &source).unwrap();
        assert_eq!(symbols[0].fields[0].name, "activity", "{source}");
        assert!(!hug_source::adaptive::project(&symbols).entries[0].eligible);
    }
}

#[test]
fn utc_factories_and_calendar_controls_require_real_bindings() {
    let source = stamped(true)
        .replace("import datetime\n", "import datetime, date, time, UTC\n")
        .replace("datetime.now)", "lambda: datetime.now(UTC))")
        .replace(
            "    timed_minutes",
            "    day: date\n    begins: time | None = None\n    timed_minutes",
        );
    let read = |text: &str| {
        symbols_from_text(Path::new("events.py"), text)
            .unwrap()
            .remove(0)
            .fields
    };
    let inputs = read(&source);
    assert_eq!(inputs[1].control, Some("date"));
    assert_eq!(inputs[2].control, Some("nullable_time"));
    for opaque in [
        source.replace(
            "import datetime, date, time, UTC",
            "import datetime, date, time",
        ),
        source.replace("lambda:", "lambda v=run():"),
        source.replace("now(UTC)", "now(offset())"),
        format!("{source}\ntime = other\n"),
    ] {
        assert_eq!(read(&opaque)[0].name, "activity", "{opaque}");
    }
}

#[test]
fn duration_controls_and_rules_are_inert_and_relative_to_each_record() {
    let source = r#"import hug
from dataclasses import dataclass
from typing import Annotated
Minutes = Annotated[int, hug.Duration("minutes")]
@hug.requires_positive("minutes",field="alarm",message="Enter minutes")
@dataclass
class Job:
    minutes: Minutes = 0
    alarm: bool = False

def quote(one: Job,two: Job): pass
"#;
    let inputs = fields(source);
    assert_eq!(inputs[0].duration_unit, Some("minutes"));
    assert!(inputs[0].bounds.is_some());
    assert_eq!(inputs[1].requires_positive.as_deref(), Some("one.minutes"));
    assert_eq!(inputs[3].requires_positive.as_deref(), Some("two.minutes"));
    for opaque in [
        source.replace("Duration(\"minutes\")", "Duration(probe())"),
        source.replace("bool = False", "bool = True"),
        source.replace("import hug", "import opaque as hug"),
    ] {
        assert_eq!(fields(&opaque)[0].name, "one");
    }
}

#[test]
fn keyword_labels_do_not_shadow_dataclass_factories() {
    let source = include_str!("../../../examples/workshop_records/file.py");
    let read = |text: &str| {
        symbols_from_text(Path::new("file.py"), text)
            .unwrap()
            .remove(0)
            .fields
    };
    let fields = read(source);
    assert_eq!(fields.len(), 5);
    assert_eq!(fields[2].duration_unit, Some("minutes"));
    assert_eq!(fields[3].requires_positive.as_deref(), Some("task.minutes"));
    let shadowed = source.replace("field=\"remind\"", "field=(field := \"remind\")");
    assert_eq!(read(&shadowed)[0].name, "task");
}

#[test]
fn unique_alias_remains_text_without_claiming_a_database_check() {
    let source = "import hug\nfrom dataclasses import dataclass\nfrom typing import Annotated\nActivityName = Annotated[str, hug.Unique(case_sensitive=False)]\n@dataclass\nclass Activity:\n    name: ActivityName\ndef quote(name: ActivityName, activity: Activity): pass\n";
    let inputs = fields(source);
    assert_eq!(inputs[0].control, Some("text"));
    assert_eq!(inputs[1].name, "activity.name");
    assert_eq!(inputs[1].control, Some("text"));
    for bad in [
        source.replace("False", "probe()"),
        source.replace("import hug", "import other as hug"),
    ] {
        assert_eq!(fields(&bad)[0].control, None);
    }
}
