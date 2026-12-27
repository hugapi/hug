//! Sparse visual tokens. A rule cannot change data, authority or behavior.
use super::settings::check_path;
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
#[derive(Clone, Debug, Serialize)]
pub struct Layer {
    pub scope: String,
    pub rules: Rules,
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
            "native" | "web" => 0,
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
}
fn check_scope(scope: &str) -> Result<(), String> {
    if scope == "project" {
        return Ok(());
    }
    if let Some(package) = scope.strip_suffix('/') {
        return check_path(package);
    }
    let (file, page) = scope.split_once(':').unwrap_or((scope, ""));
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
        validate(section.rules.get_ref()).map_err(|e| format!("{scope} — {e}"))?;
    }
    Ok(doc)
}

/// Keep empty layers available for inspection and per-property reset.
pub fn cascade(text: &str, file: &str, page: Option<&str>) -> Result<Vec<Layer>, String> {
    collect(&mut parse(text)?, file, page)
}

fn collect(doc: &mut Document, file: &str, page: Option<&str>) -> Result<Vec<Layer>, String> {
    check_path(file)?;
    let mut names = vec!["project".to_owned()];
    for (pos, _) in file.match_indices('/') {
        names.push(file[..=pos].to_owned());
    }
    names.push(file.to_owned());
    if let Some(name) = page {
        names.push(format!("{file}:{name}"));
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
            Ok(Layer { scope, rules })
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
    for s in symbols
        .iter()
        .filter(|s| s.public && s.authored_surfaces.contains(&"page"))
    {
        let scope = format!("{file}:{}", s.name);
        if let Some(section) = doc.appearance.remove(&scope) {
            pages.insert(
                s.name.clone(),
                Layer {
                    scope,
                    rules: section.rules.into_inner(),
                },
            );
        }
    }
    Ok((!layers.is_empty() || !pages.is_empty()).then_some(Launch {
        version: 1,
        layers,
        pages,
    }))
}

#[derive(Serialize)]
pub struct Launch {
    version: u8,
    layers: Vec<Layer>,
    pages: BTreeMap<String, Layer>,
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
