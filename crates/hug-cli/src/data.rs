//! Local control and display evidence. These are neither API snapshots nor
//! a permission to open a reader. Never include defaults, rows or predicates.
use super::{command, interpreter, launch, source, Symbol};
use serde_json::{json, Value};
use source::StaticField;
use std::path::Path;

fn input(f: &StaticField) -> Value {
    let mut field = json!({"name":f.name,"kind":f.control,"required":f.required});
    if f.is_selected_text() {
        field["selected_text"] = true.into();
    }
    if f.inferred_from_default {
        field["inferred_from_default"] = true.into();
    }
    if !f.choices.is_empty() && !source::hide_default(&f.name) {
        field["choices"] = json!(f.choices);
    }
    if !f.item_fields.is_empty() {
        field["items"] = f.item_fields.iter().map(input).collect();
    }
    if let Some(rule) = &f.requirement {
        field["requirement"] = json!(rule);
    } else if let Some(trigger) = &f.requires_positive {
        field["requirement"] = json!({"field":trigger,"op":"positive"});
    }
    if let Some(bounds) = &f.bounds {
        field["bounds"] = json!(bounds)["limits"].take();
    }
    if let Some(unit) = f.duration_unit {
        field["duration_unit"] = unit.into();
    }
    if f.reference {
        field["reference"] = true.into();
    }
    if let Some(validation) = f.validation.filter(|&v| v != "plain") {
        field["validation"] = validation.into();
    }
    field
}

pub fn row_type(rows: &source::DisplayRows) -> String {
    let container = if rows.page_size.is_some() {
        "hug.Page"
    } else {
        "list"
    };
    format!("{container}[{}]", rows.record)
}

fn report(s: &Symbol, named: bool) -> Value {
    let selected;
    let fields = if named {
        selected = source::selected_text(s);
        &selected.fields
    } else {
        &s.fields
    };
    let mut value = json!({"function":s.name, "line":s.line,
        "inputs":fields.iter().map(input).collect::<Vec<_>>(),
        "private_inputs_required":s.requires_private_input,
        "result":s.return_type.as_deref().filter(|&v| v!="?"),"review_warnings":s.warnings.len()});
    if let Some(rows) = s.display_rows() {
        value["display_rows"] = json!(rows);
        value["result"] = row_type(rows).into();
    } else if let Some(out) = &s.output_fields {
        value["output_fields"] = json!(out);
    }
    value
}

pub fn print_rows(s: &Symbol) {
    if let Some(rows) = s.display_rows() {
        println!(
            "  Display rows from {} before interface selection",
            row_type(rows)
        );
        for column in &rows.columns {
            let role = if rows.output_only.contains(&column.name) {
                "   output only (init=False)"
            } else {
                ""
            };
            println!("    {}   {}{}", column.name, column.kind, role);
        }
        if !rows.after.is_empty() {
            println!(
                "  Declared refresh after success of {}",
                rows.after.join(", ")
            );
        }
    }
}

pub fn print_rules(f: &StaticField, indent: &str) {
    if let Some(unit) = f.duration_unit {
        println!("{indent}Duration in {unit}");
    }
    if let Some(name) = &f.requires_positive {
        println!("{indent}Available when {name} > 0");
    }
    if let Some(rule) = &f.requirement {
        match rule.op {
            "true" => println!("{indent}Required when {} is true", rule.field),
            "equals" => println!(
                "{indent}Required when {} equals {:?}",
                rule.field,
                rule.equals.as_deref().unwrap_or_default()
            ),
            "not_before" => println!("{indent}Cannot precede {}", rule.field),
            _ => {}
        }
    }
    for child in &f.item_fields {
        println!(
            "{indent}{}[].{}   {}   {}",
            f.name,
            child.name,
            child.control.unwrap_or("unresolved"),
            child.reason
        );
        print_rules(child, "      ");
    }
}

pub fn inspect(
    symbols: &[Symbol],
    storage: &[source::StorageField],
    named: bool,
    json: bool,
) -> Result<u8, String> {
    if symbols.iter().any(|s| !s.public) {
        return Err("Choose a public function for data inspection.".into());
    }
    if json {
        let functions: Vec<_> = symbols.iter().map(|s| report(s, named)).collect();
        let mut summary = json!({"version":1,"evidence":"source","functions":functions});
        if !storage.is_empty() {
            summary["storage_fields"] = json!(storage);
        }
        println!("{summary}");
        return Ok(0);
    }
    println!("Source only. No imports or calls. Check exposure and effects separately.");
    if !storage.is_empty() {
        println!("Public storage declarations (partial). Check field support with hug check --strict FILE.py.");
        for f in storage {
            let nullable = if f.nullable { " | None" } else { "" };
            let generated = if f.init_false { "   init=False" } else { "" };
            println!(
                "  {}.{}   {}{nullable}{generated}",
                f.record, f.name, f.kind
            );
        }
    }
    if symbols.is_empty() {
        println!("No public functions found. Check __all__ and names beginning with _.");
    }
    for s in symbols {
        println!("\n{} (line {})", s.name, s.line);
        let selected;
        let fields = if named {
            selected = source::selected_text(s);
            &selected.fields
        } else {
            &s.fields
        };
        for f in fields {
            println!(
                "  {}   {}   {}",
                f.name,
                f.control.unwrap_or("unresolved"),
                f.reason
            );
            print_rules(f, "    ");
        }
        if s.requires_private_input {
            println!("  {}", source::PRIVATE_INPUT_GUIDANCE);
        }
        if s.display_rows().is_some() {
            print_rows(s);
        } else if let Some(fields) = &s.output_fields {
            println!("  Public result before interface selection");
            super::print_output_fields(fields, "");
        } else if let Some(kind) = s.return_type.as_deref().filter(|&t| t != "?") {
            println!("  Returns {kind}");
        } else {
            println!("  Result unknown from source");
        }
        if fields.iter().any(|f| f.control.is_none()) {
            println!(
                "  Check raw text eligibility with hug inspect {} or annotate unresolved fields.",
                s.name
            );
        }
        if !s.warnings.is_empty() {
            println!("  Source has warnings. Review with hug check FILE.py --strict.");
        }
    }
    Ok(0)
}

pub fn trusted(path: &Path, name: &str, json: bool) -> Result<u8, String> {
    let s = source::discover_file(
        path.parent().ok_or("Choose a Python file.")?,
        Path::new(path.file_name().ok_or("Choose a Python file.")?),
    )?
    .into_iter()
    .find(|s| s.public && s.name == name)
    .ok_or("Choose one public function declared in this file. Try hug inspect FILE.py --data.")?;
    let selected = source::selected_text(&s);
    let text: Vec<_> = selected
        .fields
        .iter()
        .filter(|f| f.is_selected_text())
        .map(|f| &f.name)
        .collect();
    let mut cmd = command(&interpreter()?, "data", path, name, s.script.as_ref())?;
    if !text.is_empty() {
        let fields: Vec<_> = s.fields.iter().map(|f| &f.name).collect();
        cmd.env(
            "HUG_INTERNAL_SELECTED_TEXT",
            json!([s.line, fields, text]).to_string(),
        );
    }
    launch(cmd, json.then(|| "--json".into()).into_iter())
}
