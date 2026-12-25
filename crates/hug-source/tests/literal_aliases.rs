use hug_source::{analyze_editor, resolve, Symbol};
use std::fs;

fn inspect(source: &str) -> Symbol {
    let root = tempfile::tempdir().unwrap();
    fs::write(root.path().join("tools.py"), source).unwrap();
    resolve(root.path(), "tools.py:lend").unwrap()
}

#[test]
fn choices_and_hover_follow_an_alias_edit() {
    let source = r#"from typing import Literal
Tool = Literal["Bike pump", "Fruit picker", "Tile cutter", "Bike pump"]
def lend(tool: Tool, slip: int, *, spare: Tool | None = "Fruit picker"): pass
"#;
    let tool = inspect(source);
    let [first, slip, spare] = tool.fields.as_slice() else {
        panic!()
    };
    assert_eq!(first.control, Some("select"));
    assert_eq!(first.choices, ["Bike pump", "Fruit picker", "Tile cutter"]);
    assert_eq!(slip.control, Some("number"));
    assert_eq!(spare.control, Some("nullable_select"));
    assert_eq!(spare.choices, first.choices);
    assert_eq!(spare.default.as_deref(), Some("\"Fruit picker\""));
    assert_eq!(first.default_choice, None);
    assert_eq!(spare.default_choice, Some(1));
    assert!(tool.signature.contains("tool: Tool"));
    assert!(tool.signature.contains("spare: Tool | None"));
    let hover = analyze_editor(source);
    for (hint, field) in hover.fields.iter().zip(tool.fields.iter()) {
        assert_eq!(hint.control, field.control);
        assert!(!hint.reason.contains("Bike pump"));
    }
    let edited = source.replace("Tool = Literal", "Tool = custom");
    assert_eq!(analyze_editor(&edited).fields[0].control, None);
    assert!(inspect(&edited).fields[0].choices.is_empty());
}

#[test]
fn repeated_aliases_are_bounded_even_for_a_single_target() {
    let source = format!(
        "from typing import Literal\nTool = Literal['{}']\ndef lend(tool: Tool): pass\ndef other({}): pass\n",
        "x".repeat(65536),
        (0..64).map(|i| format!("field{i}: Tool")).collect::<Vec<_>>().join(", ")
    );
    assert_eq!(inspect(&source).fields[0].control, None);
    assert_eq!(analyze_editor(&source).fields[0].control, None);
}

#[test]
fn qualified_typing_choices_are_not_exposed_for_sensitive_arguments() {
    let source = r#"import typing
Tool = typing.Literal["never-render"]
def lend(token: Tool, key: Tool = "never-render", *, _private: Tool): pass
"#;
    let safe = inspect(source);
    assert!(!serde_json::to_string(&safe)
        .unwrap()
        .contains("never-render"));
    assert_eq!(safe.fields.len(), 2);
    assert!(safe.fields.iter().all(|f| f.default_choice.is_none()));
    assert!(safe
        .fields
        .iter()
        .all(|f| f.choices.is_empty() && f.control.is_none()));
    let public = inspect(&source.replace("token: Tool", "tool: Tool"));
    assert_eq!(public.fields[0].choices, ["never-render"]);
}

#[test]
fn literal_defaults_use_exact_decoded_values_and_deduplicated_public_order() {
    let symbol = inspect(
        r#"from typing import Literal
raise RuntimeError("never import")
def lend(
    source: Literal["comma", "tab"] = 'comma',
    target: Literal["comma", "comma", "tab"] = "t\x61b",
    label: Literal["Cafe", "Café", "Café's"] = "Café's",
    nullable: Literal["A", "B"] | None = None,
): pass
"#,
    );
    assert_eq!(
        symbol
            .fields
            .iter()
            .map(|f| f.default_choice)
            .collect::<Vec<_>>(),
        [Some(0), Some(1), Some(2), None]
    );
    assert_eq!(symbol.fields[1].choices, ["comma", "tab"]);
    assert!(!serde_json::to_string(&symbol)
        .unwrap()
        .contains("default_choice"));
}

#[test]
fn never_compute_a_choice_or_reveal_hidden_defaults() {
    for expression in [
        "choose()",
        "OPTION",
        "str('tab')",
        "f'tab'",
        "'t' + 'ab'",
        "'t' 'ab'",
        "False",
        "None",
        "'not-listed'",
    ] {
        let symbol=inspect(&format!("from typing import Literal\ndef lend(target: Literal['comma', 'tab'] = {expression}): pass"));
        assert_eq!(symbol.fields[0].default_choice, None, "{expression}");
    }
    for name in ["token", "secret", "api_key", "item_key"] {
        let symbol=inspect(&format!("from typing import Literal\ndef lend({name}: Literal['open', 'never-render'] = 'never-render'): pass"));
        assert_eq!(symbol.fields[0].default_choice, None, "{name}");
        assert!(!serde_json::to_string(&symbol)
            .unwrap()
            .contains("never-render"));
    }
}

#[test]
fn no_alias_guess_for_nonpublic_dynamic_or_ambiguous_bindings() {
    let source =
        "from typing import Literal\nTool = Literal['never-render']\ndef lend(tool: Tool): pass\n";
    for case in [
        source.replace("Tool", "_Tool"),
        source.replace("Tool", "SecretCode"),
        source.replace("typing", "custom"),
        source.replace("Literal['never-render']", "lookup('never-render')"),
        source.replace("['never-render']", "['never-render', load()]"),
        source.replace("['never-render']", "['never-render', 2]"),
        source.replace("Tool =", "Tool = Alias ="),
        source.replace("Tool =", "if ready: Tool ="),
        source.replace("Tool =", "Literal = other\nTool ="),
        source.replace("Tool =", "from custom import *\nTool ="),
        source.replace("Tool =", "exec(source)\nTool ="),
        source.replace("Tool =", "Tool = other\nTool ="),
        format!("{source}__all__ = ['lend']"),
        format!("{source}Tool = different"),
        format!("{source}if ready: Tool = different"),
        format!("{source}del Tool"),
        format!("{source}Tool.__args__ = ('other',)"),
        format!("{source}from custom import Tool"),
        "from typing import Literal\ndef lend(tool: Tool): pass\nTool = Literal['never-render']"
            .into(),
    ] {
        let symbol = inspect(&case);
        assert_eq!(symbol.fields[0].control, None, "{case}");
        assert!(symbol.fields[0].choices.is_empty(), "{case}");
        assert!(
            !serde_json::to_string(&symbol)
                .unwrap()
                .contains("never-render"),
            "{case}"
        );
    }
}
