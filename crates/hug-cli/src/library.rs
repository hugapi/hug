//! Import-free selection. Only a reviewed function may enter a trusted worker.
use crate::{help, interpreter};
use hug_source::library::{self, Catalog, Root};
use serde_json::{json, Value};
use std::{
    env,
    path::{Path, PathBuf},
};

pub struct Selection {
    pub root: Root,
    pub target: String,
    pub function: Option<String>,
    pub catalog: Catalog,
}

impl Selection {
    pub fn kind(&self) -> &'static str {
        match self.root.kind {
            "compiled" | "standard" => "stdlib",
            other => other,
        }
    }

    pub fn verify(&self, expected: &str) -> Result<(), String> {
        let call = self
            .catalog
            .callables
            .iter()
            .find(|c| Some(&c.name) == self.function.as_ref())
            .ok_or("Choose one qualified function for review.")?;
        if library::review(
            &self.root.path,
            self.kind(),
            &self.target,
            call,
            &self.catalog,
        )? != expected
        {
            return Err(
                "The library changed. Review the selected function again before importing.".into(),
            );
        }
        Ok(())
    }

    fn describe(&self, only: bool) -> Result<Value, String> {
        let mut value = serde_json::to_value(&self.catalog).map_err(|e| e.to_string())?;
        value["version"] = json!(1);
        value["target"] = json!(self.target);
        value["kind"] = json!(self.kind());
        value["function"] = json!(self.function);
        for (entry, call) in value["callables"]
            .as_array_mut()
            .unwrap()
            .iter_mut()
            .zip(&self.catalog.callables)
        {
            if !only
                && (self.catalog.callables.len() <= 128
                    || self.function.as_ref() == Some(&call.name))
            {
                let target = format!("{}.{}", self.catalog.module, call.name);
                if let Ok(id) =
                    library::review(&self.root.path, self.kind(), &target, call, &self.catalog)
                {
                    entry["review"] = json!(id);
                }
            }
            if let Some(symbol) = call.symbol.as_deref() {
                entry["fields"] = json!(symbol.fields);
                for (item, field) in entry["fields"]
                    .as_array_mut()
                    .unwrap()
                    .iter_mut()
                    .zip(&symbol.fields)
                {
                    item["inferred_from_default"] = json!(field.inferred_from_default);
                }
                entry["suggestions"] = json!(call.suggestions);
            } else {
                entry["fields"] = json!([]);
                entry["suggestions"] = json!([]);
            }
        }
        Ok(value)
    }
}

pub(super) fn locate(root: Root, target: &str) -> Result<Selection, String> {
    let (catalog, function) = match library::browse(&root.path, target) {
        Ok(catalog) => (catalog, None),
        Err(reason) => {
            let Some((module, name)) = target.rsplit_once('.') else {
                return Err(reason);
            };
            let call = library::resolve(&root.path, target)?;
            let mut catalog = library::browse(&root.path, module)?;
            if !catalog.callables.iter().any(|entry| entry.name == name) {
                catalog.callables.push(call);
            }
            (catalog, Some(name.to_owned()))
        }
    };
    Ok(Selection {
        root,
        target: target.to_owned(),
        catalog,
        function,
    })
}

pub fn select(project: &Path, target: &str, explicit: Option<&Path>) -> Result<Selection, String> {
    select_using(project, target, explicit, locate)
}

fn focused(root: Root, target: &str) -> Result<Selection, String> {
    let catalog = library::focused(&root.path, target)?;
    let function = Some(catalog.callables[0].name.clone());
    Ok(Selection {
        root,
        target: target.to_owned(),
        function,
        catalog,
    })
}

fn select_using(
    project: &Path,
    target: &str,
    explicit: Option<&Path>,
    lookup: fn(Root, &str) -> Result<Selection, String>,
) -> Result<Selection, String> {
    if let Some(path) = explicit {
        let path = path
            .canonicalize()
            .map_err(|_| "Select an existing library directory.")?;
        if !path.is_dir() {
            return Err("Select a directory containing the module.".into());
        }
        let mut selected = Root {
            path,
            kind: "project",
        };
        if let Some(known) = interpreter()
            .ok()
            .and_then(|py| library::roots(&py).ok())
            .and_then(|roots| roots.into_iter().find(|r| r.path == selected.path))
        {
            selected = known;
        }
        return lookup(selected, target);
    }
    let mut roots = vec![Root {
        path: project.to_owned(),
        kind: "project",
    }];
    if let Ok(extra) = interpreter().and_then(|py| library::roots(&py)) {
        roots.extend(extra.into_iter().filter(|r| r.path != project));
    }
    let mut matches = roots.into_iter().filter_map(|r| lookup(r, target).ok());
    let first=matches.next().ok_or("No matching public module or callable. Check the selected interpreter or use hug library MODULE --root DIRECTORY.")?;
    if let Some(other) = matches.next() {
        return Err(format!(
            "Ambiguous library origin in {} and {}. Choose --library-root DIRECTORY for forms or --root DIRECTORY for hug library.",
            first.root.path.display(),
            other.root.path.display()
        ));
    }
    Ok(first)
}

pub fn run(mut args: impl Iterator<Item = String>) -> Result<u8, String> {
    let usage = help::command("library");
    let target = args.next().ok_or(usage)?;
    if matches!(target.as_str(), "--help" | "-h") {
        return write_output(&mut std::io::stdout().lock(), format_args!("{usage}"));
    }
    let mut root = None;
    let mut json = false;
    let mut only = false;
    let (mut inspect, mut trust, mut builtin) = (false, false, false);
    while let Some(flag) = args.next() {
        match flag.as_str() {
            "--inspect" if !inspect => inspect = true,
            "--trust-library" if !trust => trust = true,
            "--builtin" if !builtin => builtin = true,
            "--only" if !only => only = true,
            "--json" if !json => json = true,
            "--root" if root.is_none() => root = Some(PathBuf::from(args.next().ok_or(usage)?)),
            _ => return Err(usage.into()),
        }
    }
    let project = env::current_dir().map_err(|e| e.to_string())?;
    if inspect || trust || builtin {
        if !inspect || !trust || only || (builtin && root.is_some()) {
            return Err("Use hug library MODULE.FUNCTION --inspect --trust-library [--json]. This imports the library.".into());
        }
        return inspect_live(&project, &target, root.as_deref(), builtin, json);
    }
    if only && !target.contains('.') {
        return Err("Use --only with a qualified function such as calendar.isleap.".into());
    }
    let selection = select_using(
        &project,
        &target,
        root.as_deref(),
        if only { focused } else { locate },
    )?;
    let mut output = String::new();
    if json {
        let data = selection.describe(only)?;
        return write_output(&mut std::io::stdout().lock(), format_args!("{data}"));
    }
    {
        use std::fmt::Write;
        writeln!(
            output,
            "{}  ({}, {})",
            selection.catalog.module,
            selection.kind(),
            selection.root.path.display()
        )
        .unwrap();
        for m in &selection.catalog.modules {
            writeln!(output, "  {}  {}", m.name, m.kind).unwrap();
        }
        for f in &selection.catalog.callables {
            if selection
                .function
                .as_ref()
                .is_some_and(|name| name != &f.name)
            {
                continue;
            }
            writeln!(
                output,
                "  {}{}  [{} · {}]",
                f.name,
                f.signature.as_deref().unwrap_or("(unknown)"),
                f.evidence,
                f.origin
            )
            .unwrap();
            if !f.doc.is_empty() {
                writeln!(output, "    {}", f.doc.escape_debug()).unwrap();
            }
        }
    }
    for warning in selection.catalog.warnings {
        eprintln!("{warning}");
    }
    write_output(
        &mut std::io::stdout().lock(),
        format_args!("{}", output.trim_end()),
    )
}

fn write_output(
    out: &mut impl std::io::Write,
    args: std::fmt::Arguments<'_>,
) -> Result<u8, String> {
    match writeln!(out, "{args}") {
        Ok(()) => Ok(0),
        Err(e) if e.kind() == std::io::ErrorKind::BrokenPipe => Ok(0),
        Err(e) => Err(e.to_string()),
    }
}

pub fn launch(
    selected: Selection,
    desktop: bool,
    no_open: bool,
    trust: bool,
    types: &std::collections::BTreeMap<String, String>,
) -> Result<u8, String> {
    if !trust && !desktop {
        return crate::library_web::show(selected, !no_open);
    }
    let command = worker(&selected, desktop, no_open, trust, types)?;
    crate::launch(command, std::iter::empty())
}

pub(super) fn worker(
    selected: &Selection,
    desktop: bool,
    no_open: bool,
    trust: bool,
    types: &std::collections::BTreeMap<String, String>,
) -> Result<std::process::Command, String> {
    let mode = if !trust {
        "library-browser"
    } else if desktop {
        "library-desktop"
    } else {
        "library-web"
    };
    let mut command = crate::command(
        &interpreter()?,
        mode,
        &selected.root.path,
        &selected.target,
        None,
    )?;
    if !trust {
        command.env(
            "HUG_INTERNAL_CLI",
            env::current_exe().map_err(|e| e.to_string())?,
        );
        command.arg(selected.kind());
    } else {
        let member = selected
            .function
            .as_ref()
            .ok_or("Choose one qualified function before using --trust-library.")?;
        let call = selected
            .catalog
            .callables
            .iter()
            .find(|c| &c.name == member)
            .ok_or("The selected function is no longer available.")?;
        if call
            .symbol
            .as_ref()
            .is_some_and(|s| s.requires_private_input || !s.authored_surfaces.is_empty())
        {
            return Err(
                "Use the application's own registered interfaces for this function.".into(),
            );
        }
        let config = json!({"types":types,"origin":call.origin,"kind":selected.kind()});
        command.env("HUG_INTERNAL_LIBRARY", config.to_string());
        if no_open {
            command.arg("--no-open");
        }
    }
    Ok(command)
}
fn builtin_name(target: &str) -> Result<(), String> {
    if target != "math.sqrt" {
        return Err("Built-in selection currently supports only math.sqrt. Use file-backed discovery for other modules.".into());
    }
    Ok(())
}

pub fn builtin(
    target: &str,
    desktop: bool,
    no_open: bool,
    types: &std::collections::BTreeMap<String, String>,
) -> Result<u8, String> {
    builtin_name(target)?;
    let mode = if desktop {
        "library-desktop"
    } else {
        "library-web"
    };
    let mut command = crate::command(&interpreter()?, mode, Path::new("."), target, None)?;
    command.env(
        "HUG_INTERNAL_LIBRARY",
        json!({"kind":"builtin","origin":target,"types":types}).to_string(),
    );
    if no_open {
        command.arg("--no-open");
    }
    crate::launch(command, std::iter::empty())
}

fn inspect_live(
    project: &Path,
    target: &str,
    root: Option<&Path>,
    builtin: bool,
    json: bool,
) -> Result<u8, String> {
    use std::process::Stdio;
    let selection;
    let (path, kind, origin) = if builtin {
        builtin_name(target)?;
        (Path::new("."), "builtin", target)
    } else {
        selection = select_using(project, target, root, focused)?;
        let call = &selection.catalog.callables[0];
        if call.symbol.as_ref().is_some_and(|s| {
            s.requires_private_input
                || !s.authored_surfaces.is_empty()
                || s.fields.iter().any(|f| hug_source::hide_default(&f.name))
        }) {
            return Err(
                "Choose a public function without registration or sensitive inputs.".into(),
            );
        }
        (
            selection.root.path.as_path(),
            selection.kind(),
            call.origin.as_str(),
        )
    };
    let result = crate::command(&interpreter()?, "library-inspect", path, target, None)?
        .env(
            "HUG_INTERNAL_LIBRARY",
            json!({"kind":kind,"origin":origin}).to_string(),
        )
        .stdin(Stdio::null())
        .stderr(Stdio::null())
        .output()
        .map_err(|_| "Cannot start the trusted interpreter. Check HUG_PYTHON.")?;
    let unavailable="Cannot inspect this function. Check the selected interpreter, origin, registrations and live signature.";
    let data = serde_json::from_slice::<Value>(&result.stdout)
        .ok()
        .filter(|v| {
            result.status.success()
                && v["version"] == 1
                && v["status"] == "inspected"
                && v["target"] == target
                && v["origin"] == origin
                && v["kind"] == kind
        })
        .ok_or(unavailable)?;
    let fields = data["fields"].as_array().ok_or(unavailable)?;
    let mut out = std::io::stdout().lock();
    if json {
        return write_output(&mut out, format_args!("{data}"));
    }
    let mut lines = vec![format!("{target}  ({kind}, {origin})")];
    for f in fields {
        let name = f["name"].as_str().ok_or(unavailable)?;
        let ty = f["annotation"].as_str().unwrap_or("unknown");
        let binding = f["binding"].as_str().ok_or(unavailable)?;
        let required = if f["required"] == true {
            "required"
        } else {
            "optional"
        };
        lines.push(format!("  {name} · {ty} · {binding} · {required}"));
    }
    write_output(&mut out, format_args!("{}", lines.join("\n")))
}
