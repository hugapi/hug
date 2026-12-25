use hug_source::{section_catalog, Section};
use std::path::Path;

fn guide() -> Section {
    let source = include_str!("../../../docs/section-help.md")
        .split_once("```python")
        .unwrap()
        .1
        .split_once("```")
        .unwrap()
        .0;
    let catalog = section_catalog(Path::new("app.py"), source, &Default::default()).unwrap();
    let public = serde_json::to_string(&catalog).unwrap();
    assert!(public.contains("East desk"));
    for private in [
        "Designer",
        "Show the pickup point",
        "reservation confirmation",
        "public name",
    ] {
        assert!(!public.contains(private));
    }
    assert_eq!(catalog.sections.len(), 1);
    catalog.sections.into_iter().next().unwrap()
}

#[test]
fn editor_help_is_explicit_and_independent_of_display_content() {
    let section = guide();
    assert_eq!(
        section.designer_help(),
        Some("Place below a reservation confirmation.")
    );
    assert_eq!(
        section.parameter_help("location"),
        Some("Enter the public name of the pickup desk.")
    );
    assert_eq!(section.uses.len(), 1);
    assert_eq!(section.uses[0].arguments["location"].value, "East desk");
}

#[test]
fn only_exact_public_keys_match_and_continuations_are_never_returned() {
    let mut section = guide();
    section.docstring = None;
    assert_eq!(section.designer_help(), None);
    assert_eq!(section.parameter_help("location"), None);
    section.docstring = Some(
        [
            "Summary mentioning Designer: private note",
            "designer: wrong case",
            "Designer : wrong spacing",
            "Designer:no space",
            "Designer.Location: different case",
            "Designer._actor: never",
            "Designer.undeclared: never",
            "Designer.location.extended: never",
            "    Designer.location:  Café: East & West  ",
            "        secret continuation",
        ]
        .join("\r\n"),
    );
    assert_eq!(section.designer_help(), None);
    assert_eq!(
        section.parameter_help("location"),
        Some("Café: East & West")
    );
    for unknown in ["Location", "undeclared", "location.extended", "_actor", ""] {
        assert_eq!(section.parameter_help(unknown), None);
    }
    section.parameters.push("_actor".into());
    assert_eq!(section.parameter_help("_actor"), None);
}

#[test]
fn ordinary_punctuation_is_plain_text() {
    let mut section = guide();
    for hint in [
        "Use field_name for the public pickup_desk.",
        "Fields marked * are required.",
        "Enter a location *",
        "#2 West wing: pick up between 9:00 and 10:00.",
        "Choose a number with 0 < x < 5.",
        "Set room [B] or room [C].",
        "Use A | B for either room.",
    ] {
        section.docstring = Some(format!("Designer.location: {hint}"));
        assert_eq!(section.parameter_help("location"), Some(hint));
    }
}

#[test]
fn duplicate_declarations_are_ambiguous_even_if_one_is_invalid() {
    let mut section = guide();
    for other in ["Again", "Again!", "<b>oops</b>", ""] {
        section.docstring = Some(format!(
            "Designer: Again\n    Designer: {other}\nDesigner.location: East"
        ));
        assert_eq!(section.designer_help(), None);
        assert_eq!(section.parameter_help("location"), Some("East"));
    }
    section.docstring =
        Some("Designer: Once\nDesigner.location: East\n Designer.location:West".into());
    assert_eq!(section.designer_help(), Some("Once"));
    assert_eq!(section.parameter_help("location"), None);
}

#[test]
fn plain_character_limit_and_single_line_rules_apply_to_both_kinds() {
    let mut section = guide();
    let max = "界".repeat(240);
    section.docstring = Some(format!("Designer: {max}\nDesigner.location: {max}"));
    assert_eq!(section.designer_help(), Some(max.as_str()));
    assert_eq!(section.parameter_help("location"), Some(max.as_str()));
    for value in [
        "",
        "    ",
        &format!("{max}é"),
        "<img src='x'>",
        "[link](where)",
        "**styled**",
        "`code`",
        "_italics_",
        "# Heading",
        "a\tb",
        "a\rb",
        "a\0b",
        "a\u{202e}b",
        "a\u{2028}b",
        "a\u{7f}b",
        "a\u{200b}b",
    ] {
        section.docstring = Some(format!("Designer: {value}\nDesigner.location: {value}"));
        assert_eq!(section.designer_help(), None);
        assert_eq!(section.parameter_help("location"), None);
    }
}
