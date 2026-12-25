//! Review explicit route claims in an editor buffer without importing the app.
use hug_core::route;
use ruff_python_ast::{
    visitor::{self, Visitor},
    Expr, ExprCall, ExprContext, Stmt,
};
use ruff_text_size::Ranged;
use serde::Serialize;
use std::collections::BTreeSet;

#[derive(Clone, Debug, PartialEq, Eq, Serialize)]
pub struct Route {
    pub name: String,
    pub path: String,
    /// Registration claims, including POST reserved by a template page.
    pub methods: Vec<String>,
    pub line: usize,
    /// A provider declaration says nothing about authorization.
    pub provider_declared: Option<bool>,
    pub asset_prefix: bool,
}

/// Match the literal application path accepted by the Python worker.
pub fn validate_path(path: &str) -> Result<(), String> {
    if !hug_source::literal_route(path) {
        return Err("Use a literal local route such as /timer.".into());
    }
    Ok(())
}

/// A new page needs both GET and POST at its exact path, outside asset mounts.
pub fn check_page(path: &str, routes: &[Route]) -> Result<(), String> {
    validate_path(path)?;
    for existing in routes {
        if route::parameters(&existing.path).is_err()
            || (existing.asset_prefix && !valid_prefix(&existing.path))
        {
            return Err("Cannot verify ownership of an existing route.".into());
        }
        if route::overlaps(path, &existing.path)
            || (existing.asset_prefix && route::touches_mount(path, &existing.path))
        {
            return Err(format!(
                "{} {} on line {} conflicts with this page. Choose another path.",
                existing.methods.join("/"),
                existing.path,
                existing.line
            ));
        }
    }
    Ok(())
}

fn valid_prefix(path: &str) -> bool {
    hug_source::literal_route(path)
        && path[1..]
            .split('/')
            .all(|part| !part.is_empty() && !part.starts_with('.') && !part.ends_with('.'))
}

fn supported(name: &str) -> bool {
    matches!(name, "ui" | "page" | "get" | "stream" | "post" | "assets")
}

pub(super) fn member(call: &ExprCall) -> Option<&str> {
    let Expr::Attribute(a) = call.func.as_ref() else {
        return None;
    };
    if matches!(a.value.as_ref(), Expr::Name(n) if n.id == "hug") && supported(a.attr.as_str()) {
        Some(a.attr.as_str())
    } else {
        None
    }
}

fn provider(call: &ExprCall) -> Option<bool> {
    match call.arguments.find_keyword("provide").map(|k| &k.value) {
        None | Some(Expr::NoneLiteral(_)) => Some(false),
        Some(Expr::Dict(d)) if d.items.iter().all(|item| item.key.is_some()) => {
            Some(!d.items.is_empty())
        }
        _ => None,
    }
}

struct Review<'a> {
    label: &'a str,
    lines: Vec<usize>,
    recognized: BTreeSet<usize>,
    routes: Vec<Route>,
    unknown: Option<String>,
}

impl Review<'_> {
    fn line(&self, node: &impl Ranged) -> usize {
        self.lines
            .partition_point(|start| *start <= node.start().to_usize())
    }

    fn unresolved(&mut self, node: &impl Ranged) {
        if self.unknown.is_none() {
            self.unknown = Some(format!(
                "{}:{}: Route ownership is unknown. Use a direct Hug registration with a literal path.",
                self.label, self.line(node)
            ));
        }
    }

    fn record(&mut self, call: &ExprCall, kind: &str, name: &str) {
        let args = &call.arguments;
        let asset_prefix = kind == "assets";
        let key = if asset_prefix { "prefix" } else { "path" };
        if args.keywords.iter().any(|k| k.arg.is_none())
            || args.args.iter().any(|a| matches!(a, Expr::Starred(_)))
            || (!args.args.is_empty() && args.find_keyword(key).is_some())
        {
            return self.unresolved(call);
        }
        let Some(Expr::StringLiteral(value)) = args.find_argument_value(key, 0) else {
            return self.unresolved(call);
        };
        let path = value.value.to_str();
        let known = match kind {
            "assets" => valid_prefix(path),
            "ui" => hug_source::literal_route(path),
            _ => route::parameters(path).is_ok(),
        };
        if !known {
            return self.unresolved(call);
        }
        let methods = match kind {
            "page" | "ui" => vec!["GET".into(), "POST".into()],
            "post" => vec!["POST".into()],
            _ => vec!["GET".into()],
        };
        self.recognized.insert(call.func.start().to_usize());
        self.routes.push(Route {
            name: name.into(),
            path: path.into(),
            methods,
            line: self.line(call),
            provider_declared: provider(call),
            asset_prefix,
        });
    }

    fn binding(&mut self, expr: &Expr) {
        let Expr::Call(outer) = expr else { return };
        if member(outer) == Some("assets") {
            return self.record(outer, "assets", "hug.assets");
        }
        let Expr::Call(inner) = outer.func.as_ref() else {
            return;
        };
        let Some(kind) = member(inner) else { return };
        if kind == "assets" || outer.arguments.args.len() + outer.arguments.keywords.len() != 1 {
            return;
        }
        let Some(target) = outer.arguments.find_argument_value("function", 0) else {
            return;
        };
        match target {
            Expr::Name(n) => self.record(inner, kind, n.id.as_str()),
            Expr::Attribute(a) if matches!(a.value.as_ref(), Expr::Name(_)) => {
                self.record(inner, kind, a.attr.as_str())
            }
            _ => self.unresolved(outer),
        }
    }
}

// A second pass catches registration factories used inside conditionals,
// alias assignments and other expressions outside the supported grammar.
impl<'a> Visitor<'a> for Review<'_> {
    fn visit_stmt(&mut self, stmt: &'a Stmt) {
        match stmt {
            Stmt::ImportFrom(i)
                if i.names.iter().any(|a| {
                    let name = a.asname.as_ref().unwrap_or(&a.name).as_str();
                    matches!(name, "hug" | "*")
                        || (i.module.as_deref() == Some("hug") && supported(a.name.as_str()))
                }) =>
            {
                self.unresolved(stmt)
            }
            Stmt::Import(i)
                if i.names.iter().any(|a| {
                    let name = a.asname.as_ref().unwrap_or(&a.name).as_str();
                    (a.name.as_str() == "hug") != (name == "hug")
                }) =>
            {
                self.unresolved(stmt)
            }
            Stmt::FunctionDef(f) if f.name.as_str() == "hug" => self.unresolved(stmt),
            Stmt::ClassDef(c) if c.name.as_str() == "hug" => self.unresolved(stmt),
            _ => visitor::walk_stmt(self, stmt),
        }
    }

    fn visit_expr(&mut self, expr: &'a Expr) {
        match expr {
            Expr::Attribute(a) if matches!(a.value.as_ref(), Expr::Name(n) if n.id == "hug") => {
                if a.ctx != ExprContext::Load
                    || (supported(a.attr.as_str())
                        && !self.recognized.contains(&a.start().to_usize()))
                {
                    self.unresolved(expr);
                }
            }
            Expr::Name(n)
                if matches!(n.id.as_str(), "hug" | "__hug_bindings__" | "__hug_assets__") =>
            {
                self.unresolved(expr)
            }
            _ => visitor::walk_expr(self, expr),
        }
    }
}

/// Inspect a single source buffer in lexical order. The label is for diagnostics only.
pub fn inspect(label: &str, text: &str) -> Result<Vec<Route>, String> {
    let source = text.replace("\r\n", "\n").replace('\r', "\n");
    let parsed = ruff_python_parser::parse_module(&source)
        .map_err(|_| format!("{label}: Cannot review routes until the Python syntax is valid."))?;
    inspect_body(label, &source, &parsed.syntax().body)
}

pub(super) fn inspect_body(label: &str, source: &str, body: &[Stmt]) -> Result<Vec<Route>, String> {
    let mut review = Review {
        label,
        lines: std::iter::once(0)
            .chain(source.match_indices('\n').map(|(i, _)| i + 1))
            .collect(),
        recognized: BTreeSet::new(),
        routes: vec![],
        unknown: None,
    };
    for stmt in body {
        match stmt {
            Stmt::FunctionDef(f) => {
                for d in &f.decorator_list {
                    if let Expr::Call(c) = &d.expression {
                        if let Some(kind) = member(c).filter(|kind| *kind != "assets") {
                            review.record(c, kind, f.name.as_str());
                        }
                    }
                }
            }
            Stmt::Expr(e) => review.binding(&e.value),
            Stmt::Assign(a) => review.binding(&a.value),
            Stmt::AnnAssign(a) => {
                if let Some(value) = &a.value {
                    review.binding(value);
                }
            }
            _ => {}
        }
    }
    review.visit_body(body);
    match review.unknown {
        Some(error) => Err(error),
        None => Ok(review.routes),
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn decorator_and_binding_claims_follow_source_order() {
        let text = r#"import hug
from service import submit
@hug.get("/tasks", provide={"_actor": identify})
@hug.cli()
async def tasks(): pass
hug.post(path="/tasks", provide=providers)(submit)
feed = hug.stream("/updates", provide={})(service.events)
@hug.ui("/add")
def new(): pass
@hug.page("/", template="index.html", provide=None)
def home(): pass
"#;
        let routes = inspect("not-on-disk.py", &text.replace('\n', "\r\n")).unwrap();
        assert_eq!(routes.len(), 5);
        let expected = [
            ("tasks", "/tasks", "GET", 3, Some(true)),
            ("submit", "/tasks", "POST", 6, None),
            ("events", "/updates", "GET", 7, Some(false)),
            ("new", "/add", "GET POST", 8, Some(false)),
            ("home", "/", "GET POST", 10, Some(false)),
        ];
        for (r, (name, path, methods, line, provider)) in routes.iter().zip(expected) {
            assert_eq!(r.name, name);
            assert_eq!(r.path, path);
            assert_eq!(r.methods.join(" "), methods);
            assert_eq!(r.line, line);
            assert_eq!(r.provider_declared, provider);
            assert!(!r.asset_prefix);
            assert!(check_page(path, &routes).is_err());
        }
        assert!(check_page("/tasks/", &routes).is_ok());
        assert!(check_page("/Tasks", &routes).is_ok());
    }

    #[test]
    fn standalone_form_identity_requires_explicit_evidence() {
        let text = r#"import hug
hug.ui("/public")(quote)
hug.ui("/private", provide={"_actor": identify})(quote)
hug.ui("/dynamic", provide=settings)(quote)
hug.ui("/spread", provide={**settings})(quote)
"#;
        let claims = inspect("app.py", text).unwrap();
        assert_eq!(
            claims
                .iter()
                .map(|r| r.provider_declared)
                .collect::<Vec<_>>(),
            [Some(false), Some(true), None, None]
        );
        assert!(inspect("app.py", "import hug\nhug.ui('/unknown', **options)(quote)").is_err());
    }

    #[test]
    fn computed_provider_does_not_hide_a_known_path() {
        let text = "import hug\nhug.post('/send', provide={**options})(function=submit)";
        let routes = inspect("app.py", text).unwrap();
        assert_eq!(routes[0].provider_declared, None);
        assert_eq!(routes[0].name, "submit");
        assert_eq!(routes[0].methods, ["POST"]);
        assert!(check_page("/send", &routes).unwrap_err().contains("line 2"));
    }

    #[test]
    fn inspect_real_apps_without_importing_or_loading_their_secrets() {
        let board = inspect("board.py", include_str!("../../../examples/board/board.py")).unwrap();
        assert_eq!(board[0].path, "/");
        let issues = inspect(
            "issues.py",
            include_str!("../../../examples/issues/issues.py"),
        )
        .unwrap();
        assert_eq!(issues.len(), 4);
        assert!(issues.iter().all(|r| r.provider_declared == Some(true)));
        let blog = inspect("blog.py", include_str!("../../../examples/blog/blog.py")).unwrap();
        assert!(blog.last().unwrap().asset_prefix);
        for reserved in ["/", "/about", "/assets", "/assets/subdir/file.js"] {
            assert!(check_page(reserved, &blog).is_err());
        }
        assert!(check_page("/assets2", &blog).is_ok());
        assert!(inspect(
            "expenses.py",
            include_str!("../../../examples/expenses/expenses.py")
        )
        .unwrap()
        .is_empty());
    }

    #[test]
    fn unknown_ownership_never_becomes_an_empty_claim_list() {
        for registration in [
            "@hug.get(path())\ndef handler(): pass",
            "hug.post(f'/{name}')(write)",
            "hug.ui('/quote', **options)(quote)",
            "if enabled:\n    hug.get('/')(home)",
            "mount = hug.page('/')\nmount(home)",
            "alias = hug\nalias.get('/')(home)",
            "import hug as alias\nalias.get('/')(home)",
            "from hug import get\nget('/')(home)",
            "hug.get('/')(make_function())",
            "hug.assets(prefix, directory='public')",
            "hug.get('/a', path='/b')(handler)",
            "hug.get('/oops'",
        ] {
            let text = format!("import hug\nsecret = 'never echo this'\n{registration}");
            let error = inspect("app.py", &text).expect_err(registration);
            assert!(error.contains("app.py"));
            assert!(!error.contains("never echo this"));
        }
    }

    #[test]
    fn existing_patterns_reserve_matching_literal_pages() {
        for kind in ["get", "post", "stream", "page"] {
            let app = format!("import hug\nhug.{kind}('/books/{{book_id}}')(show)");
            let claims = inspect("app.py", &app).unwrap();
            assert!(check_page("/books/new", &claims)
                .unwrap_err()
                .contains("line 2"));
            for path in ["/books", "/books/", "/books/new/", "/other/new"] {
                check_page(path, &claims).unwrap();
            }
            assert!(check_page("/other/{id}", &claims).is_err());
        }
        for call in [
            "hug.ui('/{id}')(quote)",
            "hug.get('/{_id}')(quote)",
            "hug.assets('/{id}', directory='public')",
        ] {
            assert!(inspect("app.py", call).is_err());
        }
    }

    #[test]
    fn only_literal_local_paths_allowed() {
        for path in ["/", "/x/", "/.well-known/status", "/v2/Notes_1.2-a"] {
            validate_path(path).unwrap();
        }
        for path in [
            "",
            "https://example.com",
            "tasks",
            "//",
            "/a//b",
            "/a/.",
            "/../b",
            "/a?b",
            "/#jump",
            "/{id}",
            "/%2f",
            "/a b",
            "/café",
            "/x\n",
        ] {
            assert!(validate_path(path).is_err(), "{path:?}");
        }
    }
}
