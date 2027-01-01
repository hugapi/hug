//! Additional presentation metadata for command documentation only.
use super::{name, surfaces, text, Group, Names, Registration, Result, Selection};
use ruff_python_ast::{CmpOp, Expr, ExprCall, Stmt};
use ruff_text_size::Ranged;
use serde_json::{json, Value};
use std::collections::BTreeMap;

pub(super) const NO_APP: &str =
    "No Hug CLI application found. Declare a hug.CLI() or run a decorated command under __main__.";

#[derive(Default)]
pub(super) struct Prose {
    help: String,
    epilog: String,
    markup: Option<&'static str>,
    hidden: bool,
}

impl Prose {
    pub(super) fn command(&self, doc: &str) -> Self {
        Self {
            help: clean(doc.split('\x0c').next().unwrap()),
            markup: self.markup,
            hidden: self.hidden,
            ..Self::default()
        }
    }

    pub(super) fn read(&mut self, call: &ExprCall, help: &str) -> Result<()> {
        let setting = |key| call.arguments.find_keyword(key).map(|kw| &kw.value);
        let literal = |key| {
            setting(key)
                .filter(|value| !matches!(value, Expr::NoneLiteral(_)))
                .map(text)
                .transpose()
        };
        if let Some(value) = literal(help)? {
            self.help = value.to_owned();
        }
        if let Some(value) = literal("epilog")? {
            self.epilog = value.to_owned();
        }
        if let Some(value) = literal("markup")? {
            self.markup = Some(match value {
                "rich" => "rich",
                "markdown" => "markdown",
                _ => return Err("Use markup='rich', 'markdown' or None.".into()),
            });
        }
        if let Some(expr) = setting("hidden") {
            let Expr::BooleanLiteral(flag) = expr else {
                return Err("Use a literal boolean hidden setting.".into());
            };
            self.hidden |= flag.value;
        }
        Ok(())
    }

    pub(super) fn script_markup(&mut self, markup: &'static str) -> Result<()> {
        if let Some(declared) = self.markup {
            if declared != markup {
                let label = if declared == "markdown" {
                    "Markdown"
                } else {
                    "Rich"
                };
                return Err(format!(
                    "Use a matching markup setting or omit markup= for a command declaring {label} help."
                ));
            }
        }
        self.markup = Some(markup);
        Ok(())
    }

    fn attach(&self, report: &mut Value) {
        report["help"] = json!(self.help);
        report["epilog"] = json!(self.epilog);
        report["markup"] = json!(self.markup.unwrap_or("plain"));
        report["hidden"] = json!(self.hidden);
    }

    pub(super) fn describe(mut self, report: &mut Value) -> Result<()> {
        self.help = self
            .help
            .split('\x0c')
            .next()
            .unwrap()
            .trim_end()
            .to_owned();
        if let Some((body, result)) = self.help.split_once("\nReturns:\n") {
            if let Some(text) =
                super::super::prose::clean(result).filter(|_| result.trim().lines().count() == 1)
            {
                if report.get("return_description").is_none() {
                    report["return_description"] = json!(text);
                }
                self.help = body.trim_end().to_owned();
            }
        }
        let fields = report["parameters"].as_array_mut().unwrap();
        let mut lines = self.help.lines();
        let description = lines
            .by_ref()
            .take_while(|line| *line != "Args:")
            .collect::<Vec<_>>();
        let mut descriptions = BTreeMap::new();
        for line in lines {
            let Some((key, value)) = line.trim().split_once(": ") else {
                return Err("Use one parameter description per line in Args:.".into());
            };
            if !fields.iter().any(|field| field["name"] == key)
                || value.trim().is_empty()
                || descriptions.insert(key, value.trim()).is_some()
            {
                return Err("Use one description per public parameter in Args:.".into());
            }
        }
        for field in fields {
            if field.get("hidden").is_some_and(|v| !v.is_boolean()) {
                return Err("Use a literal boolean hidden setting.".into());
            }
            if let Some(help) = descriptions.get(field["name"].as_str().unwrap()) {
                if field.get("help").is_none() {
                    field["help"] = json!(help);
                }
            }
        }
        self.help = description.join("\n").trim_end().to_owned();
        self.attach(report);
        Ok(())
    }
}

// Match the common Python docstring convention: the opening line may be
// flush left, the remaining lines share the function body's indentation.
fn clean(doc: &str) -> String {
    let mut lines = doc.lines();
    let first = lines.next().unwrap_or_default().trim_start();
    let indent = lines
        .clone()
        .filter(|line| !line.trim().is_empty())
        .map(|line| line.len() - line.trim_start_matches([' ', '\t']).len())
        .min()
        .unwrap_or(0);
    std::iter::once(first)
        .chain(lines.map(|line| line.get(indent..).unwrap_or_default()))
        .collect::<Vec<_>>()
        .join("\n")
        .trim()
        .to_owned()
}

pub(super) fn groups(groups: &mut BTreeMap<String, Prose>) -> Vec<Value> {
    groups.entry(String::new()).or_default();
    let mut reports = Vec::new();
    for path in groups.keys().cloned().collect::<Vec<_>>() {
        if !path.is_empty() {
            let parent = path.rsplit_once(' ').map_or("", |(parent, _)| parent);
            if let Some(group) = groups.get(parent) {
                let (markup, hidden) = (group.markup, group.hidden);
                let child = groups.get_mut(&path).unwrap();
                child.markup = child.markup.or(markup);
                child.hidden |= hidden;
            }
        }
        let mut report = json!({"name":path});
        groups[&path].attach(&mut report);
        reports.push(report);
    }
    reports
}

fn valid_public_identifier(item: &str) -> bool {
    let mut chars = item.chars();
    let Some(first) = chars.next() else {
        return false;
    };
    if first == '_' || !first.is_alphabetic() {
        return false;
    }
    chars.all(|c| c.is_alphanumeric() || c == '_')
}

fn public_choice_list(expr: &Expr) -> Result<Vec<String>> {
    let mut names = Vec::new();
    match expr {
        Expr::NoneLiteral(_) => return Ok(names),
        Expr::StringLiteral(s) => {
            let parts: Vec<String> = s
                .value
                .to_str()
                .split_whitespace()
                .map(str::to_owned)
                .collect();
            if parts.is_empty() {
                return Err("Supply explicit public choice parameter names.".into());
            }
            names = parts;
        }
        Expr::List(seq) => {
            if seq.elts.is_empty() {
                return Err("Supply explicit public choice parameter names.".into());
            }
            for item in &seq.elts {
                names.push(text(item)?.to_owned());
            }
        }
        Expr::Tuple(seq) => {
            if seq.elts.is_empty() {
                return Err("Supply explicit public choice parameter names.".into());
            }
            for item in &seq.elts {
                names.push(text(item)?.to_owned());
            }
        }
        _ => return Err("Use a literal string or sequence of names for public_choices.".into()),
    }
    let mut seen = std::collections::BTreeSet::new();
    for item in &names {
        if !valid_public_identifier(item) {
            return Err("Use public Python parameter names for public_choices.".into());
        }
        if !seen.insert(item.as_str()) {
            return Err("Name each public choice parameter once.".into());
        }
    }
    Ok(names)
}

pub(super) fn check_group_runs(body: &[Stmt], groups: &BTreeMap<&str, Group>) -> Result<()> {
    if surfaces::hug_import(body, &mut None, false).is_none() {
        return Ok(());
    }
    for stmt in body {
        let Stmt::If(guard) = stmt else { continue };
        let Expr::Compare(test) = guard.test.as_ref() else {
            continue;
        };
        if name(&test.operands[0]) != Some("__name__")
            || test.ops.as_ref() != [CmpOp::Eq]
            || text(&test.operands[1]) != Ok("__main__")
        {
            continue;
        }
        for inner in &guard.body {
            let Stmt::Expr(expr_stmt) = inner else {
                continue;
            };
            let Some(call) = expr_stmt.value.as_call_expr() else {
                continue;
            };
            if surfaces::receiver(call) != Some(("hug", "run")) {
                continue;
            }
            let Some(target) = call.arguments.args.first().and_then(name) else {
                continue;
            };
            if !groups.contains_key(target) {
                continue;
            }
            for kw in &call.arguments.keywords {
                let key = kw
                    .arg
                    .as_deref()
                    .ok_or("Pass literal settings to hug.run.")?;
                match key {
                    "argv" => match &kw.value {
                        Expr::NoneLiteral(_) => {}
                        Expr::List(seq) => {
                            for item in &seq.elts {
                                text(item)?;
                            }
                        }
                        Expr::Tuple(seq) => {
                            for item in &seq.elts {
                                text(item)?;
                            }
                        }
                        _ => return Err("Use a literal sequence of strings for argv.".into()),
                    },
                    "markup" | "positional_collections" | "public_choices" => {
                        let unset = matches!(kw.value, Expr::NoneLiteral(_))
                            || (key == "positional_collections"
                                && matches!(
                                    kw.value,
                                    Expr::BooleanLiteral(ref b) if !b.value
                                ));
                        if !unset {
                            return Err(format!(
                                "{key}= on hug.run applies only to a standalone function."
                            ));
                        }
                    }
                    _ => {
                        return Err(
                            "Pass one command to hug.run with supported literal settings.".into(),
                        )
                    }
                }
            }
        }
    }
    Ok(())
}

// Only a direct, unambiguous guarded run selects a standalone command.
// A CLI containing one command is still a group.
pub(super) fn guarded_command(body: &[Stmt]) -> Result<Group> {
    surfaces::hug_import(body, &mut None, false).ok_or(NO_APP)?;
    let mut guards = body.iter().filter_map(|stmt| {
        let Stmt::If(guard) = stmt else { return None };
        let Expr::Compare(test) = guard.test.as_ref() else {
            return None;
        };
        (name(&test.operands[0]) == Some("__name__")
            && test.ops.as_ref() == [CmpOp::Eq]
            && text(&test.operands[1]) == Ok("__main__"))
        .then_some(guard)
    });
    let guard = guards.next().ok_or(NO_APP)?;
    if guards.next().is_some() || !guard.elif_else_clauses.is_empty() || guard.body.len() != 1 {
        return Err("Select one hug.run call under __main__.".into());
    }
    let Stmt::Expr(stmt) = &guard.body[0] else {
        return Err(NO_APP.into());
    };
    let call = stmt.value.as_call_expr().ok_or(NO_APP)?;
    if surfaces::receiver(call) != Some(("hug", "run")) {
        return Err(NO_APP.into());
    }
    if call.arguments.args.len() != 1 {
        return Err("Pass one command to hug.run with optional literal settings.".into());
    }
    let mut markup = None;
    let mut positional_collections = false;
    let mut public_choices = Vec::new();
    for kw in &call.arguments.keywords {
        let key = kw
            .arg
            .as_deref()
            .ok_or("Pass literal settings to hug.run.")?;
        match key {
            "markup" => match &kw.value {
                Expr::NoneLiteral(_) => {}
                expr => {
                    markup = Some(match text(expr)? {
                        "rich" => "rich",
                        "markdown" => "markdown",
                        _ => return Err("Use markup='rich', 'markdown' or None.".into()),
                    });
                }
            },
            "positional_collections" => {
                let Expr::BooleanLiteral(flag) = &kw.value else {
                    return Err("Use a literal boolean positional_collections setting.".into());
                };
                positional_collections = flag.value;
            }
            "public_choices" => {
                public_choices = public_choice_list(&kw.value)?;
            }
            "argv" => match &kw.value {
                Expr::NoneLiteral(_) => {}
                Expr::List(seq) => {
                    for item in &seq.elts {
                        text(item)?;
                    }
                }
                Expr::Tuple(seq) => {
                    for item in &seq.elts {
                        text(item)?;
                    }
                }
                _ => return Err("Use a literal sequence of strings for argv.".into()),
            },
            _ => return Err("Pass one command to hug.run with supported literal settings.".into()),
        }
    }
    let key = name(&call.arguments.args[0]).ok_or(NO_APP)?;
    if !Names::module_bindings(body).unique(key) {
        return Err(format!("Ambiguous command binding {key}."));
    }
    let script_only = markup.is_some() || positional_collections || !public_choices.is_empty();
    let registration = if body
        .iter()
        .any(|s| matches!(s, Stmt::FunctionDef(f) if f.name.as_str() == key))
    {
        Registration::Script {
            markup,
            positional_collections,
            public_choices,
        }
    } else if script_only {
        return Err("Use hug.run standalone settings with a local function.".into());
    } else {
        // Imported commands still need an explicit CLI declaration.
        Registration::Include
    };
    Ok(Group {
        standalone: true,
        commands: vec![Selection {
            start: call.start(),
            key: key.to_owned(),
            registration,
            policy: None,
            prefix: String::new(),
        }],
        ..Group::default()
    })
}
