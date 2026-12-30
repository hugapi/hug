//! Keep claims separate until a literal include or mount selects them.
//! Imported groups provide evidence of registration, never a complete plan.
use super::{route, Checks, Expr, ExprCall, Ranged, StmtFunctionDef, TextRange};
use std::collections::BTreeMap;

#[derive(Default)]
pub(super) struct Group<'a> {
    prefix: Option<&'a str>,
    name: Option<&'a str>,
    routes: BTreeMap<(&'static str, String), (&'a str, TextRange)>,
    patterns: BTreeMap<(String, &'a str), TextRange>,
    mounts: BTreeMap<String, TextRange>,
    commands: BTreeMap<String, TextRange>,
}

fn literal(expr: &Expr) -> Option<&str> {
    match expr {
        Expr::StringLiteral(s) => Some(s.value.to_str()),
        _ => None,
    }
}

fn name(expr: Option<&Expr>) -> Option<&str> {
    match expr {
        None | Some(Expr::NoneLiteral(_)) => Some(""),
        Some(value) => literal(value),
    }
}

fn nested(prefix: &str, command: &str) -> String {
    if prefix.is_empty() {
        command.to_owned()
    } else if command.is_empty() {
        prefix.to_owned()
    } else {
        format!("{prefix} {command}")
    }
}

fn path(prefix: &str, label: &str) -> String {
    if !prefix.is_empty() && label == "/" {
        prefix.to_owned()
    } else {
        format!("{prefix}{label}")
    }
}

impl<'a> Checks<'a> {
    pub(super) fn unresolved_group(&mut self, range: TextRange) {
        self.report(
            "HUG-GROUP-001",
            "unresolved",
            range,
            None,
            "Cannot verify all group declarations and final paths from this source.",
            "Review the selected group, then run hug check --runtime on the trusted entry module.",
        );
    }

    fn prefix(&mut self, call: &'a ExprCall) -> Option<&'a str> {
        let Some(option) = call.arguments.find_keyword("prefix") else {
            return Some("");
        };
        let Some(prefix) = literal(&option.value) else {
            self.unresolved_group(option.range());
            return None;
        };
        if !prefix.is_empty() && (prefix.ends_with('/') || route::parameters(prefix).is_err()) {
            self.report(
                "HUG-ROUTE-003",
                "error",
                option.range(),
                None,
                "Invalid group prefix.",
                "Use a local prefix such as /items without a trailing slash.",
            );
            return None;
        }
        Some(prefix)
    }

    pub(super) fn group(&mut self, owner: &'a str, call: &'a ExprCall) {
        let prefix = self.prefix(call);
        self.groups.insert(
            owner,
            Group {
                prefix,
                name: name(call.arguments.find_argument_value("name", 0)),
                ..Group::default()
            },
        );
    }

    pub(super) fn command(
        &mut self,
        owner: &'a str,
        call: &'a ExprCall,
        range: TextRange,
        target: Option<&StmtFunctionDef>,
    ) {
        let label = match call.arguments.find_argument_value("name", 0) {
            None | Some(Expr::NoneLiteral(_)) => target.map(|f| f.name.as_str()),
            Some(value) => literal(value),
        };
        if let Some(label) = label {
            self.claim_command(owner, label, range);
        }
        let Some(option) = call.arguments.find_keyword("aliases") else {
            return;
        };
        let values = match &option.value {
            Expr::List(l) => &l.elts,
            Expr::Tuple(t) => &t.elts,
            _ => return,
        };
        for alias in values {
            if let Some(label) = literal(alias) {
                self.claim_command(owner, label, alias.range());
            }
        }
    }

    pub(super) fn claim_command(&mut self, owner: &'a str, label: &str, range: TextRange) {
        let group = self.groups.get_mut(owner).unwrap();
        let prefix = group.name.unwrap_or_default();
        if prefix.len() + label.len() > self.remaining_bytes {
            return self.unresolved_group(range);
        }
        self.remaining_bytes -= prefix.len() + label.len();
        let label = nested(prefix, label);
        let ancestor = label
            .match_indices(' ')
            .find_map(|(i, _)| group.commands.get(&label[..i]));
        let prefix = format!("{label} ");
        let descendant = group
            .commands
            .range(prefix.clone()..)
            .next()
            .filter(|(name, _)| name.starts_with(&prefix))
            .map(|(_, span)| span);
        if let Some(first) = group
            .commands
            .get(&label)
            .or(ancestor)
            .or(descendant)
            .copied()
        {
            self.report(
                "HUG-CLI-001",
                "error",
                range,
                Some(first),
                "This command or alias conflicts with another command.",
                "Use distinct command paths and aliases.",
            );
        } else {
            group.commands.insert(label, range);
        }
    }

    pub(super) fn compose(&mut self, owner: &'a str, call: &'a ExprCall) {
        let range = call.range();
        let Some(Expr::Name(child)) = call.arguments.find_argument_value("group", 0) else {
            return self.unresolved_group(range);
        };
        let child = child.id.as_str();
        if owner == child {
            self.report(
                "HUG-GROUP-002",
                "error",
                range,
                None,
                "A group cannot include itself.",
                "Include a separate group.",
            );
            return;
        }
        if call.arguments.keywords.iter().any(|k| k.arg.is_none()) {
            return self.unresolved_group(range);
        }
        let selected = |key| match call.arguments.find_keyword(key).map(|k| &k.value) {
            None => Some(true),
            Some(Expr::BooleanLiteral(b)) => Some(b.value),
            _ => None,
        };
        let (Some(http), Some(cli)) = (selected("http"), selected("cli")) else {
            return self.unresolved_group(range);
        };
        let prefix = self.prefix(call);
        let name = name(call.arguments.find_keyword("name").map(|k| &k.value));
        let Some(group) = self.groups.get(child) else {
            return self.unresolved_group(range);
        };
        // Repeated nested includes can expand exponentially in a small file.
        let count =
            usize::from(http) * group.routes.len() + usize::from(cli) * group.commands.len();
        if count > self.remaining_claims
            || http && (group.prefix.is_none() || prefix.is_none())
            || cli && (group.name.is_none() || name.is_none())
        {
            return self.unresolved_group(range);
        }
        self.remaining_claims -= count;
        // Clone the bounded keys before updating the destination. Apply each
        // include prefix individually so it cannot multiply a large literal.
        let routes = if http {
            group
                .routes
                .iter()
                .map(|(key, (kind, _))| (key.clone(), *kind))
                .collect::<Vec<_>>()
        } else {
            vec![]
        };
        let commands = if cli {
            group.commands.keys().cloned().collect::<Vec<_>>()
        } else {
            vec![]
        };
        for ((method, label), kind) in routes {
            self.claim_route(
                owner,
                &path(prefix.unwrap(), &label),
                range,
                &[method],
                false,
                kind,
            );
        }
        for label in commands {
            self.claim_command(owner, &nested(name.unwrap(), &label), range);
        }
    }

    pub(super) fn claim_route(
        &mut self,
        owner: &'a str,
        label: &str,
        range: TextRange,
        methods: &[&'static str],
        mount: bool,
        kind: &'a str,
    ) {
        let group = self.groups.get_mut(owner).unwrap();
        let prefix = group.prefix.unwrap_or_default();
        if prefix.len() + label.len() > self.remaining_bytes {
            return self.unresolved_group(range);
        }
        self.remaining_bytes -= prefix.len() + label.len();
        let full = path(prefix, label);
        let label = full.as_str();
        let Ok(names) = route::parameters(label) else {
            self.report(
                "HUG-ROUTE-003",
                "error",
                range,
                None,
                "Invalid composed path.",
                "Use distinct parameter names across the prefix and route.",
            );
            return;
        };
        let dynamic = !names.is_empty();
        // Literal-only applications keep their exact method lookup. Scan all
        // claims only for a new pattern or mount, in either declaration order.
        let conflict = group
            .mounts
            .iter()
            .find(|(prefix, _)| {
                route::touches_mount(label, prefix)
                    || (mount && route::touches_mount(prefix, label))
            })
            .map(|(_, range)| *range)
            .or_else(|| {
                if dynamic || mount {
                    group
                        .routes
                        .iter()
                        .find(|((_, other), (other_kind, _))| {
                            if mount {
                                route::touches_mount(other, label)
                            } else {
                                other != label && route::conflicts(label, kind, other, other_kind)
                            }
                        })
                        .map(|(_, (_, range))| *range)
                } else {
                    group
                        .patterns
                        .iter()
                        .find(|((pattern, other_kind), _)| {
                            route::conflicts(label, kind, pattern, other_kind)
                        })
                        .map(|(_, range)| *range)
                }
            });
        if let Some(first) = conflict {
            self.report(
                "HUG-ROUTE-001",
                "error",
                range,
                Some(first),
                "This address overlaps an existing route or asset prefix, even across methods.",
                "Use disjoint paths or an identical route spelling for distinct methods.",
            );
            return;
        }
        if mount {
            group.mounts.insert(label.to_owned(), range);
        } else if dynamic {
            group
                .patterns
                .entry((label.to_owned(), kind))
                .or_insert(range);
        }
        for method in methods {
            let group = self.groups.get_mut(owner).unwrap();
            let key = (*method, label.to_owned());
            if let Some((_, first)) = group.routes.get(&key).copied() {
                self.report(
                    "HUG-ROUTE-001",
                    "error",
                    range,
                    Some(first),
                    format!("{method} {:?} is already declared.", key.1),
                    "Give the handlers distinct routes or remove the duplicate.",
                );
            } else {
                group.routes.insert(key, (kind, range));
            }
        }
    }
}
