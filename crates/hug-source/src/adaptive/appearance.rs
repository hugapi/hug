//! Sparse visual tokens. A rule cannot change data, authority or behavior.
use super::{settings::check_path, visual};
use serde::{Deserialize, Serialize};
use std::collections::{BTreeMap, BTreeSet};
use toml::Spanned;

#[derive(Default, Clone, Debug, PartialEq, Eq, Deserialize, Serialize)]
#[serde(default, deny_unknown_fields)]
pub struct Style {
    #[serde(skip_serializing_if = "Option::is_none")]
    pub accent: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub font: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub scale: Option<u8>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub spacing: Option<u8>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub radius: Option<u8>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub density: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub emphasis: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub interaction: Option<String>,
}

pub type Rules = BTreeMap<String, Style>;
#[derive(Clone, Debug, Default, Serialize)]
pub struct Layer {
    pub scope: String,
    pub rules: Rules,
    /// Exact ordered public names required before applying the mapping.
    #[serde(skip_serializing_if = "Vec::is_empty")]
    pub columns: Vec<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub result: Option<visual::Views>,
}

fn axes(target: &str) -> Result<[Option<&str>; 4], String> {
    let mut result = [None; 4];
    if target == "shared" {
        return Ok(result);
    }
    let mut next = 0;
    let error = "Choose a renderer, width, appearance or platform in that order, separated by +.";
    for token in target.split('+') {
        let axis = match token {
            "native" | "web" | "terminal" => 0,
            "narrow" | "wide" => 1,
            "light" | "dark" => 2,
            "linux" | "windows" | "macos" | "android" | "ios" => 3,
            _ => return Err(error.into()),
        };
        if axis < next {
            return Err(error.into());
        }
        result[axis] = Some(token);
        next = axis + 1;
    }
    Ok(result)
}

pub fn validate(rules: &Rules) -> Result<(), String> {
    if rules.len() > 96 {
        return Err("Use at most 96 appearance targets per scope.".into());
    }
    for (target, style) in rules {
        if style == &Style::default()
            || style.scale.is_some_and(|s| !(80..=200).contains(&s))
            || style.spacing.is_some_and(|s| s > 64)
            || style.radius.is_some_and(|s| s > 48)
            || style.accent.as_deref().is_some_and(|a| {
                a.len() != 7
                    || !a.starts_with('#')
                    || !a[1..].bytes().all(|b| b.is_ascii_hexdigit())
            })
            || style
                .font
                .as_deref()
                .is_some_and(|s| !matches!(s, "system" | "serif" | "mono"))
            || style
                .emphasis
                .as_deref()
                .is_some_and(|s| !matches!(s, "normal" | "bold"))
            || style
                .interaction
                .as_deref()
                .is_some_and(|s| !matches!(s, "standard" | "strong"))
            || style
                .density
                .as_deref()
                .is_some_and(|s| !matches!(s, "compact" | "standard" | "comfortable"))
        {
            return Err(format!("Check appearance properties for {target}. Use a color seed #RRGGBB, scale 80–200, spacing 0–64, radius 0–48 and standard or strong interaction outlines."));
        }
    }
    check_targets(rules)
}

// Equal-specificity rules on different axes must commute.
pub(super) fn check_targets<T: Serialize>(rules: &BTreeMap<String, T>) -> Result<(), String> {
    let mut prior = Vec::new();
    for (target, style) in rules {
        let selectors = axes(target)?;
        let keys: BTreeSet<_> = serde_json::to_value(style)
            .unwrap()
            .as_object()
            .unwrap()
            .keys()
            .cloned()
            .collect();
        let count = selectors.iter().flatten().count();
        for (other, other_axes, n, props) in &prior {
            if *n == count
                && !keys.is_disjoint(props)
                && selectors
                    .iter()
                    .zip(other_axes)
                    .all(|(x, y): (_, &Option<&str>)| x.is_none() || y.is_none() || x == y)
            {
                return Err(format!("Appearance rules {other} and {target} tie. Remove the overlapping property or use a more specific target."));
            }
        }
        prior.push((target, selectors, count, keys));
    }
    Ok(())
}

#[derive(Deserialize)]
struct Document {
    #[serde(default)]
    appearance: BTreeMap<String, Section>,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Section {
    version: u8,
    rules: Spanned<Rules>,
    columns: Option<Vec<String>>,
    result: Option<visual::Views>,
}

fn public_name(name: &str) -> bool {
    use icu_properties::{
        props::{XidContinue, XidStart},
        CodePointSetData,
    };
    name.starts_with(|c| CodePointSetData::new::<XidStart>().contains(c))
        && name
            .chars()
            .all(|c| CodePointSetData::new::<XidContinue>().contains(c))
}

// A table promotion can change presentation only. It cannot declare a new
// reader, widen the authored projection or infer field types.
fn check_result(scope: &str, columns: &[String], result: &visual::Views) -> Result<(), String> {
    if !scope
        .split_once(':')
        .and_then(|(_, page)| page.split_once('/'))
        .is_some_and(|(page, _)| public_name(page))
    {
        return Err("Choose a keyed table on a public page for result presentation.".into());
    }
    let mut seen = BTreeSet::new();
    if columns.is_empty()
        || columns
            .iter()
            .any(|name| !public_name(name) || crate::hide_default(name) || !seen.insert(name))
    {
        return Err("List each public table column once, in its original order.".into());
    }
    if !result.targets.is_empty() {
        return Err("Use only shared, narrow and wide page result views.".into());
    }
    for view in [&result.shared, &result.narrow, &result.wide]
        .into_iter()
        .flatten()
    {
        let allowed = visual::View {
            kind: view.kind.clone(),
            fields: view.fields.clone(),
            title: view.title.clone(),
            subtitle: view.subtitle.clone(),
            ..Default::default()
        };
        if !matches!(view.kind.as_str(), "" | "auto" | "table" | "cards") || *view != allowed {
            return Err(
                "Choose automatic, table or cards with fields, title and subtitle only.".into(),
            );
        }
    }
    result.check(&visual::ResultShape {
        columns: columns.to_vec(),
        fields: vec![],
    })
}

fn check_scope(scope: &str) -> Result<(), String> {
    if scope == "project" {
        return Ok(());
    }
    if let Some(package) = scope.strip_suffix('/') {
        return check_path(package);
    }
    let (file, page) = scope.split_once(':').unwrap_or((scope, ""));
    let page = if let Some((name, key)) = page.split_once('/') {
        if name.is_empty() || !crate::valid_component_key(key) {
            return Err(
                "Choose one component key after the page name, such as app.py:home/editor.".into(),
            );
        }
        name
    } else {
        page
    };
    check_path(file)?;
    if !file.ends_with(".py")
        || scope.ends_with(':')
        || page.contains([':', '/', '\\'])
        || (!page.is_empty() && !crate::printable(page))
    {
        return Err("Use a module or named page in this project.".into());
    }
    Ok(())
}
fn parse(text: &str) -> Result<Document, String> {
    if text.len() > 65536 {
        return Err("Keep hug.layout.toml at most 64 KiB.".into());
    }
    let doc: Document = toml::from_str(text).map_err(|err| {
        format!(
            "Check appearance settings near byte {}.",
            err.span().map_or(0, |s| s.start)
        )
    })?;
    for (scope, section) in &doc.appearance {
        check_scope(scope)?;
        if section.version != 1 {
            return Err("Unsupported appearance version.".into());
        }
        match (&section.columns, &section.result) {
            (None, None) => (),
            (Some(columns), Some(result)) => check_result(scope, columns, result)?,
            _ => return Err("Specify columns and result together for a keyed page table.".into()),
        }
        validate(section.rules.get_ref()).map_err(|e| format!("{scope} — {e}"))?;
    }
    Ok(doc)
}

/// Keep empty layers available for inspection and per-property reset.
pub fn cascade(text: &str, file: &str, page: Option<&str>) -> Result<Vec<Layer>, String> {
    collect(&mut parse(text)?, file, page)
}

fn page_scope(file: &str, page: &str) -> Result<String, String> {
    if page.contains('/') {
        return Err("Choose a page name without a placement key.".into());
    }
    let scope = format!("{file}:{page}");
    check_scope(&scope)?;
    Ok(scope)
}

/// Look up explicit overrides on one authored page without changing the page
/// cascade. A stored key alone does not establish that the component exists.
pub fn placements(text: &str, file: &str, page: &str) -> Result<BTreeMap<String, Layer>, String> {
    check_path(file)?;
    Ok(keyed_layers(&parse(text)?, &page_scope(file, page)?))
}

fn keyed_layers(doc: &Document, scope: &str) -> BTreeMap<String, Layer> {
    let prefix = format!("{scope}/");
    doc.appearance
        .range(prefix.clone()..)
        .take_while(|(name, _)| name.starts_with(&prefix))
        .filter(|(_, section)| section.result.is_some() || !section.rules.get_ref().is_empty())
        .map(|(name, section)| {
            (
                name[prefix.len()..].to_owned(),
                Layer {
                    scope: name.clone(),
                    rules: section.rules.get_ref().clone(),
                    columns: section.columns.clone().unwrap_or_default(),
                    result: section.result.clone(),
                },
            )
        })
        .collect()
}

fn collect(doc: &mut Document, file: &str, page: Option<&str>) -> Result<Vec<Layer>, String> {
    check_path(file)?;
    let mut names = vec!["project".to_owned()];
    for (pos, _) in file.match_indices('/') {
        names.push(file[..=pos].to_owned());
    }
    names.push(file.to_owned());
    if let Some(name) = page {
        names.push(page_scope(file, name)?);
    }
    names
        .into_iter()
        .map(|scope| {
            check_scope(&scope)?;
            let rules = doc
                .appearance
                .remove(&scope)
                .map(|s| s.rules.into_inner())
                .unwrap_or_default();
            Ok(Layer {
                scope,
                rules,
                ..Default::default()
            })
        })
        .collect()
}
/// Transmit only rules relevant to this launch. Private page names, empty
/// layers and unrelated style scopes stay out of the browser payload.
pub fn launch(text: &str, file: &str, symbols: &[crate::Symbol]) -> Result<Option<Launch>, String> {
    let mut doc = parse(text)?;
    let layers = collect(&mut doc, file, None)?
        .into_iter()
        .filter(|l| !l.rules.is_empty())
        .collect::<Vec<_>>();
    let mut pages = BTreeMap::new();
    let mut placements = BTreeMap::new();
    for s in symbols
        .iter()
        .filter(|s| s.public && s.authored_surfaces.contains(&"page"))
    {
        let scope = format!("{file}:{}", s.name);
        let keyed = keyed_layers(&doc, &scope);
        if !keyed.is_empty() {
            placements.insert(s.name.clone(), keyed);
        }
        if let Some(section) = doc.appearance.remove(&scope) {
            pages.insert(
                s.name.clone(),
                Layer {
                    scope,
                    rules: section.rules.into_inner(),
                    ..Default::default()
                },
            );
        }
    }
    Ok(
        (!layers.is_empty() || !pages.is_empty() || !placements.is_empty()).then_some(Launch {
            version: 1,
            layers,
            pages,
            placements,
        }),
    )
}

#[derive(Serialize)]
pub struct Launch {
    version: u8,
    layers: Vec<Layer>,
    pages: BTreeMap<String, Layer>,
    #[serde(skip_serializing_if = "BTreeMap::is_empty")]
    placements: BTreeMap<String, BTreeMap<String, Layer>>,
}

/// Append one promoted table to a new keyed scope. Recheck the exact public
/// column list against the live table before applying these display choices.
pub fn plan_result(
    text: &str,
    scope: &str,
    columns: &[String],
    result: &visual::Views,
) -> Result<String, String> {
    check_scope(scope)?;
    check_result(scope, columns, result)?;
    if parse(text)?.appearance.contains_key(scope) {
        return Err(
            "This placement already has an appearance section. Choose a new table key.".into(),
        );
    }
    let nl = if text.contains("\r\n") { "\r\n" } else { "\n" };
    let mut candidate = text.to_owned();
    if !text.is_empty() && !text.ends_with('\n') {
        candidate.push_str(nl);
    }
    let key = serde_json::to_string(scope).unwrap();
    let names = serde_json::to_string(columns).unwrap();
    let value = visual::inline(&serde_json::to_value(result).unwrap(), nl, 0);
    candidate.push_str(&format!("[appearance.{key}]{nl}version = 1{nl}rules = {{}}{nl}columns = {names}{nl}result = {value}{nl}"));
    if parse(&candidate)?
        .appearance
        .get(scope)
        .is_none_or(|s| s.columns.as_deref() != Some(columns) || s.result.as_ref() != Some(result))
    {
        return Err("Check the promoted result before saving.".into());
    }
    Ok(candidate)
}

pub fn plan(text: &str, scope: &str, rules: &Rules) -> Result<String, String> {
    check_scope(scope)?;
    validate(rules)?;
    let prior = parse(text)?.appearance.remove(scope);
    if prior
        .as_ref()
        .map(|s| s.rules.get_ref())
        .cloned()
        .unwrap_or_default()
        == *rules
    {
        return Ok(text.into());
    }
    let nl = if text.contains("\r\n") { "\r\n" } else { "\n" };
    // Only the reviewed inline target map changes. Keep unrelated sections,
    // trailing comments, spelling of the scope and newline convention.
    let mut candidate = text.to_owned();
    let value = super::visual::inline(&serde_json::to_value(rules).unwrap(), nl, 0);
    if let Some(old) = prior {
        let span = old.rules.span();
        let raw = &text[span.clone()];
        if !raw.starts_with('{') || raw.contains('\n') {
            return Err("Edit the custom appearance table manually to preserve comments.".into());
        }
        candidate.replace_range(span, &value);
    } else {
        if !text.is_empty() && !text.ends_with('\n') {
            candidate.push_str(nl);
        }
        let key = serde_json::to_string(scope).unwrap();
        candidate.push_str(&format!(
            "[appearance.{key}]{nl}version = 1{nl}rules = {value}{nl}"
        ));
    }
    if parse(&candidate)?
        .appearance
        .remove(scope)
        .is_none_or(|s| s.rules.get_ref() != rules)
    {
        return Err("Check the effective appearance before saving.".into());
    }
    Ok(candidate)
}

#[cfg(test)]
mod tests {
    use super::*;
    fn rules(text: &str) -> Rules {
        serde_json::from_str(text).unwrap()
    }
    #[test]
    fn terminal_is_an_independent_renderer() {
        let all = rules(
            r#"{"native":{"emphasis":"normal"},"web":{"emphasis":"normal"},"terminal":{"emphasis":"bold"},"terminal+narrow":{"spacing":4}}"#,
        );
        let saved = plan("# keep\n", "project", &all).unwrap();
        assert_eq!(cascade(&saved, "file.py", None).unwrap()[0].rules, all);
        for key in ["native+terminal", "terminal+web", "narrow+terminal"] {
            assert!(validate(&rules(&format!(r#"{{"{key}":{{"spacing":4}}}}"#))).is_err());
        }
        assert!(validate(&rules(r#"{"terminal":{"spacing":8},"dark":{"spacing":4}}"#)).is_err());
    }

    #[test]
    fn cascade_preserves_other_scopes_and_comments() {
        let shared = rules(r##"{"shared":{"accent":"#245c90"},"web+narrow":{"scale":115}}"##);
        let doc = plan("# keep\r\n", "project", &shared).unwrap();
        let saved = plan(&doc, "pkg/", &rules(r#"{"native":{"spacing":12}}"#)).unwrap();
        assert!(saved.starts_with(&doc));
        let layers = cascade(&saved, "pkg/forms/file.py", Some("home")).unwrap();
        assert_eq!(layers[0].rules, shared);
        assert_eq!(layers[1].rules["native"].spacing, Some(12));
        assert_eq!(layers.last().unwrap().scope, "pkg/forms/file.py:home");
        let cleared = plan(&saved, "pkg/", &Rules::new()).unwrap();
        assert!(cleared.starts_with(&doc));
        assert!(!cleared.replace("\r\n", "").contains('\n'));
        assert!(cascade(&cleared, "pkg/forms/file.py", None).unwrap()[1]
            .rules
            .is_empty());
    }

    #[test]
    fn interaction_can_restore_standard_or_inherit_without_affecting_other_tokens() {
        let base = plan(
            "",
            "project",
            &rules(r#"{"shared":{"interaction":"strong"}}"#),
        )
        .unwrap();
        let scope = "desk.py";
        let local = plan(
            &base,
            scope,
            &rules(r#"{"web+narrow":{"interaction":"standard","radius":8}}"#),
        )
        .unwrap();
        let layers = cascade(&local, scope, None).unwrap();
        assert_eq!(
            layers.last().unwrap().rules["web+narrow"]
                .interaction
                .as_deref(),
            Some("standard")
        );
        let cleared = plan(&local, scope, &rules(r#"{"web+narrow":{"radius":8}}"#)).unwrap();
        assert!(cleared.starts_with(&base));
        assert_eq!(cleared.matches("interaction").count(), 1);
        let layers = cascade(&cleared, scope, None).unwrap();
        let leaf = &layers.last().unwrap().rules["web+narrow"];
        assert_eq!(leaf.radius, Some(8));
        assert_eq!(leaf.interaction, None);
    }

    #[test]
    fn placements_are_sparse_and_distinct_from_the_page_cascade() {
        let shared = rules(r#"{"shared":{"spacing":12}}"#);
        let other = plan("# keep\r\n", "app.py:homework/editor", &shared).unwrap();
        let base = plan(&other, "app.py:home", &shared).unwrap();
        let local = rules(r#"{"narrow":{"radius":2}}"#);
        let scope = "app.py:home/edit-2";
        let text = plan(&base, scope, &local).unwrap();
        let chosen = placements(&text, "app.py", "home").unwrap();
        assert_eq!(chosen.len(), 1);
        assert_eq!(chosen["edit-2"].rules, local);
        assert_eq!(chosen["edit-2"].scope, scope);
        assert_eq!(
            cascade(&text, "app.py", Some("home"))
                .unwrap()
                .last()
                .unwrap()
                .rules,
            shared
        );
        assert!(cascade(&text, "app.py", Some("home/edit-2")).is_err());
        let reset = plan(&text, scope, &Rules::new()).unwrap();
        assert!(reset.starts_with(&base));
        assert!(placements(&reset, "app.py", "home").unwrap().is_empty());
        assert_eq!(
            placements(&reset, "app.py", "homework").unwrap()["editor"].rules,
            shared
        );
        for bad in [
            "app.py:home/a.b",
            "app.py:home/a/b",
            "app.py:home/",
            "app.py:/a",
            "app.py:home/a b",
            "app.py:home/a:b",
        ] {
            assert!(plan("", bad, &local).is_err(), "{bad}");
        }
    }

    #[test]
    fn only_public_authored_pages_transmit_keyed_styles() {
        let symbols = crate::symbols_from_text(
            std::path::Path::new("app.py"),
            r#"
import hug
@hug.page("/")
def home(): return hug.text("Home")
@hug.page("/private")
def _private(): return hug.text("Private")
def helper(): pass
"#,
        )
        .unwrap();
        let style = rules(r#"{"shared":{"radius":4}}"#);
        let mut text = String::new();
        for scope in [
            "other.py:home/editor",
            "app.py:_private/editor",
            "app.py:helper/editor",
        ] {
            text = plan(&text, scope, &style).unwrap();
        }
        assert!(launch(&text, "app.py", &symbols).unwrap().is_none());
        let keyed = plan(&text, "app.py:home/editor", &style).unwrap();
        let data = serde_json::to_value(launch(&keyed, "app.py", &symbols).unwrap()).unwrap();
        assert_eq!(
            data["placements"],
            serde_json::json!({"home":{"editor":{"scope":"app.py:home/editor","rules":style}}})
        );
        let plain = plan(&text, "app.py:home", &style).unwrap();
        let data = serde_json::to_value(launch(&plain, "app.py", &symbols).unwrap()).unwrap();
        assert!(data.get("placements").is_none());
        assert_eq!(data["pages"]["home"]["scope"], "app.py:home");
    }

    #[test]
    fn promoted_table_retains_reviewed_columns_through_style_changes() {
        let scope = "app.py:home/activities";
        let names = ["title".to_owned(), "author".to_owned()];
        let result: visual::Views = serde_json::from_str(
            r#"{
            "shared":{"kind":"cards","title":"title","subtitle":"author"},
            "narrow":{"fields":["author","title"]},"wide":{"kind":"table"}
        }"#,
        )
        .unwrap();
        let base = "[project]\r\nlayout = 'grid' # keep\r\n";
        let text = plan_result(base, scope, &names, &result).unwrap();
        assert!(text.starts_with(base));
        assert!(!text.replace("\r\n", "").contains('\n'));
        assert!(plan_result(&text, scope, &names, &result).is_err());
        let styled = plan(&text, scope, &rules(r#"{"shared":{"scale":120}}"#)).unwrap();
        let reset = plan(&styled, scope, &Rules::new()).unwrap();
        let symbols = crate::symbols_from_text(
            std::path::Path::new("app.py"),
            "import hug\n@hug.page('/')\ndef home(): raise RuntimeError\n",
        )
        .unwrap();
        for candidate in [&text, &styled, &reset] {
            assert_eq!(
                super::super::settings::preferences(candidate)
                    .unwrap()
                    .0
                    .as_deref(),
                Some("grid")
            );
            let value =
                serde_json::to_value(launch(candidate, "app.py", &symbols).unwrap()).unwrap();
            let layer = &value["placements"]["home"]["activities"];
            assert_eq!(layer["columns"], serde_json::json!(names));
            assert_eq!(layer["result"], serde_json::json!(result));
            let placement = placements(candidate, "app.py", "home").unwrap();
            assert_eq!(placement["activities"].result.as_ref(), Some(&result));
        }
        assert_eq!(
            text.split_once("columns =").unwrap().1,
            reset.split_once("columns =").unwrap().1
        );
    }

    #[test]
    fn reject_stale_hidden_or_unsupported_page_mappings() {
        let scope = "app.py:home/log";
        let names = ["title".to_owned(), "author".to_owned()];
        let table = serde_json::from_str(r#"{"shared":{"kind":"auto"}}"#).unwrap();
        for invalid in [
            "app.py",
            "project",
            "app.py:home",
            "app.py:_private/log",
            "app.py:home/log.item",
        ] {
            assert!(plan_result("", invalid, &names, &table).is_err());
        }
        for invalid in [
            vec![],
            vec!["_private"],
            vec!["password"],
            vec!["a.b"],
            vec!["x", "x"],
        ] {
            assert!(plan_result(
                "",
                scope,
                &invalid.into_iter().map(String::from).collect::<Vec<_>>(),
                &table
            )
            .is_err());
        }
        for value in [
            r#"{}"#,
            r#"{"shared":{"kind":"cards","title":"title"},"narrow":{"fields":["author"]}}"#,
            r#"{"wide":{"fields":["title","title"]}}"#,
            r#"{"wide":{"fields":["gone"]}}"#,
            r#"{"shared":{"kind":"list"}}"#,
            r#"{"narrow":{"search":false}}"#,
            r#"{"shared":{"decimals":{}}}"#,
            r#"{"targets":{"web":{"kind":"table"}}}"#,
        ] {
            let invalid = serde_json::from_str(value).unwrap();
            assert!(plan_result("", scope, &names, &invalid).is_err(), "{value}");
        }
        for fragment in [
            "columns=['title']",
            "result={shared={kind='table'}}",
            "columns=['title']\nresult={shared={kind='chart'}}",
        ] {
            let text = format!("[appearance.'{scope}']\nversion=1\nrules={{}}\n{fragment}");
            assert!(placements(&text, "app.py", "home").is_err());
        }
    }

    #[test]
    fn reject_ambiguous_and_unsafe_rules() {
        for bad in [
            r#"{"shared":{"interaction":"invisible"}}"#,
            r#"{"web":{"interaction":"strong"},"dark":{"interaction":"standard"}}"#,
            r#"{"dark":{"spacing":6},"web":{"spacing":9}}"#,
            r#"{"web+native":{"spacing":12}}"#,
            r#"{"narrow+web":{"scale":85}}"#,
            r#"{"shared":{"accent":"url()"}} "#,
            r#"{"shared":{"scale":0}}"#,
        ] {
            assert!(validate(&rules(bad)).is_err());
        }
        validate(&rules(
            r#"{"web":{"font":"mono"},"dark":{"spacing":0},"web+dark":{"font":"system"}}"#,
        ))
        .unwrap();
        assert!(plan("", "../file.py", &Rules::new()).is_err());
    }
}
