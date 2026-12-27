use hug_source::{
    adaptive::visual::{describe, plan, Design},
    symbols_from_text, Symbol,
};
use serde_json::json;
use std::path::Path;
const SCOPE: &str = "activities.py";
const BASE:&str="[project]\r\norder = ['sibling.py:a'] # keep\r\n[modules.'activities.py']\r\nhidden = ['activities.py:export_activity']\r\n";
fn tools() -> Vec<Symbol> {
    symbols_from_text(Path::new(SCOPE), include_str!("fixtures/activities.py")).unwrap()
}
fn sample() -> Design {
    serde_json::from_value(json!({"blocks":[
 {"kind":"heading","id":"h","text":"Today's activities"},
 {"kind":"text","id":"t","text":"Add a project."},
 {"kind":"tool","id":"tool_42","target":"activities.py:export_activity"},
 {"kind":"spacer","id":"space"}],
 "results":{"activities.py:activities":{"wide":{"kind":"table","fields":["timestamp","title"]},"narrow":{"kind":"cards","title":"title","subtitle":"author"}}}})).unwrap()
}
#[test]
fn review_preserves_unrelated_text_and_hidden_placements() {
    let symbols = tools();
    let design = sample();
    let saved = plan(&symbols, BASE, SCOPE, &design).unwrap();
    assert!(saved.starts_with(BASE));
    assert!(!saved.replace("\r\n", "").contains('\n'));
    let desc = describe(&symbols, &saved, SCOPE).unwrap();
    assert_eq!(desc.design, design);
    assert_eq!(
        desc.results["activities.py:activities"].columns,
        ["title", "author", "timestamp"]
    );
    assert!(!serde_json::to_string(&desc).unwrap().contains("_internal"));
    assert_eq!(plan(&symbols, &saved, SCOPE, &design).unwrap(), saved);
    let cleared = plan(&symbols, &saved, SCOPE, &Design::default()).unwrap();
    assert_eq!(cleared, BASE);
    assert_eq!(
        describe(&symbols, &cleared, SCOPE).unwrap().design,
        Design::default()
    );
}
#[test]
fn refuse_stale_results_duplicate_placements_and_private_fields() {
    let symbols = tools();
    let mut design = sample();
    let saved = plan(&symbols, BASE, SCOPE, &design).unwrap();
    for stale in [
        saved.replace("author", "_internal"),
        saved.replace("timestamp", "removed"),
        saved.replace("version = 1", "version = 2"),
        saved.replace("export_activity", "_private"),
    ] {
        assert!(describe(&symbols, &stale, SCOPE).is_err(), "{stale}");
    }
    design.blocks.push(design.blocks[0].clone());
    assert!(plan(&symbols, BASE, SCOPE, &design).is_err());
}
#[test]
fn timeline_requires_visible_time() {
    let mut design = sample();
    let view = design
        .results
        .get_mut("activities.py:activities")
        .unwrap()
        .narrow
        .as_mut()
        .unwrap();
    view.kind = "timeline".into();
    view.time = Some("timestamp".into());
    let saved = plan(&tools(), BASE, SCOPE, &design).unwrap();
    assert!(describe(&tools(), &saved.replace("timestamp", "author"), SCOPE).is_err());
}

#[test]
fn curated_empty_is_distinct_from_automatic_and_hiding_wins() {
    use hug_source::adaptive::{visual::visible, Section};
    let tools = tools();
    let sections = [Section {
        label: None,
        names: vec!["activities".into(), "create_activity".into()],
    }];
    let mut design = sample();
    design.members = Some(vec![]);
    let text = plan(&tools, BASE, SCOPE, &design).unwrap();
    assert!(visible(&describe(&tools, &text, SCOPE).unwrap(), SCOPE, &sections).is_empty());
    design.members = Some(vec![
        "activities.py:activities".into(),
        "activities.py:export_activity".into(),
    ]);
    let updated = plan(&tools, &text, SCOPE, &design).unwrap();
    assert_eq!(
        visible(
            &describe(&tools, &updated, SCOPE).unwrap(),
            SCOPE,
            &sections
        )[0]
        .names,
        ["activities"]
    );
    design.members = None;
    let restored = plan(&tools, &updated, SCOPE, &design).unwrap();
    assert!(!restored.contains("members"));
    assert_eq!(
        visible(
            &describe(&tools, &restored, SCOPE).unwrap(),
            SCOPE,
            &sections
        ),
        sections
    );
    design.members = Some(vec!["sibling.py:a".into()]);
    assert!(plan(&tools, BASE, SCOPE, &design).is_err());
}

#[test]
fn form_settings_follow_verified_leaf_names_without_granting_access() {
    let symbols = tools();
    let target = "activities.py:create_activity";
    let mut design = sample();
    let choices = json!({"clear_on_success":["activity.title"],"focus_on_success":"activity.title","confirmation":"Save entry?"});
    design.forms.insert(
        target.into(),
        serde_json::from_value(choices.clone()).unwrap(),
    );
    let text = plan(&symbols, BASE, SCOPE, &design).unwrap();
    assert!(text.starts_with(BASE));
    assert_eq!(describe(&symbols, &text, SCOPE).unwrap().design, design);
    for invalid in [
        json!({"focus_on_success":"activity"}),
        json!({"focus_on_success":"activity.timestamp"}),
        json!({"clear_on_success":["activity._internal"]}),
        json!({"clear_on_success":["activity.title","activity.title"]}),
        json!({"confirmation":" "}),
        json!({"confirmation":"X".repeat(257)}),
        json!({}),
    ] {
        design
            .forms
            .insert(target.into(), serde_json::from_value(invalid).unwrap());
        assert!(plan(&symbols, &text, SCOPE, &design).is_err());
    }
    design.forms.clear();
    let reset = plan(&symbols, &text, SCOPE, &design).unwrap();
    assert_eq!(describe(&symbols, &reset, SCOPE).unwrap().design, design);
    for name in ["activities.py:activities", "other.py:secret"] {
        design.forms.insert(
            name.into(),
            serde_json::from_value(json!({"confirmation":"Read?"})).unwrap(),
        );
        assert!(plan(&symbols, &text, SCOPE, &design).is_err());
        design.forms.clear();
    }
}

#[test]
fn live_clocks_need_a_visible_instant_and_can_be_reset() {
    let symbols = tools();
    let mut design = sample();
    let target = "activities.py:activities";
    for (overrides, valid) in [
        (
            json!({"wide":{"kind":"table","clock":"elapsed","time":"timestamp"}}),
            true,
        ),
        (
            json!({"wide":{"kind":"table","clock":"elapsed","time":"author"}}),
            false,
        ),
        (
            json!({"wide":{"kind":"table","clock":"countdown","time":"timestamp"}}),
            false,
        ),
        (
            json!({"shared":{"kind":"list","clock":"relative","time":"timestamp"},"narrow":{"kind":"cards","fields":["title"]}}),
            false,
        ),
        (
            json!({"shared":{"kind":"list","clock":"relative","time":"timestamp"},"narrow":{"kind":"cards","clock":"absolute","fields":["title"]}}),
            true,
        ),
    ] {
        design.results.insert(
            target.into(),
            serde_json::from_value(overrides.clone()).unwrap(),
        );
        assert_eq!(
            plan(&symbols, BASE, SCOPE, &design).is_ok(),
            valid,
            "{overrides}"
        );
    }
}

#[test]
fn elapsed_accepts_an_optional_end_and_respects_local_fields() {
    let module = include_str!("fixtures/activities.py").replace(
        "    _internal:",
        "    finished: datetime | None = None\n    _internal:",
    );
    let symbols = symbols_from_text(Path::new(SCOPE), &module).unwrap();
    let mut design = sample();
    for (fields, clock, end, valid) in [
        (vec!["timestamp", "finished"], "elapsed", "finished", true),
        (vec!["timestamp"], "elapsed", "finished", false),
        (vec!["timestamp", "finished"], "elapsed", "timestamp", false),
        (vec!["timestamp", "title"], "elapsed", "title", false),
        (vec!["timestamp", "finished"], "relative", "finished", false),
    ] {
        let views = json!({"shared":{"kind":"list","time":"timestamp","clock":clock,"end":end},"wide":{"kind":"table","fields":fields}});
        design.results.insert(
            "activities.py:activities".into(),
            serde_json::from_value(views).unwrap(),
        );
        let proposed = plan(&symbols, BASE, SCOPE, &design);
        assert_eq!(proposed.is_ok(), valid, "{proposed:?}");
        if let Ok(text) = proposed {
            assert_eq!(describe(&symbols, &text, SCOPE).unwrap().design, design);
        }
    }
}

#[test]
fn field_targets_are_public_presentation_only() {
    let symbols = tools();
    let candidate = |inputs| {
        serde_json::from_value::<Design>(
            json!({"blocks":[{"id":"compose","kind":"tool","target":"activities.py:create_activity","inputs":inputs}]}),
        )
    };
    let design=candidate(json!({"activity.title":{"narrow":{"label":"Task","rows":3},"native+narrow":{"hint":"Short title"}}})).unwrap();
    let saved = plan(&symbols, BASE, SCOPE, &design).unwrap();
    assert!(saved.starts_with(BASE));
    assert_eq!(describe(&symbols, &saved, SCOPE).unwrap().design, design);
    assert!(candidate(json!({"activity.title":{"web":{"default":"sample"}}})).is_err());
    for input in [
        json!({"activity._internal":{"wide":{"label":"Private"}}}),
        json!({"activity.timestamp":{"wide":{"label":"Generated"}}}),
        json!({"activity.title":{"shared":{"label":"All"}}}),
        json!({"activity.title":{"narrow":{"rows":41}}}),
        json!({"activity.title":{"narrow":{"label":"   "}}}),
        json!({"activity.title":{"web":{"label":"A"},"wide":{"label":"B"}}}),
    ] {
        assert!(plan(&symbols, BASE, SCOPE, &candidate(input).unwrap()).is_err());
    }
}

#[test]
fn repair_only_one_stale_width_after_a_source_change() {
    use hug_source::adaptive::visual::propose_result_reset;
    let symbols = tools();
    let saved = plan(&symbols, BASE, SCOPE, &sample()).unwrap();
    assert!(propose_result_reset(&symbols, &saved, SCOPE).is_none());
    let stale = saved.replace("\"author\"", "\"previous\"");
    assert!(describe(&symbols, &stale, SCOPE).is_err());
    let (proposal, target, width) = propose_result_reset(&symbols, &stale, SCOPE).unwrap();
    assert_eq!(target, "activities.py:activities");
    assert_eq!(width, "narrow");
    let mut expected = sample();
    expected.results.get_mut(&target).unwrap().narrow = None;
    let draft = describe(&symbols, &proposal, SCOPE).unwrap();
    assert_eq!(draft.design, expected);
    assert!(plan(&symbols, &stale, SCOPE, &draft.design)
        .unwrap()
        .starts_with(BASE));
    for other in [
        stale.replace("timestamp", "missing"),
        stale.replace("tool_42", "invalid id"),
        stale.replace("activities.py:activities", "activities.py:missing"),
    ] {
        assert!(propose_result_reset(&symbols, &other, SCOPE).is_none());
    }
}

#[test]
fn explicit_result_tables_allow_edit_add_and_reset() {
    let symbols = tools();
    let source = r#"[visual."activities.py"]
version = 1

[visual."activities.py".results."activities.py:activities"]
shared = { kind = "timeline", time = "timestamp", title = "title" } # keep
[project]
layout = "stack"
"#;
    for text in [source.to_string(), source.replace('\n', "\r\n")] {
        let original = describe(&symbols, &text, SCOPE).unwrap().design;
        let mut draft = original.clone();
        let key = "activities.py:activities";
        let views = draft.results.get_mut(key).unwrap();
        views.narrow =
            Some(serde_json::from_value(json!({"kind":"cards","title":"title"})).unwrap());
        let edited = plan(&symbols, &text, SCOPE, &draft).unwrap();
        assert_eq!(plan(&symbols, &edited, SCOPE, &original).unwrap(), text);
        draft
            .results
            .get_mut(key)
            .unwrap()
            .shared
            .as_mut()
            .unwrap()
            .title = Some("author".into());
        let updated = plan(&symbols, &edited, SCOPE, &draft).unwrap();
        assert!(updated.contains(" # keep"));
        draft.results.clear();
        let reset = plan(&symbols, &updated, SCOPE, &draft).unwrap();
        assert!(reset.contains("# keep"));
        assert!(reset.ends_with(text.split_once("[project]").unwrap().1));
    }
}

#[test]
fn only_explicit_visible_selection_fills_current_public_text_inputs() {
    let mut design = sample();
    let key = "activities.py:activities";
    design.results.insert(
        key.into(),
        serde_json::from_value(
            json!({"shared":{"kind":"selection","title":"title","fields":["title"]}}),
        )
        .unwrap(),
    );
    design.prefills.insert(
        key.into(),
        serde_json::from_value(
            json!({"target":"activities.py:create_activity","fields":{"activity.title":"title"}}),
        )
        .unwrap(),
    );
    let symbols = tools();
    let saved = plan(&symbols, BASE, SCOPE, &design).unwrap();
    assert_eq!(describe(&symbols, &saved, SCOPE).unwrap().design, design);
    for (input, col) in [
        ("activity.author", "author"),
        ("activity._internal", "title"),
        ("activity.title", "timestamp"),
        ("unknown", "title"),
    ] {
        let mut bad = design.clone();
        bad.prefills.get_mut(key).unwrap().fields = [(input.into(), col.into())].into();
        assert!(plan(&symbols, &saved, SCOPE, &bad).is_err());
    }
    let mut bad = design.clone();
    bad.members = Some(vec![key.into()]);
    assert!(plan(&symbols, &saved, SCOPE, &bad).is_err());
    bad = design.clone();
    bad.results.get_mut(key).unwrap().wide =
        Some(serde_json::from_value(json!({"kind":"cards"})).unwrap());
    assert!(plan(&symbols, &saved, SCOPE, &bad).is_err());
}

#[test]
fn result_repair_preserves_other_connections_and_refuses_to_orphan_one() {
    use hug_source::adaptive::visual::propose_result_reset;
    let source = format!(
        "{}\ndef history() -> list[Activity]:\n    return _activities\n",
        include_str!("fixtures/activities.py")
    );
    let symbols = symbols_from_text(Path::new(SCOPE), &source).unwrap();
    let mut design = sample();
    let reader = "activities.py:history";
    design.results.insert(
        reader.into(),
        serde_json::from_value(json!({"shared":{"kind":"selection","title":"author"}})).unwrap(),
    );
    design.prefills.insert(
        reader.into(),
        serde_json::from_value(
            json!({"target":"activities.py:create_activity","fields":{"activity.title":"title"}}),
        )
        .unwrap(),
    );
    let saved = plan(&symbols, BASE, SCOPE, &design).unwrap();
    let stale = saved.replace("\"timestamp\"", "\"former_time\"");
    let (proposal, _, width) = propose_result_reset(&symbols, &stale, SCOPE).unwrap();
    assert_eq!(width, "wide");
    assert_eq!(
        describe(&symbols, &proposal, SCOPE)
            .unwrap()
            .design
            .prefills,
        design.prefills
    );
    design.results.remove("activities.py:activities");
    let broken = plan(&symbols, BASE, SCOPE, &design)
        .unwrap()
        .replace("\"author\"", "\"old_name\"");
    assert!(describe(&symbols, &broken, SCOPE).is_err());
    assert!(propose_result_reset(&symbols, &broken, SCOPE).is_none());
}

#[test]
fn curated_layout_ignores_new_tools_but_keeps_them_for_restore() {
    use hug_source::adaptive::{project, settings::resolve_model};
    let text = r#"[visual."activities.py"]
version=1
members=["activities.py:create_activity","activities.py:activities","activities.py:export_activity"]
blocks=[{ id="head", kind="heading", text="Members only" }]
"#;
    let source = format!("{}\ndef notify_members(message: str) -> str: return message\ndef make_badge(name: str) -> str: return name.upper()\n", include_str!("fixtures/activities.py"));
    let symbols = symbols_from_text(Path::new(SCOPE), &source).unwrap();
    let resolve =
        |settings: &str, file| resolve_model(project(&symbols), settings, SCOPE, file).unwrap();
    assert_eq!(resolve("", true).0.layout, "sidebar");
    for file in [true, false] {
        let (model, origins) = resolve(text, file);
        assert_eq!(model.layout, "grid");
        assert!(origins.layout_reason.starts_with("Grid."));
        assert_eq!(model.entries.iter().filter(|tool| tool.eligible).count(), 5);
        let explicit = format!("{text}[project]\nlayout='sidebar'\n");
        let (model, origins) = resolve(&explicit, file);
        assert_eq!(model.layout, "sidebar");
        assert!(origins.layout_reason.contains("Set by"));
        let hidden = format!("{text}[modules.'activities.py']\nhidden=['activities.py:export_activity','activities.py:activities']\n");
        assert_eq!(resolve(&hidden, file).0.layout, "single");
    }
}

#[test]
fn repair_both_widths_without_discarding_the_shared_view() {
    use hug_source::adaptive::visual::propose_result_resets;
    let symbols = tools();
    let mut saved = sample();
    let target = "activities.py:activities";
    let views = saved.results.get_mut(target).unwrap();
    views.shared = Some(serde_json::from_value(json!({"kind":"list","title":"title"})).unwrap());
    let before = plan(&symbols, BASE, SCOPE, &saved).unwrap();
    let stale = before
        .replace("timestamp", "old_time")
        .replace("author", "old_author");
    let repair = propose_result_resets(&symbols, &stale, SCOPE).unwrap();
    assert_eq!(
        repair.resets,
        vec![(target.into(), "narrow"), (target.into(), "wide")]
    );
    let remaining = saved.results.get_mut(target).unwrap();
    remaining.narrow = None;
    remaining.wide = None;
    assert_eq!(
        describe(&symbols, &repair.proposal, SCOPE).unwrap().design,
        saved
    );
    assert!(repair.proposal.starts_with(BASE));
    assert!(propose_result_resets(&symbols, &before, SCOPE).is_none());
    assert!(propose_result_resets(&symbols, &stale.replace("tool_42", "bad id"), SCOPE).is_none());
}

#[test]
fn reset_retires_only_generated_visual_lines() {
    let symbols = tools();
    for prefix in [String::new(), BASE.to_owned(), BASE.replace("\r\n", "\n")] {
        let saved = plan(&symbols, &prefix, SCOPE, &sample()).unwrap();
        let sibling = "[visual.\"other.py\"]\nversion = 1\nblocks = []\n";
        let reset = |text: &str| plan(&symbols, text, SCOPE, &Design::default()).unwrap();
        assert_eq!(
            reset(&format!("{saved}{sibling}")),
            format!("{prefix}{sibling}")
        );
        for marked in [
            saved.replace("version = 1", "version = 1 # preserve"),
            format!("{} # preserve\n", saved.trim_end()),
        ] {
            let result = reset(&marked);
            assert!(result.contains("# preserve"));
            assert!(result.contains("[visual.\"activities.py\"]"));
        }
        let mut curated = sample();
        curated.members = Some(vec![]);
        let before = plan(&symbols, &prefix, SCOPE, &curated).unwrap();
        let empty = Design {
            members: Some(vec![]),
            ..Design::default()
        };
        let after = plan(&symbols, &before, SCOPE, &empty).unwrap();
        assert_eq!(describe(&symbols, &after, SCOPE).unwrap().design, empty);
    }
}

#[test]
fn repair_never_guesses_between_individually_valid_overrides() {
    use hug_source::adaptive::visual::propose_result_resets;
    let symbols = tools();
    let base = "[visual.'activities.py']\nversion=1\n[visual.'activities.py'.results.'activities.py:activities']\n";
    let shared = "shared = {kind='cards', title='title'}\n";
    let narrow = "narrow = {kind='cards', fields=['author']}\n";
    for layer in [shared, narrow] {
        describe(&symbols, &format!("{base}{layer}"), SCOPE).unwrap();
    }
    // Either reset resolves the conflict. A separate stale wide mapping
    // must not make this look like a uniquely repairable design.
    for wide in ["", "wide = {kind='table', fields=['old_time']}\n"] {
        let text = format!("{base}{shared}{narrow}{wide}");
        assert!(describe(&symbols, &text, SCOPE).is_err());
        assert!(propose_result_resets(&symbols, &text, SCOPE).is_none());
    }
}

#[test]
fn membership_only_reset_removes_the_generated_section() {
    let symbols = tools();
    let curated = Design {
        members: Some(vec![]),
        ..Design::default()
    };
    let saved = plan(&symbols, BASE, SCOPE, &curated).unwrap();
    let cleared = plan(&symbols, &saved, SCOPE, &Design::default()).unwrap();
    assert_eq!(cleared, BASE);
}
