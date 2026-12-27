use hug_source::{
    adaptive::visual::{describe, plan, propose_result_resets, propose_result_unlinks, Design},
    symbols_from_text, Symbol,
};
use serde_json::json;
use std::path::Path;
const SCOPE: &str = "activities.py";
const SOURCE: &str = "activities.py:activities";
const DEST: &str = "activities.py:history";
const EXTRA: &str = "activities.py:recent";
const BASE: &str = "# module\r\n[modules.'activities.py']\r\nlayout = 'grid' # keep\r\n";
fn tools(schema: &str) -> Vec<Symbol> {
    let module = format!("{}\n@dataclass\nclass Other:\n    {schema}\n\n_history: list[Other] = []\ndef history() -> list[Other]: return _history\ndef recent() -> list[Activity]: return _activities\nraise RuntimeError('never import')\n",include_str!("fixtures/activities.py"));
    symbols_from_text(Path::new(SCOPE), &module).unwrap()
}
fn matching() -> Vec<Symbol> {
    tools("title: str\n    author: str\n    timestamp: datetime")
}
fn design() -> Design {
    serde_json::from_value(json!({
        "results":{SOURCE:{"shared":{"kind":"custom","title":"title","badge":"author"},"wide":{"kind":"table"}}},
        "result_sources":{DEST:SOURCE}
    })).unwrap()
}
#[test]
fn shared_views_round_trip_and_detach_without_freezing_the_source() {
    let symbols = matching();
    let mut draft = design();
    let saved = plan(&symbols, BASE, SCOPE, &draft).unwrap();
    assert_eq!(describe(&symbols, &saved, SCOPE).unwrap().design, draft);
    assert!(saved
        .contains("result_sources = { \"activities.py:history\" = \"activities.py:activities\" }"));
    assert!(propose_result_unlinks(&symbols, &saved, SCOPE).is_none());
    draft.result_sources.remove(DEST);
    draft
        .results
        .insert(DEST.into(), draft.results[SOURCE].clone());
    draft.results.get_mut(SOURCE).unwrap().wide = None;
    let detached = plan(&symbols, &saved, SCOPE, &draft).unwrap();
    assert!(!detached.contains("result_sources"));
    assert!(serde_json::to_value(&draft)
        .unwrap()
        .get("result_sources")
        .is_none());
    assert_eq!(describe(&symbols, &detached, SCOPE).unwrap().design, draft);
    assert_eq!(
        plan(&symbols, &saved, SCOPE, &Design::default()).unwrap(),
        BASE
    );
}

#[test]
fn shared_views_require_visible_matching_placements_and_independent_actions() {
    let symbols = matching();
    for id in [SOURCE, DEST] {
        let hidden = format!("{BASE}hidden = ['{id}']\r\n");
        assert!(plan(&symbols, &hidden, SCOPE, &design()).is_err());
        let mut curated = design();
        curated.members = Some(vec![id.into()]);
        assert!(plan(&symbols, BASE, SCOPE, &curated).is_err());
        let mut with_prefill = design();
        with_prefill.prefills.insert(id.into(),serde_json::from_value(json!({"target":"activities.py:create_activity","fields":{"activity.title":"title"}})).unwrap());
        assert!(plan(&symbols, BASE, SCOPE, &with_prefill)
            .unwrap_err()
            .contains("prefill"));
    }
    let mut draft = design();
    draft.members = Some(vec![SOURCE.into(), DEST.into()]);
    plan(&symbols, BASE, SCOPE, &draft).unwrap();
    draft
        .results
        .insert(DEST.into(), draft.results[SOURCE].clone());
    assert!(plan(&symbols, BASE, SCOPE, &draft).is_err());
    draft.results.clear();
    assert!(plan(&symbols, BASE, SCOPE, &draft).is_err());
    let mut tied = design();
    let source = tied.results.get_mut(SOURCE).unwrap();
    source
        .targets
        .insert("web".into(), source.wide.clone().unwrap());
    assert!(plan(&symbols, BASE, SCOPE, &tied)
        .unwrap_err()
        .contains("tie"));
}

#[test]
fn reviewed_unlink_only_removes_incompatible_references() {
    let symbols = matching();
    let mut draft = design();
    draft.result_sources.insert(EXTRA.into(), SOURCE.into());
    let saved = plan(&symbols, BASE, SCOPE, &draft).unwrap();
    let saved = saved
        .replace(" }\r\nresult_sources", " } # views\r\nresult_sources")
        .trim_end()
        .to_owned()
        + " # sharing\r\n";
    for schema in [
        "author: str\n    title: str\n    timestamp: datetime",
        "title: str\n    author: int\n    timestamp: datetime",
        "title: str\n    label: str\n    timestamp: datetime",
    ] {
        let changed = tools(schema);
        assert!(describe(&changed, &saved, SCOPE)
            .unwrap_err()
            .contains("same public field"));
        assert!(propose_result_resets(&changed, &saved, SCOPE).is_none());
        let repair = propose_result_unlinks(&changed, &saved, SCOPE).unwrap();
        assert_eq!(repair.links, [(DEST.into(), SOURCE.into())].into());
        assert_eq!(
            repair.proposal,
            saved.replace(
                "\"activities.py:history\" = \"activities.py:activities\", ",
                ""
            )
        );
        let restored = describe(&changed, &repair.proposal, SCOPE).unwrap();
        assert_eq!(restored.design.results, draft.results);
        assert_eq!(restored.design.result_sources[EXTRA], SOURCE);
    }
    let stale = saved.replace("badge = \"author\"", "badge = \"former\"");
    assert!(propose_result_unlinks(&symbols, &stale, SCOPE).is_none());
    let repaired = propose_result_resets(&symbols, &stale, SCOPE).unwrap();
    assert_eq!(
        describe(&symbols, &repaired.proposal, SCOPE)
            .unwrap()
            .design
            .result_sources,
        draft.result_sources
    );
}

#[test]
fn never_guess_links_or_echo_untrusted_names() {
    let symbols = matching();
    let saved = plan(&symbols, BASE, SCOPE, &design()).unwrap();
    for bad in [
        "elsewhere.py:secret",
        "activities.py:_private",
        "activities.py:missing",
        "secret",
    ] {
        let malformed = saved.replace(DEST, bad);
        assert!(!describe(&symbols, &malformed, SCOPE)
            .unwrap_err()
            .contains(bad));
        assert!(propose_result_unlinks(&symbols, &malformed, SCOPE).is_none());
    }
    for (to, from) in [(SOURCE, DEST), (EXTRA, DEST), (EXTRA, EXTRA)] {
        let malformed = saved.replace(
            "result_sources = {",
            &format!("result_sources = {{ \"{to}\" = \"{from}\","),
        );
        assert!(describe(&symbols, &malformed, SCOPE).is_err());
        assert!(propose_result_unlinks(&symbols, &malformed, SCOPE).is_none());
    }
    let malformed = saved.replace(&format!("= \"{SOURCE}\""), "= 12");
    assert!(describe(&symbols, &malformed, SCOPE).is_err());
}

#[test]
fn unlink_keeps_explicit_view_tables_and_notes() {
    let symbols = matching();
    let base=format!("{BASE}[visual.'activities.py']\r\nversion = 1\r\n[visual.'activities.py'.results.'activities.py:activities']\r\nshared = {{kind='table'}} # trusted fields\r\n");
    let mut linked = describe(&symbols, &base, SCOPE).unwrap().design;
    linked.result_sources.insert(DEST.into(), SOURCE.into());
    let saved = plan(&symbols, &base, SCOPE, &linked).unwrap();
    linked.result_sources.clear();
    assert_eq!(plan(&symbols, &saved, SCOPE, &linked).unwrap(), base);
    let annotated = saved.replace(
        "\"activities.py:activities\" }\r\n",
        "\"activities.py:activities\" } # retain this note\r\n",
    );
    let changed = tools("title: str");
    let repair = propose_result_unlinks(&changed, &annotated, SCOPE).unwrap();
    assert!(repair.proposal.contains("# retain this note\r\n"));
    assert!(repair
        .proposal
        .ends_with("shared = {kind='table'} # trusted fields\r\n"));
    assert!(repair.proposal.starts_with(BASE));
}
