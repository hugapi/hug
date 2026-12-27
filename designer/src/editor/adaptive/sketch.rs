//! A blank canvas proposes ordinary, unfinished Python. No Python text,
//! module to edit or arbitrary path is accepted from a rendering client.
use super::{canvas, diff, nonce, settings, transaction, visual, Project, Transaction, STALE};
use crate::{editor::stub_save, pages::Mode, storage::Snapshot};
use hug_source::{adaptive, Symbol};
use serde::Deserialize;
use serde_json::{json, Value};
use std::{collections::BTreeSet, path::Path};

const REVIEW: &str = "Review and acknowledge the exact Python and layout changes first.";
const NAME: &str =
    "Use distinct public Python names and keep generated imports and types unshadowed.";
const OCCUPIED: &str =
    "This module already has layout settings. Choose a new name or review hug.layout.toml.";
const AFTER: &str = "Saved the new module. Refresh the project to locate the unfinished function.";

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Field {
    name: String,
    kind: String,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Sketch {
    path: String,
    record: String,
    writer: String,
    reader: String,
    parameter: String,
    fields: Vec<Field>,
    timestamp: Option<String>,
    #[serde(default)]
    visual: visual::Design,
    #[serde(default)]
    appearance: std::collections::BTreeMap<String, super::appearance::Rules>,
    #[serde(default)]
    organization: settings::Organization,
    layout: Option<String>,
    #[serde(default)]
    order: Vec<usize>,
    mode: Mode,
    digest: Option<String>,
    #[serde(default)]
    acknowledged: bool,
}

fn identifier(name: &str) -> bool {
    name.len() <= 100
        && name.is_ascii()
        && hug_render::public_identifier(name)
        && !hug_source::hide_default(name)
        && !matches!(
            name,
            "dataclass"
                | "field"
                | "datetime"
                | "NotImplementedError"
                | "list"
                | "str"
                | "bool"
                | "int"
                | "float"
        )
}

fn generate(
    record: &str,
    writer: &str,
    reader: &str,
    parameter: &str,
    fields: &[Field],
    timestamp: Option<&str>,
) -> Result<String, String> {
    if fields.is_empty() || fields.len() > 32 {
        return Err("Choose between one and 32 public input fields.".into());
    }
    let mut globals = BTreeSet::new();
    for name in [record, writer, reader] {
        if !identifier(name) || !globals.insert(name) {
            return Err(NAME.into());
        }
    }
    if !identifier(parameter) {
        return Err(NAME.into());
    }
    let mut source = "from dataclasses import dataclass".to_string();
    if timestamp.is_some() {
        source.push_str(", field\nfrom datetime import datetime");
    }
    source.push_str(&format!("\n\n\n@dataclass\nclass {}:\n", record));
    let mut names = BTreeSet::new();
    for Field { name, kind } in fields {
        if !identifier(name) || !names.insert(name.as_str()) {
            return Err(NAME.into());
        }
        if !matches!(kind.as_str(), "str" | "int" | "float" | "bool") {
            return Err("Choose str, int, float or bool for each input.".into());
        }
        source.push_str(&format!("    {name}: {kind}\n"));
    }
    if let Some(name) = timestamp {
        if !identifier(name) || names.contains(name) {
            return Err(NAME.into());
        }
        source.push_str(&format!(
            "    {name}: datetime = field(default_factory=datetime.now, init=False)\n"
        ));
    }
    source.push_str(&format!(
            "\n\n_items: list[{record}] = []\n\n\ndef {writer}({parameter}: {record}):\n    raise NotImplementedError\n\n\ndef {reader}() -> list[{record}]:\n    return _items\n"));
    Ok(source)
}

// Recognize only the generator's exact output. This exception affects
// inert editing only. Discovery and Run retain the original placeholder.
pub(super) fn generated(source: &str, symbols: &[Symbol]) -> Option<usize> {
    let [writer, reader] = symbols else {
        return None;
    };
    let line = writer.placeholder_line?;
    let record = source
        .lines()
        .find_map(|s| s.strip_prefix("class ")?.strip_suffix(':'))?;
    let (parameter, _) = writer.fields.first()?.name.split_once('.')?;
    let fields = writer
        .fields
        .iter()
        .map(|f| {
            Some(Field {
                name: f.name.split_once('.')?.1.to_owned(),
                kind: f.annotation.clone()?,
            })
        })
        .collect::<Option<Vec<_>>>()?;
    let timestamp = source.lines().find_map(|s| {
        s.strip_prefix("    ")?
            .strip_suffix(": datetime = field(default_factory=datetime.now, init=False)")
    });
    let check = generate(
        record,
        &writer.name,
        &reader.name,
        parameter,
        &fields,
        timestamp,
    )
    .ok()?;
    (check == source).then_some(line)
}

impl Sketch {
    fn layout(&self, symbols: &[Symbol], text: &str) -> Result<String, String> {
        let prior = text
            .parse::<toml_edit::DocumentMut>()
            .map_err(|_| "Check hug.layout.toml syntax.")?;
        if ["visual", "modules", "appearance"].iter().any(|kind| {
            prior
                .get(kind)
                .and_then(toml_edit::Item::as_table_like)
                .is_some_and(|modules| {
                    modules
                        .iter()
                        .any(|(name, _)| name.eq_ignore_ascii_case(&self.path))
                })
        }) || settings::scope_preferences(text, "project")?
            .1
            .iter()
            .any(|name| {
                name.split_once(':')
                    .is_some_and(|(file, _)| file.eq_ignore_ascii_case(&self.path))
            })
        {
            return Err(OCCUPIED.into());
        }
        let layout = match self.layout.as_deref() {
            None | Some("inherit") => None,
            Some(name @ ("auto" | "stack" | "grid" | "sidebar")) => Some(name),
            _ => return Err("Choose an available layout or inherit the project layout.".into()),
        };
        let order = self
            .order
            .iter()
            .map(|&id| {
                let symbol = symbols.get(id).ok_or("Choose only tools in this draft.")?;
                Ok::<_, String>(format!("{}:{}", self.path, symbol.name))
            })
            .collect::<Result<Vec<_>, _>>()?;
        let planned = settings::plan_file(
            symbols,
            text,
            &self.path,
            layout,
            &order,
            &self.organization,
        )?;
        let planned = visual::plan(symbols, &planned, &self.path, &self.visual)?;
        super::apply_styles(&planned, &self.path, &self.appearance)
    }

    fn proposal(&self, root: &Path) -> Result<(Value, Transaction), String> {
        let mut dependencies = vec![];
        stub_save::check_siblings(root, &[&self.path], false, |item| dependencies.push(item))?;
        let source = generate(
            &self.record,
            &self.writer,
            &self.reader,
            &self.parameter,
            &self.fields,
            self.timestamp.as_deref(),
        )?;
        let path = Path::new(&self.path);
        let (mut symbols, page) = adaptive::module_from_text(path, &source).map_err(|_| NAME)?;
        let [writer, reader] = symbols.as_slice() else {
            return Err(NAME.into());
        };
        if page
            || writer.name != self.writer
            || reader.name != self.reader
            || !writer.public
            || !reader.public
            || writer.fields.len() != self.fields.len()
            || writer
                .fields
                .iter()
                .zip(&self.fields)
                .any(|(input, field)| input.name != format!("{}.{}", self.parameter, field.name))
        {
            return Err(NAME.into());
        }
        let line = generated(&source, &symbols).ok_or(NAME)?;
        // Only this generated writer is provisional. The unmodified source
        // is saved and independently checked by the real launch service.
        symbols[0].placeholder_line = None;
        let before = transaction::read_layout(root)?;
        let text = std::str::from_utf8(before.as_deref().unwrap_or_default()).map_err(|_| STALE)?;
        let layout = self.layout(&symbols, text)?;
        let ids = symbols
            .iter()
            .enumerate()
            .map(|(id, s)| (s.name.as_str(), id))
            .collect();
        let mut visual = canvas::project(&symbols, &self.path, &layout, "", ids, "")?;
        if visual["targets"].as_array().map(Vec::len) != Some(2)
            || (visual["sections"].as_array().is_some_and(Vec::is_empty)
                && self.visual == visual::Design::default())
        {
            return Err("Keep a supported record and at least one visible tool.".into());
        }
        let result = format!("{}:{}", self.path, self.reader);
        let columns: Vec<_> = self
            .fields
            .iter()
            .map(|f| &f.name)
            .chain(self.timestamp.iter())
            .collect();
        if visual["results"][result]["columns"] != json!(columns) {
            return Err("Choose public scalar fields for the reader's record.".into());
        }
        visual["sketch"] = json!(true);
        visual["unfinished"] = json!({"name":self.writer,"body_line":line});
        let tx = Transaction::sketch(
            root,
            path,
            source.as_bytes().to_owned(),
            self.timestamp.is_some(),
            before,
            layout.into_bytes(),
            dependencies,
        )?;
        let mut review = vec![
            format!("Create {} and save its proposed layout. No Python runs during review or save.",self.path),
            format!("{} raises NotImplementedError on line {line}. Implement the writer before running this application.", self.writer),
            format!("{} returns a process-local list. Nothing persists across restarts.", self.reader)
        ];
        if self.timestamp.is_some() {
            review.push("Creating a record reads the local clock. The generated timestamp is not a form input.".into());
        }
        Ok((
            json!({"file":self.path,"visual":visual,"source":source,"body_line":line,"review":review}),
            tx,
        ))
    }
}

impl Project {
    pub(in crate::editor) fn sketch(&self, draft: Sketch) -> Result<Value, String> {
        if !self.scope.recursive() {
            return Err("Open a project folder to create an application.".into());
        }
        if matches!(draft.mode, Mode::Save) != draft.acknowledged
            || draft.acknowledged != draft.digest.is_some()
        {
            return Err(REVIEW.into());
        }
        let mut state = self.arrangement.lock().map_err(|_| STALE)?;
        let approved = if let Some(digest) = &draft.digest {
            if !state
                .pending_sketch
                .as_ref()
                .is_some_and(|(token, _)| token == digest)
            {
                return Err(REVIEW.into());
            }
            state.pending_sketch.take().map(|(_, digest)| digest)
        } else {
            None
        };
        let (mut result, tx) = draft.proposal(&self.root)?;
        match draft.mode {
            Mode::Preview => return Ok(result),
            Mode::Review => {
                let token = nonce()?;
                result["digest"] = json!(token);
                result["diff"] = json!(diff(&tx)?);
                state.pending = None;
                state.reviewed = None;
                state.pending_sketch = Some((token, tx.digest().to_owned()));
                return Ok(result);
            }
            Mode::Save if approved.as_deref() != Some(tx.digest()) => return Err(STALE.into()),
            Mode::Save => {}
        }
        state.inverse = Some(tx.commit()?);
        state.redo = false;
        drop(state);
        let updated = self
            .refresh_with_helper(
                &self.root.join(&draft.path),
                Some(&draft.writer),
                Some(&draft.reader),
            )
            .map_err(|_| AFTER)?;
        let target = updated["target"].as_u64().ok_or(AFTER)?;
        Ok(
            json!({"saved":true, "file":draft.path,"history":"undo","target":target,"body_line":result["body_line"]}),
        )
    }

    pub(in crate::editor) fn sketch_line(&self, id: usize, revision: &str) -> Option<usize> {
        let target = self.target(id).ok()?;
        if !target.fields.first()?.contains('.') {
            return None;
        }
        let snapshot = Snapshot::read(&target.source).ok()?;
        if snapshot.revision() != revision {
            return None;
        }
        let bytes = snapshot.source_bytes().ok()?;
        let source = std::str::from_utf8(&bytes).ok()?;
        let (symbols, _) = adaptive::module_from_text(&target.source, source).ok()?;
        if symbols.first()?.name != target.name {
            return None;
        }
        generated(source, &symbols)
    }
}

#[cfg(test)]
mod tests;
