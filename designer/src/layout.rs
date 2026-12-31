//! One explicitly selected literal page. All offsets come from hug's source
//! inspection of the current draft, never from an editor or browser.
use hug_source::{ByteSpan, LayoutNode, PageLayout, Section};
use serde::Deserialize;
use std::{collections::BTreeMap, ops::Range, path::Path};

const UNKNOWN: &str = "Choose one unambiguous, literal @hug.page in this file.";
const OPAQUE: &str = "This page contains dynamic or unsupported code. Edit it in Python.";
const STALE: &str = "Component not found. Review the latest page structure.";
const POSITION: &str = "Select a child position in an existing row or column.";
const BEHAVIOR: &str = "Keep actions, data sources and their relationships in Python.";
const TRIVIA: &str = "This edit could move a comment or grouping. Make the change in Python.";

#[derive(Deserialize)]
#[serde(tag = "op", rename_all = "lowercase", deny_unknown_fields)]
pub enum Edit {
    Text {
        path: Vec<usize>,
        value: String,
    },
    Level {
        path: Vec<usize>,
        value: u8,
    },
    // Only the management path provides byte-exact undo for a keyword
    // that was previously absent. Keep legacy layout wire edits unchanged.
    #[serde(skip)]
    SetDisplay {
        path: Vec<usize>,
        property: String,
        value: Option<String>,
    },
    Button {
        path: Vec<usize>,
        value: String,
    },
    Move {
        path: Vec<usize>,
        to: usize,
    },
    Insert {
        path: Vec<usize>,
        at: usize,
        kind: String,
        value: String,
    },
    Remove {
        path: Vec<usize>,
    },
    Duplicate {
        path: Vec<usize>,
    },
    Wrap {
        path: Vec<usize>,
        kind: String,
    },
}

/// Paths use zero-based child indices in the result of each preceding edit.
/// No file access, project import, handler evaluation or source regeneration.
#[cfg(test)]
fn apply(path: &Path, original: &str, page: &str, edits: &[Edit]) -> Result<String, String> {
    apply_in(&BTreeMap::new(), path, original, page, edits, None).map(|(source, _, _)| source)
}

pub fn apply_in(
    files: &BTreeMap<String, String>,
    path: &Path,
    original: &str,
    page: &str,
    edits: &[Edit],
    actor: Option<&hug_author::Target>,
) -> Result<(String, PageLayout, Vec<Section>), String> {
    // Bound repeated reparsing and growth from repeated duplicate operations.
    if edits.len() > 128 {
        return Err("Review and save a smaller set of page changes.".into());
    }
    let mut source = original.to_owned();
    let (mut layout, mut evidence, mut sections) = inspect_in(files, path, &source, page, actor)?;
    let shared = sections
        .iter()
        .any(|s| s.uses.iter().any(|u| u.page == page));
    for edit in edits {
        if layout.component_version.is_some() && !matches!(edit, Edit::Text { .. }) {
            return Err("Edit component structure and actions in Python.".into());
        }
        if (actor.is_some() || shared)
            && !matches!(
                edit,
                Edit::Text { .. }
                    | Edit::Level { .. }
                    | Edit::Button { .. }
                    | Edit::SetDisplay { .. }
            )
        {
            return Err(
                "On pages with guards or shared sections, edit only local text, heading levels and button captions.".into(),
            );
        }
        let (span, replacement) = change(&source, &layout.root, edit)?;
        source.get(span.clone()).ok_or(STALE)?;
        if source.len() - span.len() + replacement.len() > original.len() + 256 * 1024 {
            return Err("Review and save a smaller set of page changes.".into());
        }
        if let Some(guard) = &mut evidence {
            guard.translate(path, &span, replacement.len())?;
        }
        source.replace_range(span, &replacement);
        let (next, verified, updated) = inspect_in(files, path, &source, page, actor)?;
        if evidence != verified {
            return Err(BEHAVIOR.into());
        }
        if layout.route != next.route || protected(&layout.root) != protected(&next.root) {
            return Err(BEHAVIOR.into());
        }
        layout = next;
        sections = updated;
    }
    Ok((source, layout, sections))
}

// Re-parsing must prove the same local provider reference and definitions,
// even when an edit before a later declaration changes its byte offset.
// The expected provider name and module come from the explicit selection.
#[derive(PartialEq)]
struct Evidence {
    reference: ByteSpan,
    module: String,
    definition: ByteSpan,
    controls: Vec<hug_source::ActorControl>,
}
impl Evidence {
    fn translate(
        &mut self,
        path: &Path,
        changed: &Range<usize>,
        bytes: usize,
    ) -> Result<(), String> {
        let adjust = |span: &mut ByteSpan| -> Result<(), String> {
            if span.start >= changed.end {
                span.start = span.start - changed.len() + bytes;
                span.end = span.end - changed.len() + bytes;
            } else if span.end > changed.start {
                return Err(BEHAVIOR.into());
            }
            Ok(())
        };
        adjust(&mut self.reference)?;
        if Path::new(&self.module) == path {
            adjust(&mut self.definition)?;
        }
        for control in &mut self.controls {
            if Path::new(&control.path) == path {
                adjust(&mut control.definition)?;
            }
        }
        Ok(())
    }
}

/// Return the exact layout accepted by the editor, or a read-only reason.
#[cfg(test)]
fn inspect(path: &Path, source: &str, page: &str) -> Result<PageLayout, String> {
    inspect_in(&BTreeMap::new(), path, source, page, None).map(|(layout, _, _)| layout)
}
fn inspect_in(
    files: &BTreeMap<String, String>,
    path: &Path,
    source: &str,
    page: &str,
    actor: Option<&hug_author::Target>,
) -> Result<(PageLayout, Option<Evidence>, Vec<Section>), String> {
    // A single parse owns all offsets in this revision. Never resolve a helper
    // by name from another version after a preceding literal changed length.
    let hug_source::SectionCatalog {
        mut pages,
        guarded,
        sections,
    } = hug_source::section_catalog(path, source, files).map_err(|_| {
        "Check Python syntax, public names and source encoding before editing this page."
    })?;
    let index = pages.iter().position(|p| p.name == page).ok_or(UNKNOWN)?;
    if let Some(target) = actor {
        let mut matches = guarded.into_iter().filter(|p| p.layout.name == page);
        let guarded = matches.next().ok_or(OPAQUE)?;
        let provider = guarded.actor;
        if matches.next().is_some() || target.name != provider.name || target.path != provider.path
        {
            return Err("Check the page’s identity provider and reopen the page.".into());
        }
        display_eligible(&pages, &guarded.layout, source)?;
        return Ok((
            guarded.layout,
            Some(Evidence {
                reference: provider.reference,
                module: provider.path,
                definition: provider.definition,
                controls: guarded.controls,
            }),
            sections,
        ));
    }
    editable(&pages, index, source)?;
    Ok((pages.swap_remove(index), None, sections))
}

pub(super) fn editable(pages: &[PageLayout], index: usize, source: &str) -> Result<(), String> {
    display_eligible(pages, &pages[index], source)
}

pub(super) fn display_eligible(
    pages: &[PageLayout],
    selected: &PageLayout,
    source: &str,
) -> Result<(), String> {
    let mut same = pages
        .iter()
        .filter(|p| p.name == selected.name || p.route == selected.route);
    let original = same.next().ok_or(UNKNOWN)?;
    if !selected
        .route
        .as_deref()
        .is_some_and(hug_source::literal_route)
        || original.name != selected.name
        || original.route != selected.route
        || original.line != selected.line
        || same.next().is_some()
    {
        return Err(UNKNOWN.into());
    }
    let mut pending = vec![&selected.root];
    let mut literal_display = false;
    while let Some(node) = pending.pop() {
        if selected.component_version.is_some() {
            if node.kind == "opaque" {
                continue;
            }
            literal_display |= node.kind == "text";
        }
        if !matches!(
            node.kind.as_str(),
            "row" | "column" | "heading" | "text" | "form" | "table" | "section" | "link" | "image"
        ) {
            return Err(OPAQUE.into());
        }
        if display(node) && (node.reference.is_some() || node.binding.is_some()) {
            return Err(OPAQUE.into());
        }
        // hug already rejects implicit concatenation. Keep ambiguous
        // multi-line literal spans with possible comments read-only too.
        for property in node.properties.values() {
            let raw = source
                .get(property.span.start..property.span.end)
                .ok_or(STALE)?;
            if raw.contains('#') && raw.contains(['\r', '\n']) {
                return Err(TRIVIA.into());
            }
        }
        pending.extend(&node.children);
    }
    if selected.component_version.is_some() && !literal_display {
        return Err(
            "This component view is computed in Python. Open its source to edit it.".into(),
        );
    }
    Ok(())
}

// Confirm that reparsing kept every interactive identity, namespace, public
// selection and event link in order. Only the button caption can differ.
#[derive(PartialEq)]
struct Identity<'a> {
    kind: &'a str,
    binding: Option<&'a str>,
    target: Option<&'a str>,
    fields: &'a [String],
    properties: Vec<(&'a str, &'a str)>,
}

fn protected(root: &LayoutNode) -> Vec<Identity<'_>> {
    let mut result = Vec::new();
    let mut pending = vec![root];
    while let Some(node) = pending.pop() {
        if matches!(
            node.kind.as_str(),
            "form" | "table" | "section" | "link" | "image"
        ) || node.properties.contains_key("key")
        {
            result.push(Identity {
                kind: &node.kind,
                binding: node.binding.as_deref(),
                target: node.target.as_deref(),
                fields: &node.fields,
                properties: node
                    .properties
                    .iter()
                    .filter(|(k, _)| *k != "button")
                    .map(|(k, p)| (k.as_str(), p.value.as_str()))
                    .collect(),
            });
        }
        pending.extend(node.children.iter().rev());
    }
    result
}

fn select<'a>(root: &'a LayoutNode, path: &[usize]) -> Result<&'a LayoutNode, String> {
    path.iter().try_fold(root, |node, i| {
        node.children.get(*i).ok_or_else(|| STALE.into())
    })
}

fn location(node: &LayoutNode) -> ByteSpan {
    // Move the reference in the page, never the definition of a local.
    node.reference.unwrap_or(node.span)
}

fn literal(value: &str) -> Result<String, String> {
    if value.trim().is_empty()
        || value.chars().any(|c| {
            c.is_control() || matches!(c, '\u{2028}'..='\u{202e}' | '\u{2066}'..='\u{2069}')
        })
    {
        return Err("Enter nonempty, single-line display text.".into());
    }
    // JSON strings are also valid ordinary double-quoted Python literals.
    serde_json::to_string(value).map_err(|_| "Cannot quote this display text.".into())
}

type Patch = (Range<usize>, String);

fn change(source: &str, root: &LayoutNode, edit: &Edit) -> Result<Patch, String> {
    match edit {
        Edit::Text { path, value } => {
            let node = select(root, path)?;
            if !display(node) {
                return Err(BEHAVIOR.into());
            }
            property(source, node, "text", literal(value)?)
        }
        Edit::Level { path, value } => {
            let node = select(root, path)?;
            if node.kind != "heading" || !(1..=6).contains(value) {
                return Err("Choose a heading and a level from 1 to 6.".into());
            }
            if *value == 1 && !node.properties.contains_key("level") {
                return Ok((node.span.start..node.span.start, String::new()));
            }
            property(source, node, "level", value.to_string())
        }
        Edit::Button { path, value } => {
            let node = select(root, path)?;
            if node.kind != "form" {
                return Err(BEHAVIOR.into());
            }
            property(source, node, "button", literal(value)?)
        }
        Edit::SetDisplay {
            path,
            property: key,
            value,
        } => {
            let node = select(root, path)?;
            match (node.kind.as_str(), key.as_str(), value.as_deref()) {
                ("form", "button", Some(caption)) => property(source, node, key, literal(caption)?),
                ("heading", "level", Some(level))
                    if matches!(level, "1" | "2" | "3" | "4" | "5" | "6") =>
                {
                    property(source, node, key, level.into())
                }
                ("heading", "level", Some(_)) => Err("Choose a heading level from 1 to 6.".into()),
                ("form", "button", None)
                    if node
                        .properties
                        .get("destructive")
                        .is_some_and(|p| p.value == "true") =>
                {
                    Err("Keep an explicit button caption for a destructive action.".into())
                }
                ("form", "button", None) | ("heading", "level", None) => {
                    remove_keyword(source, node, key)
                }
                _ => Err("Choose a form caption or a heading level.".into()),
            }
        }
        Edit::Insert {
            path,
            at,
            kind,
            value,
        } => {
            if !matches!(kind.as_str(), "text" | "heading") {
                return Err("Insert a heading or plain text.".into());
            }
            let parent = select(root, path)?;
            insert(
                source,
                parent,
                *at,
                &format!("hug.{kind}({})", literal(value)?),
            )
        }
        Edit::Wrap { path, kind } => {
            let node = select(root, path)?;
            if !display(node) || !matches!(kind.as_str(), "row" | "column") {
                return Err("Wrap a heading or plain text in a row or column.".into());
            }
            let span = node.span.start..node.span.end;
            let content = source.get(span.clone()).ok_or(STALE)?;
            Ok((span, format!("hug.{kind}({content})")))
        }
        Edit::Move { path, .. } | Edit::Remove { path } | Edit::Duplicate { path } => {
            let (&index, ancestors) = path.split_last().ok_or(POSITION)?;
            let parent = select(root, ancestors)?;
            let child = parent.children.get(index).ok_or(STALE)?;
            if !display(child) {
                return Err(BEHAVIOR.into());
            }
            let slots = slots(source, parent)?;
            match edit {
                Edit::Move { to, .. } => reorder(source, &slots, index, *to),
                Edit::Remove { .. } | Edit::Duplicate { .. } => {
                    let span = slots[index];
                    let contents = &source[span.start..span.end];
                    // Comments inside a call are outside its editable literal.
                    if contents.match_indices('#').any(|(at, _)| {
                        !child
                            .properties
                            .values()
                            .any(|p| (p.span.start..p.span.end).contains(&(at + span.start)))
                    }) {
                        return Err(TRIVIA.into());
                    }
                    if matches!(edit, Edit::Duplicate { .. }) {
                        return insert(source, parent, index + 1, contents);
                    }
                    let range = if let Some(next) = slots.get(index + 1) {
                        span.start..next.start
                    } else if index > 0 {
                        slots[index - 1].end..span.end
                    } else {
                        let tail = &source[span.end..arguments(parent)?.end];
                        let through_comma = tail.find(',').map_or(0, |i| i + 1);
                        span.start..span.end + through_comma
                    };
                    Ok((range, String::new()))
                }
                _ => unreachable!(),
            }
        }
    }
}

fn display(node: &LayoutNode) -> bool {
    matches!(node.kind.as_str(), "text" | "heading")
}

fn arguments(node: &LayoutNode) -> Result<Range<usize>, String> {
    let args = node.arguments.ok_or(OPAQUE)?;
    Ok(args.start + 1..args.end - 1)
}

// Match the first argument's indentation and newline style. Any existing
// trailing comma remains a trailing comma on the new final argument.
fn separator(body: &str) -> String {
    let prefix = &body[..body.len() - body.trim_start().len()];
    if prefix.contains(['\n', '\r']) {
        format!(",{prefix}")
    } else {
        ", ".into()
    }
}

fn property(source: &str, node: &LayoutNode, key: &str, value: String) -> Result<Patch, String> {
    if let Some(property) = node.properties.get(key) {
        let unchanged = if key == "level" {
            property.value == value
        } else {
            serde_json::to_string(&property.value).is_ok_and(|old| old == value)
        };
        if unchanged {
            return Ok((property.span.start..property.span.start, String::new()));
        }
        return Ok((property.span.start..property.span.end, value));
    }
    if key == "text" {
        return Err(OPAQUE.into());
    }
    let span = arguments(node)?;
    let body = source.get(span.clone()).ok_or(STALE)?;
    let trimmed = body.trim_end();
    if trimmed.is_empty() || trimmed.contains('#') {
        return Err(TRIVIA.into());
    }
    let at = span.start + trimmed.trim_end_matches(',').len();
    Ok((at..at, format!("{}{key}={value}", separator(body))))
}

// Forms and headings both require a first positional argument. Remove
// just the preceding comma, keyword and literal. Leave any trailing comma
// and comments in place. Parentheses and comments inside the span are
// ambiguous, so insist on an exact match before reparsing the edit.
fn remove_keyword(source: &str, node: &LayoutNode, key: &str) -> Result<Patch, String> {
    let span = node
        .properties
        .get(key)
        .ok_or("This setting already uses its default.")?
        .span;
    let body = arguments(node)?;
    let prefix = source.get(body.start..span.start).ok_or(STALE)?;
    let before = prefix
        .trim_end()
        .strip_suffix('=')
        .ok_or(TRIVIA)?
        .trim_end()
        .strip_suffix(key)
        .ok_or(TRIVIA)?
        .trim_end()
        .strip_suffix(',')
        .ok_or(TRIVIA)?;
    let rest = source.get(span.end..body.end).ok_or(STALE)?.trim_start();
    if before
        .rsplit(['\r', '\n'])
        .next()
        .is_some_and(|line| line.contains('#'))
        || !(rest.is_empty() || rest.starts_with(','))
        || rest
            .strip_prefix(',')
            .is_some_and(|tail| tail.trim_start_matches([' ', '\t']).starts_with('#'))
    {
        return Err(TRIVIA.into());
    }
    Ok((body.start + before.len()..span.end, String::new()))
}

// Only splice a sibling sequence for which we can prove where every
// separator belongs. Extra parentheses and comments require manual review.
fn slots(source: &str, parent: &LayoutNode) -> Result<Vec<ByteSpan>, String> {
    if !matches!(parent.kind.as_str(), "row" | "column") {
        return Err(POSITION.into());
    }
    let args = arguments(parent)?;
    let mut previous = args.start;
    let mut result = Vec::new();
    for child in &parent.children {
        let span = location(child);
        let gap = source.get(previous..span.start).ok_or(TRIVIA)?;
        let expected = if result.is_empty() { "" } else { "," };
        if gap.trim() != expected || span.end > args.end {
            return Err(TRIVIA.into());
        }
        previous = span.end;
        result.push(span);
    }
    let tail = source.get(previous..args.end).ok_or(TRIVIA)?.trim();
    if tail.contains('#') || (!matches!(tail, "" | ",") && !parent.properties.contains_key("key")) {
        return Err(TRIVIA.into());
    }
    Ok(result)
}

fn insert(source: &str, parent: &LayoutNode, at: usize, call: &str) -> Result<Patch, String> {
    let slots = slots(source, parent)?;
    if at > slots.len() {
        return Err(POSITION.into());
    }
    let args = arguments(parent)?;
    let body = &source[args.clone()];
    let comma = separator(body);
    if let Some(next) = slots.get(at) {
        Ok((next.start..next.start, format!("{call}{comma}")))
    } else if let Some(last) = slots.last() {
        Ok((last.end..last.end, format!("{comma}{call}")))
    } else if body.trim().is_empty() {
        Ok((args.start..args.start, call.into()))
    } else {
        let first = args.end - body.trim_start().len();
        Ok((first..first, format!("{call}{comma}")))
    }
}

fn reorder(source: &str, spans: &[ByteSpan], from: usize, to: usize) -> Result<Patch, String> {
    if to >= spans.len() {
        return Err(POSITION.into());
    }
    let start = from.min(to);
    let end = from.max(to);
    let slots = &spans[start..=end];
    let mut values = slots
        .iter()
        .map(|s| &source[s.start..s.end])
        .collect::<Vec<_>>();
    if from < to {
        values.rotate_left(1);
    } else {
        values.rotate_right(1);
    }
    let range = spans[start].start..spans[end].end;
    let mut moved = String::with_capacity(range.len());
    let mut previous = range.start;
    for (slot, value) in slots.iter().zip(values) {
        moved.push_str(&source[previous..slot.start]);
        moved.push_str(value);
        previous = slot.end;
    }
    Ok((range, moved))
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::{json, Value};

    fn draft(source: &str, edits: Value) -> Result<String, String> {
        let edits: Vec<Edit> = serde_json::from_value(edits).unwrap();
        apply(Path::new("app.py"), source, "home", &edits)
    }

    fn page(body: &str) -> String {
        format!("import hug\n@hug.page('/')\ndef home():\n    return {body}\n")
    }

    #[test]
    fn guarded_captions_preserve_definitions_after_page_and_deny_structural_edits() {
        let source = r#"import hug

def identify(request) -> str:
    return "fixture"

@hug.page("/", provide={"_actor": identify})
def home(*, _actor):
    return hug.column(hug.heading("Desk"), hug.form(save, button="Send"))

def save(text: str, *, _actor: str):
    pass
"#;
        let actor = hug_author::Target {
            path: "app.py".into(),
            name: "identify".into(),
        };
        let files = BTreeMap::new();
        let apply = |edits: Vec<Edit>, provider| {
            apply_in(
                &files,
                Path::new("app.py"),
                source,
                "home",
                &edits,
                provider,
            )
        };
        let change = || Edit::Button {
            path: vec![1],
            value: "Save ✍".into(),
        };
        assert!(apply(vec![change()], None).is_err());
        assert!(apply(
            vec![Edit::Move {
                path: vec![0],
                to: 1
            }],
            Some(&actor)
        )
        .is_err());
        let (candidate, _, _) = apply(
            vec![
                change(),
                Edit::Text {
                    path: vec![0],
                    value: "Library desk".into(),
                },
            ],
            Some(&actor),
        )
        .unwrap();
        assert_eq!(
            candidate,
            source
                .replace("Desk", "Library desk")
                .replace("Send", "Save ✍")
        );
        let ambiguous =
            format!("{source}\n@hug.page(\"/\")\ndef copy():\n    return hug.text(\"copy\")\n");
        assert!(apply_in(
            &files,
            Path::new("app.py"),
            &ambiguous,
            "home",
            &[change()],
            Some(&actor)
        )
        .is_err());
    }

    #[test]
    fn board_rehearsal_keeps_actions_and_event_links_byte_exact() {
        let board = include_str!("../../examples/board/board.py").replace("\r\n", "\n");
        for newline in ["\n", "\r\n"] {
            check_board_rehearsal(&board, newline);
        }
    }

    fn check_board_rehearsal(board: &str, newline: &str) {
        let before = board.replace('\n', newline);
        let next = draft(
            &before,
            json!([
                {"op":"text","path":[0],"value":"Dispatches"},
                {"op":"button","path":[1],"value":"Share"},
                {"op":"insert","path":[],"at":1,"kind":"text","value":"Use fictional posts."}
            ]),
        )
        .unwrap();
        let expected = board
            .replace("\"Post board\"", "\"Dispatches\"")
            .replace(
                "focus_on_success=\"text\",",
                "focus_on_success=\"text\",\n        button=\"Share\",",
            )
            .replace(
                "        composer,",
                "        hug.text(\"Use fictional posts.\"),\n        composer,",
            )
            .replace('\n', newline);
        assert_eq!(next, expected);
        let second = draft(
            &next,
            json!([
                {"op":"move","path":[1],"to":3},
                {"op":"button","path":[1],"value":"Post"}
            ]),
        )
        .unwrap();
        let parsed = inspect(Path::new("board.py"), &second, "home").unwrap();
        let [_, composer, table, note] = parsed.root.children.as_slice() else {
            panic!()
        };
        assert_eq!(composer.properties["button"].value, "Post");
        assert_eq!(composer.target.as_deref(), Some("create_post"));
        assert_eq!(table.properties["refresh_on"].value, "composer.success");
        assert_eq!(table.fields, ["created", "text"]);
        assert_eq!(note.properties["text"].value, "Use fictional posts.");
        assert!(second.contains(&format!(
            "clear_on_success=[\"text\"],{newline}        focus_on_success=\"text\","
        )));
    }

    #[test]
    fn only_the_selected_repeated_literal_changes_and_strings_stay_literal() {
        let source = "import hug
# 🐈
def send(name: str): raise AssertionError()
@hug.page('/other')
def other(): return hug.heading('Old')
@hug.page('/')
def home():
    return hug.column(
        hug.form(send,key='one',button='Old'),
        hug.form(send,key='two',button='Old'), # second
    )
"
        .replace('\n', "\r\n");
        let label = r#"Écrire"); write('example') # \"#;
        let after = draft(&source, json!([{"op":"button","path":[1],"value":label}])).unwrap();
        let exact = source.replace(
            "key='two',button='Old'",
            &format!("key='two',button={}", serde_json::to_string(label).unwrap()),
        );
        assert_eq!(after, exact);
        let next = inspect(Path::new("app.py"), &after, "home").unwrap();
        assert_eq!(next.root.children[1].properties["button"].value, label);
    }

    #[test]
    fn nested_composition_uses_paths_in_the_updated_tree() {
        let source = page("hug.column(hug.heading('A'), hug.text('B'), key='entry')");
        let next = draft(
            &source,
            json!([
                {"op":"level","path":[0],"value":2},
                {"op":"wrap","path":[1],"kind":"row"},
                {"op":"duplicate","path":[1,0]},
                {"op":"text","path":[1,1],"value":"C"},
                {"op":"move","path":[1,1],"to":0},
                {"op":"insert","path":[1],"at":1,"kind":"heading","value":"D"},
                {"op":"level","path":[1,1],"value":3},
                {"op":"remove","path":[1,2]}
            ]),
        )
        .unwrap();
        assert_eq!(next, page("hug.column(hug.heading('A', level=2), hug.row(hug.text(\"C\"), hug.heading(\"D\", level=3)), key='entry')"));
        let start = page("hug.row()");
        let single = draft(
            &start,
            json!([{"op":"insert","path":[],"at":0,"kind":"text","value":"A"}]),
        )
        .unwrap();
        assert_eq!(
            draft(&single, json!([{"op":"remove","path":[0]}])).unwrap(),
            start
        );
    }

    #[test]
    fn keep_nonliteral_or_ambiguous_layouts_read_only() {
        let edit = json!([{"op":"text","path":[],"value":"Updated"}]);
        for source in [
            page("hug.heading(get_title())"),
            page("hug.heading(f'{actor}')"),
            page("hug.heading('One' 'Two')"),
            page("hug.heading('A' # keep this comment\n        'B')"),
            page("hug.heading('Yes') if can_view() else hug.heading('No')"),
            page("hug.heading('One')").replace("def home():", "def home(actor):"),
            page("hug.heading('One')").replace("import hug", "import other as hug"),
            page("hug.heading('One')").replace("import hug", "import hug\nhug = local"),
            format!(
                "{}\n@hug.page('/')\ndef other(): return hug.heading('Two')",
                page("hug.heading('One')")
            ),
            format!("# coding: latin-1\n{}", page("hug.heading('One')")),
        ] {
            assert!(draft(&source, edit.clone()).is_err(), "{source}");
        }
    }

    #[test]
    fn keep_bound_headings_and_authority_boundaries_read_only() {
        for body in [
            "title = hug.heading('Title')\n    return hug.column(title)",
            "if allowed(): return hug.text('Private')\n    return hug.text('Public')",
            "return hug.column(hug.heading('Visible'), guard(hug.text('Private')))",
        ] {
            let source = format!("import hug\n@hug.page('/')\ndef home():\n    {body}\n");
            assert!(inspect(Path::new("app.py"), &source, "home").is_err());
            for op in ["duplicate", "remove"] {
                assert!(draft(&source, json!([{"op":op,"path":[0]}])).is_err());
            }
        }
    }

    #[test]
    fn deny_behavior_changes_and_invalid_paths() {
        let source = include_str!("../../examples/board/board.py");
        for edit in [
            json!({"op":"level","path":[0],"value":7}),
            json!({"op":"text","path":[0],"value":"   "}),
            json!({"op":"button","path":[0],"value":"No"}),
            json!({"op":"button","path":[1],"value":"\n"}),
            json!({"op":"text","path":[2],"value":"No"}),
            json!({"op":"insert","path":[],"kind":"form","at":1,"value":"No"}),
            json!({"op":"insert","path":[0],"kind":"text","at":0,"value":"No"}),
            json!({"op":"remove","path":[1]}),
            json!({"op":"remove","path":[]}),
            json!({"op":"duplicate","path":[2]}),
            json!({"op":"move","path":[1],"to":0}),
            json!({"op":"move","path":[0],"to":100}),
            json!({"op":"text","path":[5],"value":"Missing"}),
            json!({"op":"wrap","path":[0],"kind":"guard"}),
            json!({"op":"wrap","path":[1],"kind":"row"}),
        ] {
            assert!(draft(source, json!([edit])).is_err(), "{edit}");
        }
        for value in [
            json!({"op":"button","path":[1],"value":"X","start":12}),
            json!({"op":"order","path":[],"value":["x"]}),
            json!({"op":"python","path":[0],"source":"arbitrary()"}),
            json!({"op":"text","path":[-1],"value":"X"}),
        ] {
            assert!(serde_json::from_value::<Edit>(value).is_err());
        }
    }

    #[test]
    fn leave_existing_quoting_and_inferred_heading_level_alone_on_no_op() {
        let source = page("hug.heading('Existing')");
        let after = draft(
            &source,
            json!([
                {"op":"level","path":[],"value":1},
                {"op":"text","path":[],"value":"Existing"},
            ]),
        )
        .unwrap();
        assert_eq!(after, source);
    }

    #[test]
    fn comments_survive_or_block_the_edit() {
        let commented = page("hug.row(hug.text('Same'),  # second\n        hug.text('Same'))");
        assert_eq!(
            draft(&commented, json!([{"op":"move","path":[0],"to":1}])).unwrap_err(),
            TRIVIA
        );
        let changed = draft(
            &commented,
            json!([{"op":"text","path":[1],"value":"Other"}]),
        )
        .unwrap();
        assert_eq!(
            changed,
            commented.replace("        hug.text('Same')", "        hug.text(\"Other\")")
        );
        let inside = page("hug.row(hug.text( # keep me\n        'Same'))");
        assert!(draft(&inside, json!([{"op":"remove","path":[0]}])).is_err());
        let quoted = page("hug.row(hug.text('# section'))");
        assert_eq!(
            draft(&quoted, json!([{"op":"remove","path":[0]}])).unwrap(),
            page("hug.row()")
        );
    }
}
