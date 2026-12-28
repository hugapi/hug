//! A blank canvas proposes ordinary Python with explicit storage. No Python text,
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
const AFTER: &str = "Saved the new module. Refresh the project to locate its functions.";

#[derive(Clone, Copy, Default, Deserialize, Eq, PartialEq)]
#[serde(rename_all = "snake_case")]
enum Storage {
    #[default]
    Memory,
    Sqlite,
}

#[derive(Clone, Copy, Deserialize, PartialEq)]
#[serde(rename_all = "snake_case")]
enum Unique {
    Exact,
    Folded,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Field {
    name: String,
    kind: String,
    unique: Option<Unique>,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Sketch {
    #[serde(default)]
    storage: Storage,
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
    sqlite: Option<&str>,
) -> Result<String, String> {
    if fields.is_empty() || fields.len() > 32 {
        return Err("Choose between one and 32 public input fields.".into());
    }
    let has_unique = fields.iter().any(|f| f.unique.is_some());
    if has_unique {
        if sqlite.is_none() || fields.iter().any(|f| f.unique.is_some() && f.kind != "str") {
            return Err(
                "Choose a required str field in a new SQLite collection for uniqueness.".into(),
            );
        }
        if [record, writer, reader, parameter]
            .into_iter()
            .chain(timestamp)
            .chain(fields.iter().map(|f| f.name.as_str()))
            .any(|n| matches!(n, "Annotated" | "hug"))
        {
            return Err(NAME.into());
        }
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
    if sqlite.is_some()
        && (globals.contains("hug") || timestamp.is_some() && globals.contains("UTC"))
    {
        return Err(NAME.into());
    }
    let mut source = "from dataclasses import dataclass".to_string();
    if timestamp.is_some() {
        source.push_str(", field\nfrom datetime import ");
        if sqlite.is_some() {
            source.push_str("UTC, ");
        }
        source.push_str("datetime");
    }
    if has_unique {
        source.push_str("\nfrom typing import Annotated");
    }
    if sqlite.is_some() {
        source.push_str("\n\nimport hug");
    }
    source.push_str(&format!("\n\n\n@dataclass\nclass {}:\n", record));
    let mut names = BTreeSet::new();
    for Field { name, kind, unique } in fields {
        if !identifier(name) || !names.insert(name.as_str()) {
            return Err(NAME.into());
        }
        if !matches!(kind.as_str(), "str" | "int" | "float" | "bool") {
            return Err("Choose str, int, float or bool for each input.".into());
        }
        let annotation = match unique {
            None => kind.as_str(),
            Some(Unique::Exact) => "Annotated[str, hug.Unique()]",
            Some(Unique::Folded) => "Annotated[str, hug.Unique(case_sensitive=False)]",
        };
        source.push_str(&format!("    {name}: {annotation}\n"));
    }
    if let Some(name) = timestamp {
        if !identifier(name) || names.contains(name) {
            return Err(NAME.into());
        }
        let factory = if sqlite.is_some() {
            "lambda: datetime.now(UTC)"
        } else {
            "datetime.now"
        };
        source.push_str(&format!(
            "    {name}: datetime = field(default_factory={factory}, init=False)\n"
        ));
    }
    if let Some(filename) = sqlite {
        source.push_str(&format!(
            r#"

_items = hug.store.sqlite("{filename}").collection("items", {record})


def {writer}({parameter}: {record}):
    _items.add({parameter})


def {reader}() -> list[{record}]:
    return list(_items.recent().items)


hug.refresh({reader}, after={writer})
"#
        ));
    } else {
        source.push_str(&format!(
            "\n\n_items: list[{record}] = []\n\n\ndef {writer}({parameter}: {record}):\n    raise NotImplementedError\n\n\ndef {reader}() -> list[{record}]:\n    return _items\n"));
    }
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
                unique: None,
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
        None,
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

    fn proposal(&self, root: &Path) -> Result<(Value, Option<Transaction>), String> {
        // An existing basename may describe a sketch, never a creation target.
        // Keep its source, companion, presentation and settings out of this preview.
        stub_save::module(&self.path)?;
        let attach_only = matches!(self.mode, Mode::Preview)
            && root
                .join(&self.path)
                .symlink_metadata()
                .is_ok_and(|m| m.is_file());
        let mut dependencies = vec![];
        if !attach_only {
            stub_save::check_siblings(root, &[&self.path], false, |item| dependencies.push(item))?;
        }
        // module validated a single public ASCII module stem.
        // Never accept a database path or collection name from the client.
        let database = if self.storage == Storage::Sqlite {
            let stem = self.path.strip_suffix(".py").ok_or(NAME)?;
            if stem.len() + ".sqlite3-journal".len() > 255 {
                return Err("Choose a shorter Python file name for SQLite storage.".into());
            }
            Some(format!("{stem}.sqlite3"))
        } else {
            None
        };
        let source = generate(
            &self.record,
            &self.writer,
            &self.reader,
            &self.parameter,
            &self.fields,
            self.timestamp.as_deref(),
            database.as_deref(),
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
        let has_unique = self.fields.iter().any(|field| field.unique.is_some());
        if has_unique {
            let model = hug_source::modeling::describe(path, &source)?;
            let [record] = model.records.as_slice() else {
                return Err(NAME.into());
            };
            for (field, input) in self.fields.iter().zip(&writer.fields) {
                let declared = record
                    .fields
                    .iter()
                    .find(|f| f.name == field.name)
                    .ok_or(NAME)?;
                if declared.unique.as_ref().map(|u| u.case_sensitive)
                    != field.unique.map(|policy| policy == Unique::Exact)
                    || (field.unique.is_some()
                        && (declared.kind != "str"
                            || declared.optional
                            || !input.required
                            || input.control != Some("text")))
                {
                    return Err(
                        "Cannot verify this unique text input against the generated record.".into(),
                    );
                }
            }
        }
        let line = if database.is_some() {
            if !reader
                .display_rows()
                .is_some_and(|rows| rows.after == [self.writer.as_str()])
            {
                return Err("Check the SQLite reader and its refresh connection.".into());
            }
            None
        } else {
            // Only the exact in-memory stub is provisional during preview.
            // The saved writer still requires an implementation before Run.
            let line = generated(&source, &symbols).ok_or(NAME)?;
            symbols[0].placeholder_line = None;
            Some(line)
        };
        let before = if attach_only {
            None
        } else {
            transaction::read_layout(root)?
        };
        let text = std::str::from_utf8(before.as_deref().unwrap_or_default()).map_err(|_| STALE)?;
        let layout = self.layout(&symbols, text)?;
        let ids = symbols
            .iter()
            .enumerate()
            .map(|(id, s)| (s.name.as_str(), id))
            .collect();
        let mut visual = canvas::project(&symbols, &self.path, &layout, "", ids, "", &source)?;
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
        if attach_only {
            visual["attach_only"] = json!(true);
            return Ok((json!({"visual":visual}), None));
        }
        super::canvas::storage(&mut visual, &self.path, &source);
        if let Some(line) = line {
            visual["unfinished"] = json!({"name":self.writer,"body_line":line});
        }
        let tx = Transaction::sketch(
            root,
            path,
            source.as_bytes().to_owned(),
            transaction::SketchImports {
                timestamp: self.timestamp.is_some(),
                sqlite: database.is_some(),
                typing: has_unique,
            },
            before,
            layout.into_bytes(),
            dependencies,
        )?;
        let mut review = vec![format!(
            "Create {} and save its proposed layout. No Python runs during review or save.",
            self.path
        )];
        if let Some(filename) = &database {
            review.push(format!("{} appends one record to items in {filename}. SQLite resolves this path from the working directory at launch. Run from this project folder.", self.writer));
            review.push(format!("With both tools visible, {} reads the latest 20 records at app open and after each successful {} submission. No sign-in or synchronization is configured.", self.reader, self.writer));
            if has_unique {
                for field in &self.fields {
                    let comparison = match field.unique {
                        None => continue,
                        Some(Unique::Exact) => "exact text, including case. “Bench” and “bench” are distinct",
                        Some(Unique::Folded) => "Unicode case folding and NFC normalization. “Bench” and “bench” match. The stored spelling stays unchanged",
                    };
                    review.push(format!(
                        "{} must be unique in items. Compare by {comparison}.",
                        field.name
                    ));
                }
                review.push("hug checks each marked field independently on collection writes across all rows, including archived records. Empty text counts as a value. Whitespace is significant. No existing data is migrated.".into());
            }
            review.push("Undo is available until the database is created. Studio never deletes stored records.".into());
        } else if let Some(line) = line {
            review.push(format!("{} raises NotImplementedError on line {line}. Implement the writer before running this application.", self.writer));
            review.push(format!(
                "{} returns a process-local list. Nothing persists across restarts.",
                self.reader
            ));
        }
        if self.timestamp.is_some() {
            let clock = if database.is_some() { "UTC" } else { "local" };
            review.push(format!("Creating a record reads the {clock} clock. The generated timestamp is not a form input."));
        }
        Ok((
            json!({"file":self.path,"visual":visual,"source":source,"body_line":line,"review":review}),
            Some(tx),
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
        state.pending_source = None;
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
        let Some(tx) = tx else {
            if matches!(draft.mode, Mode::Preview) {
                return Ok(result);
            }
            return Err(REVIEW.into());
        };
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
        state.membership = None;
        state.model_review = None;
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
