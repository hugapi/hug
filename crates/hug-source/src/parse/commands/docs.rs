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

    pub(super) fn rich_script(&mut self) -> Result<()> {
        if self.markup == Some("markdown") {
            return Err("Use hug.run for a command declaring Markdown help.".into());
        }
        self.markup = Some("rich");
        Ok(())
    }

    fn attach(&self, report: &mut Value) {
        report["help"] = json!(self.help);
        report["epilog"] = json!(self.epilog);
        report["markup"] = json!(self.markup.unwrap_or("plain"));
        report["hidden"] = json!(self.hidden);
    }

    pub(super) fn describe(mut self, report: &mut Value) -> Result<()> {
        let fields = report["parameters"].as_array_mut().unwrap();
        self.help = self
            .help
            .split('\x0c')
            .next()
            .unwrap()
            .trim_end()
            .to_owned();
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
    let names = Names::module_bindings(body);
    let mut shortcuts = body
        .iter()
        .filter_map(surfaces::outer)
        .filter(|call| surfaces::receiver(call) == Some(("hug", "run_if_main")));
    let (call, target, rich) = if let Some(call) = shortcuts.next() {
        if shortcuts.next().is_some() || guards.next().is_some() {
            return Err("Select one script entry point.".into());
        }
        let [module, target] = call.arguments.args.as_ref() else {
            return Err("Pass __name__ and one command to hug.run_if_main.".into());
        };
        if name(module) != Some("__name__")
            || !names.unbound("__name__")
            || !call.arguments.keywords.is_empty()
            || !matches!(body.last(), Some(Stmt::Expr(s)) if s.value.start() == call.start())
        {
            return Err("End the module with hug.run_if_main(__name__, command).".into());
        }
        (call, target, false)
    } else {
        let guard = guards.next().ok_or(NO_APP)?;
        if guards.next().is_some() || !guard.elif_else_clauses.is_empty() || guard.body.len() != 1 {
            return Err("Select one hug.run or hug.run_rich call under __main__.".into());
        }
        let Stmt::Expr(stmt) = &guard.body[0] else {
            return Err(NO_APP.into());
        };
        let call = stmt.value.as_call_expr().ok_or(NO_APP)?;
        let rich = match surfaces::receiver(call) {
            Some(("hug", "run")) => false,
            Some(("hug", "run_rich")) => true,
            _ => return Err(NO_APP.into()),
        };
        if call.arguments.args.len() != 1 || !call.arguments.keywords.is_empty() {
            return Err(
                "Pass one command to hug.run or hug.run_rich without dynamic settings.".into(),
            );
        }
        (call, &call.arguments.args[0], rich)
    };
    let key = name(target).ok_or(NO_APP)?;
    if !names.unique(key) {
        return Err(format!("Ambiguous command binding {key}."));
    }
    let local = body
        .iter()
        .any(|s| matches!(s, Stmt::FunctionDef(f) if f.name.as_str() == key));
    let registration = if rich {
        if !local {
            return Err("Use hug.run_rich with a local function.".into());
        }
        Registration::RichScript
    } else if local {
        Registration::Script
    } else {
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
