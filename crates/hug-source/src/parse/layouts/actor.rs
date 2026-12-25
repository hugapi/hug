use super::{literal, project, span, ByteSpan, LayoutNode, PageLayout, Scope};
use ruff_python_ast::{helpers::any_over_body, Expr, ExprCall, Stmt, StmtFunctionDef};
use ruff_text_size::Ranged;
use serde::Serialize;
use std::{
    collections::{BTreeMap, BTreeSet},
    path::Path,
};

/// Check declaration shape only. The caller must also establish binding
/// identity and review any authorization decisions inside the provider.
pub fn actor_provider(function: &StmtFunctionDef) -> bool {
    provider_shape(function, false)
}

fn provider_shape(function: &StmtFunctionDef, allow_unannotated: bool) -> bool {
    let params = &function.parameters;
    !function.is_async
        && function.type_params.is_none()
        && function.decorator_list.is_empty()
        && params.len() == 1
        && params.args.len() == 1
        && params.args[0].name().as_str() == "request"
        && params.args[0].default.is_none()
        && ((allow_unannotated && function.returns.is_none())
            || matches!(function.returns.as_deref(), Some(Expr::Name(n)) if n.id=="str"))
        && !generator(function)
}

fn generator(function: &StmtFunctionDef) -> bool {
    any_over_body(&function.body, |e| {
        matches!(e, Expr::Yield(_) | Expr::YieldFrom(_))
    })
}

#[derive(Clone, Debug, Serialize)]
pub struct ActorPageLayout {
    pub layout: PageLayout,
    pub actor: ActorReference,
}

#[derive(Clone, Debug, Serialize)]
pub struct ActorReference {
    pub name: String,
    /// Workspace-relative source of the provider definition.
    pub path: String,
    /// Identifier in the page's decorator in the current draft.
    pub reference: ByteSpan,
    /// Identifier after def in the provider source.
    pub definition: ByteSpan,
}

/// Only complete literal pages declaring an explicitly resolved _actor.
/// Absence means unknown, never public. No imports or filesystem lookups.
pub fn pages_with_actor_in_workspace(
    path: &Path,
    text: &str,
    files: &BTreeMap<String, String>,
) -> Result<Vec<ActorPageLayout>, String> {
    inspect(path, text, files, None)
}

impl ActorPageLayout {
    /// Check one existing declaration before a whole-page edit. Handwritten
    /// pages may spell out path= and omit the provider return annotation.
    /// Keep generation and control rewiring on the stricter workspace API.
    pub fn existing(
        path: &Path,
        text: &str,
        files: &BTreeMap<String, String>,
        page: &str,
    ) -> Result<Option<Self>, String> {
        Ok(inspect(path, text, files, Some(page.into()))?.pop())
    }
}

fn inspect(
    path: &Path,
    text: &str,
    files: &BTreeMap<String, String>,
    existing: Option<String>,
) -> Result<Vec<ActorPageLayout>, String> {
    let Some(name) = path.to_str() else {
        return Ok(Vec::new());
    };
    if name.contains([':', '\\']) || name.split('/').any(|p| matches!(p, "" | "." | "..")) {
        return Err("Use a workspace-relative path for provider references.".into());
    }
    let mut catalog = Catalog {
        existing,
        ..Default::default()
    };
    project(path, text, files, Some(&mut catalog))?;
    catalog.pages.sort_by_key(|page| page.layout.line);
    Ok(catalog.pages)
}

/// Keep only declaration facts from the same pass that supplied field names.
/// No sibling AST or provider body crosses the source boundary.
#[derive(Default)]
pub(super) struct Catalog {
    existing: Option<String>,
    pub(super) pages: Vec<ActorPageLayout>,
    readers: BTreeSet<String>,
    providers: BTreeMap<String, (String, ByteSpan)>,
    actions: BTreeSet<String>,
}

impl Catalog {
    pub(super) fn record(&mut self, path: &str, function: &StmtFunctionDef) {
        let params = &function.parameters;
        if function.type_params.is_some()
            || !function.decorator_list.is_empty()
            || params.vararg.is_some()
            || params.kwarg.is_some()
            || generator(function)
        {
            return;
        }
        let name = function.name.as_str();
        if provider_shape(function, self.existing.is_some()) {
            self.providers
                .insert(name.into(), (path.into(), span(&function.name)));
        }
        let mut seen = BTreeSet::new();
        for p in params.iter() {
            let id = p.name().as_str();
            if !seen.insert(id) || (id.starts_with('_') && id != "_actor") {
                return;
            }
        }
        if let Some(actor) = params.find("_actor") {
            if actor.default().is_some()
                || params.posonlyargs.iter().any(|p| p.name() == "_actor")
                || actor
                    .annotation()
                    .is_some_and(|t| !matches!(t, Expr::Name(n) if n.id=="str"))
            {
                return;
            }
        }
        // Match reader signature.bind(**inputs) in _pages.py. Hug supplies
        // cursor and limit only as a pair. Other public inputs need defaults.
        let paged = params.includes("cursor") && params.includes("limit");
        if params.iter().all(|p| {
            let id = p.name().as_str();
            if paged && matches!(id, "cursor" | "limit") {
                !params.posonlyargs.iter().any(|p| p.name().as_str() == id)
            } else {
                id == "_actor" || p.default().is_some()
            }
        }) {
            self.readers.insert(name.into());
        }
        self.actions.insert(name.into());
    }

    fn resolved(&self, node: &LayoutNode, actor: &str) -> bool {
        match node.kind.as_str() {
            "opaque" => false,
            "table" => node
                .target
                .as_deref()
                .is_some_and(|t| t != actor && self.readers.contains(t)),
            "form" => node
                .target
                .as_deref()
                .is_some_and(|t| t != actor && self.actions.contains(t)),
            _ => node
                .children
                .iter()
                .all(|child| self.resolved(child, actor)),
        }
    }

    pub(super) fn guarded(
        &self,
        mut layout: PageLayout,
        scope: &mut Scope<'_>,
        function: &StmtFunctionDef,
        call: &ExprCall,
        body: &[Stmt],
    ) -> Option<ActorPageLayout> {
        layout.route_span?;
        let args = &call.arguments;
        let params = &function.parameters;
        if self
            .existing
            .as_ref()
            .is_some_and(|name| name != &layout.name)
            || (self.existing.is_none() && args.args.len() != 1)
            || args.args.len() + args.keywords.len() != 2 + usize::from(layout.title.is_some())
            || function.is_async
            || function.returns.is_some()
            || params.len() != 1
            || params.kwonlyargs.len() != 1
            || params.kwonlyargs[0].name() != "_actor"
            || params.kwonlyargs[0].default.is_some()
            || params.kwonlyargs[0].annotation().is_some()
        {
            return None;
        }
        let Expr::Dict(mapping) = &args.find_keyword("provide")?.value else {
            return None;
        };
        let [pair] = mapping.items.as_slice() else {
            return None;
        };
        let Expr::Name(provider) = &pair.value else {
            return None;
        };
        let name = provider.id.as_str();
        if literal(pair.key.as_ref()?)? != "_actor" || !scope.names.unique(name) {
            return None;
        }
        let (path, definition) = self.providers.get(name)?;
        // The decorator evaluates as soon as Python reaches the declaration.
        if !body
            .iter()
            .take_while(|s| s.start() < call.start())
            .any(|s| match s {
                Stmt::FunctionDef(f) => f.name.as_str() == name,
                Stmt::ImportFrom(i) => i
                    .names
                    .iter()
                    .any(|a| a.asname.is_none() && a.name.as_str() == name),
                _ => false,
            })
        {
            return None;
        }
        layout.root = scope.layout(function)?;
        if !self.resolved(&layout.root, name) {
            return None;
        }
        Some(ActorPageLayout {
            layout,
            actor: ActorReference {
                name: name.into(),
                path: path.clone(),
                reference: span(provider),
                definition: *definition,
            },
        })
    }
}
