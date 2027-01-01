//! Resolve actions only against the current server-authored tree.
mod query;
use super::{header, header_value, nonce, session, submission, Fields, FormBody, Shared};
use crate::{display, projected, App, PreparedForm};
use axum::{
    extract::State as Extract,
    http::{HeaderMap, StatusCode, Uri},
    response::{Html, IntoResponse, Redirect, Response},
};
use hug_core::{Inputs, Source};
use hug_render::{components as ui, expired, FormState};
use pyo3::{exceptions::PyValueError, prelude::*};
use query::{url, Query};
use serde_json::Value;
use std::{
    collections::BTreeMap,
    time::{Duration, Instant},
};

#[derive(Default)]
pub(super) struct State {
    actor: Option<String>,
    path: String,
    filters: String,
    forms: BTreeMap<String, Target>,
    notices: BTreeMap<String, (Instant, Feedback)>,
}

// These are short-lived, one-read messages for POST/redirect/GET.
// Bound per-session retention even if the client never follows a redirect.
const RESULT_LIMIT: usize = 64 * 1024;
const NOTICE_LIMIT: usize = 4;
impl State {
    fn same_scope(&self, actor: Option<&str>, path: &str, filters: &str) -> bool {
        self.actor.as_deref() == actor && self.path == path && self.filters == filters
    }

    pub(super) fn expire(&mut self) {
        self.notices
            .retain(|_, (time, _)| time.elapsed() < Duration::from_secs(60));
    }

    fn remember(&mut self, data: Feedback) {
        self.expire();
        if self.notices.len() >= NOTICE_LIMIT && !self.notices.contains_key(&data.key) {
            if let Some((key, _)) = self.notices.iter().min_by_key(|(_, v)| v.0) {
                self.notices.remove(&key.clone());
            }
        }
        self.notices
            .insert(data.key.clone(), (Instant::now(), data));
    }
}

#[derive(Default)]
struct Feedback {
    key: String,
    values: Inputs,
    edit: Option<(String, usize)>,
    errors: Fields,
    codes: BTreeMap<String, &'static str>,
    success: bool,
    result: Option<String>,
}

// The same callable can acquire a more consequential label between
// rendering and dispatch. Require the user to see that change first.
struct Target {
    callback: Py<PyAny>,
    identifiers: Inputs,
    destructive_label: Option<String>,
}

impl Target {
    fn is(&self, other: &Self) -> bool {
        self.callback.is(&other.callback)
            && self.identifiers == other.identifiers
            && self.destructive_label == other.destructive_label
    }
}

struct Form {
    adaptive: bool,
    target: Target,
    key: String,
    app: std::sync::Arc<App>,
    button: Option<String>,
    clear: Vec<String>,
    focus: Option<String>,
}
impl Form {
    fn invoke(
        &self,
        py: Python<'_>,
        mut inputs: Inputs,
        actor: Option<&str>,
    ) -> PyResult<crate::Outcome> {
        // Merge only after the public form plan has rejected unknown keys.
        inputs.extend(self.target.identifiers.clone());
        self.app.call(py, inputs, actor)
    }
}

struct Table {
    key: String,
    reader: Py<PyAny>,
    choices: Vec<ui::TableFilter>,
    columns: Option<Vec<String>>,
    limit: usize,
    every: Option<u32>,
    refresh: Option<String>,
    invalidate: Option<String>,
}

// A group inherits the strongest requirement of any child. Tables
// enhance ordinary links, while forms also require a server-side session.
#[derive(Clone, Copy, PartialEq, Eq, PartialOrd, Ord)]
enum Interaction {
    Display,
    Table,
    Form,
}

enum Node {
    Static(String),
    Image(String),
    Heading(String, u8),
    Group(String, Vec<Node>),
    Form(Form),
    Table(Table),
}

impl Node {
    fn load(node: &Bound<'_, PyAny>, site: &super::Site) -> PyResult<Self> {
        let kind: String = node.get_item(0)?.extract()?;
        let value = node.get_item(1)?;
        Ok(match kind.as_str() {
            "text" => Node::Static(ui::text(&value.extract::<String>()?)),
            "heading" => Node::Heading(value.extract()?, node.get_item(2)?.extract()?),
            "link" => {
                let path: String = node.get_item(2)?.extract()?;
                if path.contains('{') || !site.page_paths.contains(&path) {
                    return Err(PyValueError::new_err(
                        "hug.link: choose a fixed @hug.page path in this application.",
                    ));
                }
                Node::Static(ui::link(&value.extract::<String>()?, &path))
            }
            "page_link" => {
                let path: String = node.get_item(2)?.extract()?;
                let pattern: String = node.get_item(3)?.extract()?;
                if !site.page_paths.contains(&pattern)
                    || super::paths::values(&pattern, &path).is_err()
                {
                    return Err(PyValueError::new_err(
                        "hug.link: choose a registered component page.",
                    ));
                }
                Node::Static(ui::resolved_link(&value.extract::<String>()?, &path))
            }
            "image" => {
                let path: String = value.extract()?;
                if !site
                    .asset_prefixes
                    .iter()
                    .any(|prefix| path != *prefix && super::assets::overlaps(prefix, &path))
                {
                    return Err(PyValueError::new_err(
                        "hug.image: use a file under an explicit hug.assets mount.",
                    ));
                }
                let alt: String = node.get_item(2)?.extract()?;
                Node::Image(ui::image(&path, &alt).ok_or_else(|| {
                    PyValueError::new_err("hug.image: use a local PNG, JPEG, GIF or WebP path.")
                })?)
            }
            "html" => Node::Static(value.extract()?),
            "row" | "column" | "grid" | "stack" | "sidebar" => Node::Group(
                kind,
                value
                    .try_iter()?
                    .map(|item| Self::load(&item?, site))
                    .collect::<PyResult<Vec<_>>>()?,
            ),
            "form" | "adaptive_form" => {
                let button: Option<String> = node.get_item(3)?.extract()?;
                let destructive = node.get_item(7)?.extract::<bool>()?;
                let destructive_label = if destructive {
                    Some(
                        button
                            .clone()
                            .ok_or_else(|| PyValueError::new_err("Name the destructive action"))?,
                    )
                } else {
                    None
                };
                Node::Form(Form {
                    adaptive: kind == "adaptive_form",
                    target: Target {
                        callback: node.get_item(6)?.unbind(),
                        identifiers: node
                            .get_item(8)?
                            .cast::<pyo3::types::PyDict>()?
                            .iter()
                            .map(|(name, value)| Ok((name.extract()?, crate::scalar(&value)?)))
                            .collect::<PyResult<_>>()?,
                        destructive_label,
                    },
                    key: value.extract()?,
                    app: node
                        .get_item(2)?
                        .extract::<PyRef<'_, PreparedForm>>()?
                        .0
                        .clone(),
                    button,
                    clear: node.get_item(4)?.extract()?,
                    focus: node.get_item(5)?.extract()?,
                })
            }
            "table" => Node::Table(Table {
                key: value.extract()?,
                reader: node.get_item(2)?.unbind(),
                choices: node
                    .get_item(8)?
                    .extract::<Vec<(String, Vec<String>, String)>>()?
                    .into_iter()
                    .map(|(name, choices, value)| ui::TableFilter {
                        name,
                        choices,
                        value,
                    })
                    .collect(),
                columns: node.get_item(3)?.extract()?,
                limit: node.get_item(4)?.extract()?,
                every: node.get_item(5)?.extract()?,
                refresh: node.get_item(6)?.extract()?,
                invalidate: node.get_item(7)?.extract()?,
            }),
            _ => return Err(PyValueError::new_err("Unknown component")),
        })
    }

    fn has_image(&self) -> bool {
        match self {
            Node::Image(_) => true,
            Node::Group(_, children) => children.iter().any(Node::has_image),
            _ => false,
        }
    }

    fn interaction(&self) -> Interaction {
        match self {
            Node::Form(_) => Interaction::Form,
            Node::Table(_) => Interaction::Table,
            Node::Group(_, children) => children
                .iter()
                .map(Node::interaction)
                .max()
                .unwrap_or(Interaction::Display),
            Node::Static(_) | Node::Heading(..) | Node::Image(_) => Interaction::Display,
        }
    }

    fn first_heading(&self) -> Option<&str> {
        match self {
            Node::Heading(text, 1) if !text.trim().is_empty() => Some(text),
            Node::Group(_, children) => children.iter().find_map(Node::first_heading),
            _ => None,
        }
    }

    fn find(&self, key: &str) -> Option<&Node> {
        match self {
            Node::Group(_, children) => children.iter().find_map(|n| n.find(key)),
            Node::Table(t) if t.key == key => Some(self),
            Node::Form(f) if f.key == key => Some(self),
            _ => None,
        }
    }

    // Resolve only against this request's authorized layout, before any
    // reader or action runs. A dotted placement key can include parent groups.
    fn bind_tables(&mut self, params: &Fields) -> Result<(), StatusCode> {
        if params.is_empty() {
            return Ok(());
        }
        let mut matched = 0;
        let mut nodes = vec![self];
        while let Some(node) = nodes.pop() {
            match node {
                Node::Group(_, children) => nodes.extend(children),
                Node::Table(table) => {
                    matched += usize::from(params.contains_key(&format!("cursor.{}", table.key)));
                    for field in &mut table.choices {
                        let key = format!("filter.{}.{}", table.key, field.name);
                        if let Some(value) = params.get(&key) {
                            if !field.choices.contains(value) {
                                return Err(StatusCode::BAD_REQUEST);
                            }
                            field.value.clone_from(value);
                            matched += 1;
                        }
                    }
                }
                _ => {}
            }
        }
        if matched != params.len() {
            return Err(StatusCode::BAD_REQUEST);
        }
        Ok(())
    }

    fn targets(&self, py: Python<'_>, out: &mut BTreeMap<String, Target>) {
        match self {
            Node::Form(f) => {
                out.insert(
                    f.key.clone(),
                    Target {
                        callback: f.target.callback.clone_ref(py),
                        identifiers: f.target.identifiers.clone(),
                        destructive_label: f.target.destructive_label.clone(),
                    },
                );
            }
            Node::Group(_, children) => {
                for child in children {
                    child.targets(py, out)
                }
            }
            _ => {}
        }
    }

    fn render(&self, py: Python<'_>, view: &View) -> Result<String, StatusCode> {
        Ok(match self {
            Node::Static(html) | Node::Image(html) => html.clone(),
            Node::Heading(text, level) => ui::section_heading(text, *level),
            Node::Group(kind, children) => ui::group(
                kind,
                &children
                    .iter()
                    .map(|n| n.render(py, view))
                    .collect::<Result<String, _>>()?,
            ),
            Node::Table(table)
                if view.partial
                    && (!view.feedback.success
                        || !table.refresh.as_deref().is_some_and(|keys| {
                            keys.split_ascii_whitespace()
                                .any(|key| key == view.feedback.key)
                        })) =>
            {
                String::new()
            }
            Node::Table(table) => table.render(py, view)?,
            Node::Form(form) if view.partial && form.key != view.feedback.key => String::new(),
            Node::Form(form) => {
                let empty = Feedback::default();
                let data = if view.feedback.key == form.key {
                    view.feedback
                } else {
                    &empty
                };
                ui::form_with_settings(
                    form.adaptive.then_some(&form.app.presentation),
                    ui::FormOptions {
                        plan: &form.app.plan,
                        key: &form.key,
                        action: view.url,
                        button: form.button.as_deref(),
                        destructive: form.target.destructive_label.is_some(),
                        focus: form.focus.as_deref().filter(|_| data.success),
                        success: data.success,
                    },
                    &FormState {
                        token: view.token,
                        values: &data.values,
                        edit: data.edit.as_ref(),
                        errors: &data.errors,
                        codes: &data.codes,
                        result: data.result.as_deref(),
                    },
                )
            }
        })
    }
}

// Choose a fixed stage once the caller knows the outcome. Stop timing
// before it reports an exception, updates the session or renders HTML.
fn timed<'a, T>(
    profile: Option<(&'a super::profile::Route, &'static str)>,
    operation: impl FnOnce() -> T,
) -> (T, impl FnOnce(&'static str) + 'a) {
    let start = profile.map(|_| Instant::now());
    let result = operation();
    let elapsed = start.map(|start| start.elapsed());
    (result, move |stage| {
        if let (Some((route, method)), Some(elapsed)) = (profile, elapsed) {
            route.sample(method, stage, elapsed);
        }
    })
}

struct View<'a> {
    quiet: bool,
    profile: Option<(&'a super::profile::Route, &'static str)>,
    path: &'a str,
    url: &'a str,
    filters: &'a str,
    table_state: &'a Fields,
    token: &'a str,
    feedback: &'a Feedback,
    partial: bool,
}

impl Table {
    fn read(
        &self,
        py: Python<'_>,
        cursor: Option<&String>,
    ) -> PyResult<(Vec<Value>, Option<String>)> {
        let inputs = self
            .choices
            .iter()
            .map(|f| (&f.name, &f.value))
            .collect::<BTreeMap<_, _>>();
        let page = self.reader.bind(py).call1((cursor, self.limit, inputs))?;
        let items = page.get_item("items")?;
        let rows = items
            .try_iter()?
            .map(|v| projected(&v?))
            .collect::<PyResult<Vec<_>>>()?;
        Ok((rows, page.get_item("next_cursor")?.extract()?))
    }

    fn render(&self, py: Python<'_>, view: &View) -> Result<String, StatusCode> {
        let mut table_state = view.table_state.clone();
        let param = format!("cursor.{}", self.key);
        let cursor = table_state.remove(&param);
        let newest = url(view.path, view.filters, &table_state);
        let (read, record) = timed(view.profile, || self.read(py, cursor.as_ref()));
        let failed = read.is_err();
        let (rows, next) = match read {
            Ok(rows) => {
                record("table_read");
                rows
            }
            Err(err) => {
                if super::application_error(py, err, view.quiet) == StatusCode::FORBIDDEN {
                    record("table_denied");
                    return Err(StatusCode::FORBIDDEN);
                }
                record("table_failed");
                (vec![], None)
            }
        };
        let columns = self.columns.clone().unwrap_or_else(|| {
            rows.first()
                .and_then(Value::as_object)
                .map(|obj| obj.keys().cloned().collect())
                .unwrap_or_default()
        });
        let next_url = next.map(|v| {
            table_state.insert(param, v);
            url(view.path, view.filters, &table_state)
        });
        let query = if self.choices.is_empty() {
            Vec::new()
        } else {
            let raw = view.url.split_once('?').map_or("", |(_, raw)| raw);
            form_urlencoded::parse(raw.as_bytes())
                .into_owned()
                .collect()
        };
        Ok(ui::table_with_filters(
            ui::TableOptions {
                key: &self.key,
                columns: &columns,
                rows: &rows,
                next_url: next_url.as_deref(),
                newest_url: &newest,
                refresh_url: view.url,
                refresh_every: self.every,
                failed,
                refresh_on: self.refresh.as_deref(),
                invalidate_on: self.invalidate.as_deref(),
            },
            &self.choices,
            &query,
        ))
    }
}

struct Request {
    uri: Uri,
    headers: HeaderMap,
    id: String,
    token: String,
    table: Option<String>,
    form: Option<String>,
    values: Option<Inputs>,
    query: Query,
}

impl Request {
    fn handle(mut self, site: &Shared, py: Python<'_>) -> Result<Response, StatusCode> {
        let method = if self.values.is_some() { "POST" } else { "GET" };
        let Query {
            args,
            filters,
            table_state,
        } = self.query;
        let kwargs = if args.is_empty() {
            None
        } else {
            Some(
                App::kwargs(py, args, &site.app.plan.fields)
                    .map_err(|e| super::application_error(py, e, site.quiet_errors()))?,
            )
        };
        let application_failure = |status| super::document_failure(&self.headers, status);
        let (actor, mut root): (Option<String>, Node) = match site
            .app
            .function
            .bind(py)
            .call(
                (super::authorization(&self.headers)?.as_deref(),),
                kwargs.as_ref(),
            )
            .and_then(|tree| {
                Ok((
                    tree.get_item(0)?.extract()?,
                    Node::load(&tree.get_item(1)?, site)?,
                ))
            }) {
            Ok(page) => page,
            Err(e) => {
                return application_failure(super::application_error(py, e, site.quiet_errors()))
            }
        };
        root.bind_tables(&table_state)?;
        let interaction = root.interaction();
        if self.values.is_none() && self.table.is_none() {
            if interaction == Interaction::Form {
                (self.id, self.token) = match session(site, &self.headers, None) {
                    Err(status) if self.form.is_none() => {
                        return super::session_failure(&self.headers, status)
                    }
                    result => result?,
                };
            } else {
                if self.form.is_some() {
                    return Err(StatusCode::NOT_FOUND);
                }
                // Retire an older interactive layout without removing its
                // session under an in-flight write. An already committed
                // action must still be able to finish its redirect.
                if let Some(id) = super::session_id(&self.headers, &site.cookie) {
                    let _retired = site
                        .sessions
                        .lock()
                        .map_err(|_| StatusCode::INTERNAL_SERVER_ERROR)?
                        .get_mut(id)
                        .map(|session| std::mem::take(&mut session.page));
                }
            }
        }
        let path = self.uri.path();
        let location = url(path, &filters, &table_state);
        let update = |f: &mut dyn FnMut(&mut State, &mut String)| {
            let mut sessions = site
                .sessions
                .lock()
                .map_err(|_| StatusCode::INTERNAL_SERVER_ERROR)?;
            let session = sessions.get_mut(&self.id).ok_or(StatusCode::FORBIDDEN)?;
            f(&mut session.page, &mut session.token);
            Ok::<_, StatusCode>(())
        };
        let profile = site.profile.as_deref().map(|route| (route, method));
        let mut data = Feedback::default();
        let mut status = StatusCode::OK;
        if let Some(mut values) = self.values.take() {
            let Some(Value::String(key)) = values.remove("_hug_form") else {
                return Err(StatusCode::BAD_REQUEST);
            };
            if self.form.as_ref().is_some_and(|k| k != &key) {
                return Err(StatusCode::BAD_REQUEST);
            }
            let Some(Node::Form(form)) = root.find(&key) else {
                return application_failure(StatusCode::CONFLICT);
            };
            let mut matches = false;
            update(&mut |state, token| {
                matches = state.same_scope(actor.as_deref(), path, &filters)
                    && *token == self.token
                    && state
                        .forms
                        .get(&key)
                        .is_some_and(|old| old.is(&form.target))
            })?;
            if !matches {
                return application_failure(StatusCode::CONFLICT);
            }
            data.key = key;
            data.edit = super::fields::edit(&form.app.plan, &mut values)?;
            data.values = values;
            if data.edit.is_none() {
                let binding = site.measure(method, "form_binding", || {
                    form.app.plan.bind(&data.values, Source::Form)
                });
                match binding {
                    Err(errors) => {
                        status = StatusCode::BAD_REQUEST;
                        data.codes = errors.iter().map(|e| (e.field.clone(), e.code)).collect();
                        data.errors = errors.into_iter().map(|e| (e.field, e.message)).collect();
                    }
                    Ok(bound) => {
                        let (outcome, record) =
                            timed(profile, || form.invoke(py, bound, actor.as_deref()));
                        match outcome {
                            Err(e) => {
                                status = super::application_error(
                                    py,
                                    e,
                                    site.quiet_errors() || !form.target.identifiers.is_empty(),
                                );
                                if status == StatusCode::FORBIDDEN {
                                    record("form_denied");
                                    return application_failure(status);
                                }
                                record("form_failed");
                                data.errors.insert(String::new(),"No result was available. Check the outcome before submitting again.".into());
                            }
                            Ok(crate::Outcome::IncompleteLibraryResult) => {
                                return application_failure(StatusCode::INTERNAL_SERVER_ERROR)
                            }
                            Ok(crate::Outcome::Busy) => {
                                record("form_busy");
                                status = StatusCode::SERVICE_UNAVAILABLE;
                                data.codes.insert(String::new(), "busy");
                                data.errors
                                    .insert(String::new(), crate::BUSY_MESSAGE.into());
                            }
                            Ok(crate::Outcome::Rejected(errors)) => {
                                record("form_rejected");
                                status = StatusCode::BAD_REQUEST;
                                for error in errors {
                                    data.codes.insert(error.field.clone(), error.code);
                                    data.errors.insert(error.field, error.message);
                                }
                            }
                            Ok(crate::Outcome::Success(result)) => {
                                record("form_success");
                                data.success = true;
                                if !result.is_null() {
                                    let text = display(result);
                                    data.result = Some(if text.len() > RESULT_LIMIT {
                                        "Saved. The result was too large to display here.".into()
                                    } else {
                                        text
                                    });
                                }
                                for key in &form.clear {
                                    data.values.remove(key);
                                    // Empty text cannot bind to a number on the next submit.
                                    // Restore only the explicitly cleared numeric control.
                                    if let Some(Value::Number(number)) = form
                                        .app
                                        .plan
                                        .fields
                                        .iter()
                                        .find(|field| &field.name == key)
                                        .and_then(|field| field.default.as_ref())
                                    {
                                        data.values.remove(&format!("_hug_null.{key}"));
                                        data.values
                                            .insert(key.clone(), Value::String(number.to_string()));
                                    }
                                }
                                update(&mut |state, token| {
                                    if !state.same_scope(actor.as_deref(), path, &filters)
                                        || *token != self.token
                                    {
                                        return;
                                    }
                                    state.remember(std::mem::take(&mut data));
                                })?;
                                return Ok(Redirect::to(&location).into_response());
                            }
                        }
                    }
                }
            }
        } else if self.table.is_none() && interaction == Interaction::Form {
            if self
                .form
                .as_ref()
                .is_some_and(|key| !matches!(root.find(key), Some(Node::Form(_))))
            {
                return Err(StatusCode::NOT_FOUND);
            }
            let rotation = nonce().map_err(|_| StatusCode::INTERNAL_SERVER_ERROR)?;
            update(&mut |state, token| {
                // A different resource or page argument can change the meaning
                // of an unchanged action. Table paging alone preserves the scope.
                if !state.same_scope(actor.as_deref(), path, &filters) {
                    state.notices.clear();
                    state.actor.clone_from(&actor);
                    path.clone_into(&mut state.path);
                    state.filters.clone_from(&filters);
                    token.clone_from(&rotation);
                }
                let mut current = BTreeMap::new();
                root.targets(py, &mut current);
                state.notices.retain(|key, (time, _)| {
                    time.elapsed() < Duration::from_secs(60)
                        && current
                            .get(key)
                            .is_some_and(|new| state.forms.get(key).is_some_and(|old| old.is(new)))
                });
                // Retire tokens from older tabs if the page now dispatches to
                // different actions (even under identical keys and names).
                if state.forms.len() != current.len()
                    || current
                        .iter()
                        .any(|(key, new)| !state.forms.get(key).is_some_and(|old| old.is(new)))
                {
                    token.clone_from(&rotation);
                }
                self.token.clone_from(token);
                state.forms = current;
                let next = self.form.clone().or_else(|| {
                    state
                        .notices
                        .iter()
                        .min_by_key(|(_, v)| v.0)
                        .map(|(key, _)| key.clone())
                });
                if let Some(key) = next {
                    if let Some((_, notice)) = state.notices.remove(&key) {
                        data = notice;
                    }
                }
            })?;
        }
        let view = View {
            quiet: site.quiet_errors(),
            profile,
            path,
            url: &location,
            filters: &filters,
            table_state: &table_state,
            token: &self.token,
            feedback: &data,
            // A writer may have refused because the database is occupied.
            // Do not block the correction on another read of the same store.
            partial: self.form.is_some() || status == StatusCode::SERVICE_UNAVAILABLE,
        };
        if let Some(key) = self.table {
            // Never merge a new account's rows into an earlier form. A standalone
            // read still goes through the provider and the reader's access checks.
            if let Some(scope) = target(&self.headers, "x-hug-scope")? {
                let id =
                    super::session_id(&self.headers, &site.cookie).ok_or(StatusCode::CONFLICT)?;
                let sessions = site
                    .sessions
                    .lock()
                    .map_err(|_| StatusCode::INTERNAL_SERVER_ERROR)?;
                if !sessions.get(id).is_some_and(|session| {
                    session.created.elapsed() < super::LIFETIME
                        && session.token == scope
                        && session.page.same_scope(actor.as_deref(), path, &filters)
                }) {
                    return Err(StatusCode::CONFLICT);
                }
            }
            let Some(Node::Table(t)) = root.find(&key) else {
                return Err(StatusCode::NOT_FOUND);
            };
            return Ok(
                Html(site.measure(method, "render", || t.render(py, &view))?).into_response(),
            );
        }
        let nonce = nonce().map_err(|_| StatusCode::INTERNAL_SERVER_ERROR)?;
        let interactive = interaction != Interaction::Display;
        let mut policy = format!("default-src 'none'; style-src 'nonce-{nonce}'");
        if interactive {
            policy.push_str(&format!("; script-src 'nonce-{nonce}'; connect-src 'self'"));
        }
        policy.push_str("; base-uri 'none'; frame-ancestors 'none'; form-action 'self'");
        if root.has_image() || site.app.install.is_some() {
            policy.push_str("; img-src 'self'");
        }
        // Keep user-supplied filters and private account information out of
        // browser history. Parameterized pages need an authored title.
        let plan = &site.app.plan;
        let title = site
            .app
            .presentation
            .title()
            .or_else(|| plan.doc.lines().next())
            .or_else(|| {
                if actor.is_none() && plan.fields.is_empty() {
                    root.first_heading()
                } else {
                    None
                }
            })
            .unwrap_or(&plan.name);
        let content = match site.measure(method, "render", || root.render(py, &view)) {
            Ok(content) => content,
            Err(status) => return application_failure(status),
        };
        let html = site.measure(method, "document", || {
            ui::document(
                title,
                &location,
                &content,
                &nonce,
                site.app.presentation.site.as_deref(),
                interactive,
            )
        });
        let html = if let Some(install) = &site.app.install {
            install.decorate(html, &mut policy, &nonce, interactive)
        } else {
            html
        };
        let cookie = (interaction == Interaction::Form)
            .then(|| [(header::SET_COOKIE, site.session_cookie(&self.id))]);
        Ok((
            status,
            cookie,
            [(header::CONTENT_SECURITY_POLICY, policy)],
            Html(html),
        )
            .into_response())
    }
}

fn page_query(site: &Shared, uri: &Uri, args: Inputs) -> Result<Query, StatusCode> {
    let input = super::query_values(site, uri.query().map(str::to_owned))?;
    Query::bind(&site.app.plan, args, input)
}

async fn dispatch(site: Shared, request: Request) -> Result<Response, StatusCode> {
    let method = if request.values.is_some() {
        "POST"
    } else {
        "GET"
    };
    site.blocking(method, "page", move |worker| {
        Python::attach(|py| request.handle(worker, py))
    })
    .await
}

fn target(headers: &HeaderMap, name: &str) -> Result<Option<String>, StatusCode> {
    if !headers.contains_key(name) {
        return Ok(None);
    }
    if headers.get_all(name).iter().count() != 1 {
        return Err(StatusCode::BAD_REQUEST);
    }
    let key = header_value(headers, name)
        .filter(|k| !k.is_empty() && !k.contains(','))
        .ok_or(StatusCode::BAD_REQUEST)?;
    Ok(Some(key.to_owned()))
}

pub(super) async fn get(
    Extract(site): Extract<Shared>,
    headers: HeaderMap,
    uri: Uri,
) -> Result<Response, StatusCode> {
    let table = target(&headers, "x-hug-table")?;
    let form = target(&headers, "x-hug-form")?;
    if table.is_some() && form.is_some() {
        return Err(StatusCode::BAD_REQUEST);
    }
    let args = super::paths::values(&site.path, uri.path())?;
    let query = page_query(&site, &uri, args)?;
    dispatch(
        site,
        Request {
            uri,
            headers,
            id: String::new(),
            token: String::new(),
            table,
            form,
            values: None,
            query,
        },
    )
    .await
}

pub(super) async fn post(
    Extract(site): Extract<Shared>,
    headers: HeaderMap,
    uri: Uri,
    FormBody(body): FormBody,
) -> Result<Response, StatusCode> {
    let form = target(&headers, "x-hug-form")?;
    if headers.contains_key("x-hug-table") {
        return Err(StatusCode::BAD_REQUEST);
    }
    let args = super::paths::values(&site.path, uri.path())?;
    let query = page_query(&site, &uri, args);
    let (id, token, values) = match submission(&site, &headers, &body) {
        Err(StatusCode::FORBIDDEN) => {
            let recovery = query
                .as_ref()
                .map(|q| url(uri.path(), &q.filters, &q.table_state))
                .unwrap_or_else(|_| uri.path().to_owned());
            return Ok((StatusCode::FORBIDDEN, Html(expired(&recovery))).into_response());
        }
        other => other?,
    };
    dispatch(
        site,
        Request {
            uri,
            headers,
            id,
            token,
            table: None,
            form,
            values: Some(values),
            query: query?,
        },
    )
    .await
}
