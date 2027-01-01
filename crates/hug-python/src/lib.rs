//! The extension owns live references and calls the selected function in-process.
mod address;
mod api;
mod desktop;
mod web;

use hug_core::{Field, FieldError, Inputs, Kind, Plan};
use pyo3::{
    exceptions::PyValueError,
    prelude::*,
    types::{PyBool, PyBytes, PyDict, PyFloat, PyInt, PyList},
};
use serde_json::Value;

pyo3::create_exception!(_native, PlanError, PyValueError);
pyo3::create_exception!(_native, _UnknownOption, PlanError);
pyo3::create_exception!(_native, _BusyRefusal, pyo3::exceptions::PyException);
pyo3::create_exception!(
    _native,
    _IncompleteLibraryResult,
    pyo3::exceptions::PyException
);
pyo3::create_exception!(_native, _LibraryChanged, pyo3::exceptions::PyException);
const BUSY_MESSAGE: &str = "The application is busy. Wait a moment, then submit again.";

#[pyfunction]
fn cancelled() -> bool {
    web::cancelled()
}

#[pyfunction]
fn check_route(py: Python<'_>, path: &str, kind: &str, handler: Option<Handler>) -> PyResult<()> {
    if let Some(handler) = handler {
        if kind == "ui" {
            return Err(PlanError::new_err(
                "Use a fixed form address or put the form on a page.",
            ));
        }
        return compile(py, handler)?.configure_route(py, kind, path);
    }
    hug_core::route::parameters(path).map_err(PlanError::new_err)?;
    Ok(())
}

#[pyfunction]
fn route_conflict(path: &str, kind: &str, previous: &str, previous_kind: &str) -> bool {
    if previous_kind == "assets" {
        hug_core::route::touches_mount(path, previous)
    } else {
        hug_core::route::conflicts(path, kind, previous, previous_kind)
    }
}

#[pyfunction]
fn version() -> &'static str {
    env!("CARGO_PKG_VERSION")
}

type Description = (
    String,
    String,
    Py<PyAny>,
    Option<Py<PyAny>>,
    bool,
    bool,
    bool,
);

fn scalar(value: &Bound<'_, PyAny>) -> PyResult<Value> {
    if value.is_none() {
        Ok(Value::Null)
    } else if value.is_instance_of::<PyBool>() {
        Ok(value.extract::<bool>()?.into())
    } else if value.is_instance_of::<PyInt>() {
        Ok(value.extract::<i64>()?.into())
    } else if value.is_instance_of::<PyFloat>() {
        let n = value.extract::<f64>()?;
        if !n.is_finite() {
            return Err(PyValueError::new_err("Expected a finite number"));
        }
        Ok(n.into())
    } else {
        Ok(value.extract::<String>()?.into())
    }
}

/// An int whose value needs more than 64 bits. A bool is not one.
fn big(value: &Bound<'_, PyAny>) -> bool {
    value.is_instance_of::<PyInt>() && value.extract::<i64>().is_err()
}

/// The binder keeps an integer beyond 64 bits and infinity as text. Write one
/// only for a field of that type. Any other field would take it for a string.
fn command_default(value: &Bound<'_, PyAny>, kind: Option<&Kind>) -> PyResult<Value> {
    if big(value) && matches!(kind.map(Kind::base), Some(Kind::Integer)) {
        // A subclass may print itself differently.
        let text = value
            .py()
            .get_type::<PyInt>()
            .call_method1("__repr__", (value,))?;
        return Ok(Value::String(text.extract()?));
    }
    if value.is_instance_of::<PyFloat>() && matches!(kind.map(Kind::base), Some(Kind::Float)) {
        let n = value.extract::<f64>()?;
        if n.is_infinite() {
            return Ok(Value::String(n.to_string()));
        }
    }
    scalar(value)
}

// Only accept the builtin data tree produced by the worker's public projection.
fn projected(value: &Bound<'_, PyAny>) -> PyResult<Value> {
    if let Ok(items) = value.cast::<PyList>() {
        return items
            .iter()
            .map(|v| projected(&v))
            .collect::<PyResult<Vec<_>>>()
            .map(Value::Array);
    }
    if let Ok(items) = value.cast::<PyDict>() {
        let mut output = serde_json::Map::with_capacity(items.len());
        for (key, item) in items.iter() {
            output.insert(key.extract::<String>()?, projected(&item)?);
        }
        return Ok(Value::Object(output));
    }
    scalar(value)
}

// Keep output guarantees on the same compiled comparison as input binding.
#[pyclass(frozen)]
struct ScalarRule(hug_core::Bounds);

#[pymethods]
impl ScalarRule {
    #[new]
    fn new(scalar: &str, limits: &str) -> PyResult<Self> {
        let limits = serde_json::from_str(limits)
            .map_err(|_| PlanError::new_err("Expected numeric bounds."))?;
        hug_core::Bounds::new(scalar, limits)
            .map(Self)
            .map_err(PlanError::new_err)
    }

    fn accepts(&self, value: &Bound<'_, PyAny>) -> PyResult<bool> {
        if big(value) {
            return Ok(match self.0.scalar {
                "int" => self.0.accepts_beyond(value.lt(0)?),
                "float" => value
                    .extract::<f64>()
                    .is_ok_and(|n| self.0.accepts(&n.into())),
                _ => false,
            });
        }
        if self.0.scalar == "int" && !value.is_instance_of::<PyInt>() {
            return Ok(false);
        }
        if self.0.scalar == "float" && value.is_instance_of::<PyFloat>() {
            let n = value.extract::<f64>()?;
            if n.is_infinite() {
                return Ok(self.0.accepts(&n.to_string().into()));
            }
        }
        Ok(self.0.accepts(&scalar(value)?))
    }

    fn requirement(&self) -> String {
        self.0.requirement()
    }

    fn schema(&self) -> String {
        self.0.schema().to_string()
    }
}

struct App {
    http_inputs: web::inputs::Locations,
    stream: web::stream::Format,
    telemetry: Option<web::Context>,
    install: Option<std::sync::Arc<web::pwa::Install>>,
    timeout: Option<std::time::Duration>,
    presentation: hug_render::Presentation,
    request_example: Option<Inputs>,
    response_schema: Option<Value>,
    plan: Plan,
    operands: api::Operands,
    function: Py<PyAny>,
    form_identity: Option<Py<PyAny>>,
}

// Fixed public data only. Never forward a partial value or exception text.
fn incomplete_library_result() -> Value {
    serde_json::json!({
        "code": "incomplete_library_result",
        "executed": true,
        "retryable": false,
        "error": "The library call already ran, but the result is opaque or too large to return in full. Do not retry. Check any effects. Use a reviewed Python wrapper that returns only selected public values."
    })
}

enum Outcome<T = Value> {
    IncompleteLibraryResult,
    Busy,
    Success(T),
    Rejected(hug_core::Errors),
}

/// The value Python gets. The binder keeps what JSON cannot hold as text, which
/// is an integer beyond 64 bits or infinity. Give the number, never its spelling.
fn restored<'py>(
    py: Python<'py>,
    kind: Option<&Kind>,
    value: Value,
) -> PyResult<Bound<'py, PyAny>> {
    match (kind.map(Kind::base), value) {
        (Some(Kind::Integer), Value::String(text)) => py.get_type::<PyInt>().call1((text,)),
        (Some(Kind::Float), Value::String(text)) => py.get_type::<PyFloat>().call1((text,)),
        (Some(Kind::ScalarList(item)), Value::Array(values)) => {
            let list = PyList::empty(py);
            for value in values {
                list.append(restored(py, Some(item), value)?)?;
            }
            Ok(list.into_any())
        }
        (Some(Kind::Records(row)), Value::Array(values)) => {
            let list = PyList::empty(py);
            for value in values {
                let Value::Object(members) = value else {
                    list.append(desktop::output(py, value)?)?;
                    continue;
                };
                let record = PyDict::new(py);
                for (name, value) in members {
                    let field = row.fields.iter().find(|field| field.name == name);
                    record.set_item(name, restored(py, field.map(|f| &f.kind), value)?)?;
                }
                list.append(record)?;
            }
            Ok(list.into_any())
        }
        (_, value) => desktop::output(py, value),
    }
}

impl App {
    fn kwargs<'py>(
        py: Python<'py>,
        args: Inputs,
        fields: &[Field],
    ) -> PyResult<Bound<'py, PyDict>> {
        let kwargs = PyDict::new(py);
        for (name, v) in args {
            if v.is_object() {
                return Err(PyValueError::new_err("Unsupported argument type"));
            }
            let field = fields.iter().find(|field| field.name == name);
            kwargs.set_item(name, restored(py, field.map(|f| &f.kind), v)?)?;
        }
        Ok(kwargs)
    }

    // Only an explicit rejection from the callback may cross the public
    // boundary. Conversion failures and unrelated exceptions stay private.
    fn call(&self, py: Python<'_>, args: Inputs, authorization: Option<&str>) -> PyResult<Outcome> {
        self.call_with_file(py, args, authorization, None, None, projected)
    }

    fn call_with_file<T>(
        &self,
        py: Python<'_>,
        args: Inputs,
        authorization: Option<&str>,
        request: Option<web::RequestData>,
        upload: Option<web::Payload>,
        decode: fn(&Bound<'_, PyAny>) -> PyResult<T>,
    ) -> PyResult<Outcome<T>> {
        let kwargs = Self::kwargs(py, args, &self.plan.fields)?;
        if let Some(file) = upload {
            file.supply(&kwargs)?;
        }
        let function = self.function.bind(py);
        let result = if let Some((path, headers, context)) = request {
            function.call(
                (authorization, path, headers, context.as_deref()),
                Some(&kwargs),
            )
        } else {
            function.call((authorization,), Some(&kwargs))
        };
        match result {
            Ok(result) => decode(&result).map(Outcome::Success),
            Err(error) if error.is_instance_of::<_BusyRefusal>(py) && !web::cancelled() => {
                Ok(Outcome::Busy)
            }
            Err(error)
                if error.is_instance_of::<_IncompleteLibraryResult>(py) && !web::cancelled() =>
            {
                Ok(Outcome::IncompleteLibraryResult)
            }
            Err(error) if error.is_instance_of::<_LibraryChanged>(py) && !web::cancelled() => {
                // The reviewed operation itself may have no input fields.
                Ok(Outcome::Rejected(vec![FieldError {
                    field: String::new(),
                    code: "library_changed",
                    message:
                        "The library declaration changed. Review it again and restart the service."
                            .into(),
                }]))
            }
            Err(error) => match self.rejection(py, &error) {
                Some(fields) => Ok(Outcome::Rejected(fields)),
                None => Err(error),
            },
        }
    }

    fn rejection(&self, py: Python<'_>, error: &PyErr) -> Option<hug_core::Errors> {
        if !error.is_instance_of::<PyValueError>(py) || web::cancelled() {
            return None;
        }
        let corrections: Vec<(String, String, String, String)> = py
            .import("hug._errors")
            .ok()?
            .call_method1("native_corrections", (error.value(py),))
            .ok()?
            .extract()
            .ok()?;
        // Reject the entire result if even one correction addresses a
        // private or unknown field. Never publish a partially checked batch.
        corrections
            .into_iter()
            .map(|(root, field, category, message)| {
                let code = match category.as_str() {
                    "input_error" if root == field => "input_error",
                    "model_missing" => "model_missing",
                    "model_extra" => "model_extra",
                    "model_type" => "model_type",
                    "model_constraint" => "model_constraint",
                    "model_invalid" => "model_invalid",
                    _ => return None,
                };
                self.plan
                    .fields
                    .iter()
                    .any(|input| input.addresses(&root))
                    .then_some(FieldError {
                        field,
                        code,
                        message,
                    })
            })
            .collect()
    }
}

fn display(value: Value) -> String {
    match value {
        Value::String(s) => s,
        v => v.to_string(),
    }
}

type Handler = (Py<PyAny>, String, String, Vec<Description>);

fn compile(py: Python<'_>, (function, name, doc, mut fields): Handler) -> PyResult<App> {
    // Structured operands retain their JSON type and schema here. Python
    // validators consume the encoded value after the shared plan binds it.
    let mut operands = api::Operands::new();
    for (name, ty, choices, ..) in &mut fields {
        // Registered HTTP datetimes use the offset-aware Python converter.
        if ty == "http_datetime" {
            *ty = "str".into();
        }
        let types: &[&str] = match ty.as_str() {
            "library_array" | "models" => &["array"],
            "library_sequence" => &["array", "string"],
            "library_object" | "library_typed_dict" | "model" => &["object"],
            "library_collection" => &["array", "object"],
            "library_value" | "json_value" => &["array", "object", "string", "number", "boolean"],
            _ => continue,
        };
        let record = if matches!(
            ty.as_str(),
            "library_typed_dict" | "model" | "models" | "json_value"
        ) {
            let raw = choices.extract::<String>(py)?;
            let schema: Value = serde_json::from_str(&raw)
                .map_err(|_| PlanError::new_err("Expected a JSON object schema."))?;
            if !schema.is_object() {
                return Err(PlanError::new_err("Expected a JSON object schema."));
            }
            *choices = PyList::empty(py).into_any().unbind();
            Some(schema)
        } else {
            None
        };
        operands.insert(
            name.clone(),
            api::Operand {
                types,
                record,
                json_value: ty == "json_value",
            },
        );
        *ty = "str".into();
    }
    let fields = compile_fields(py, fields, false)?;
    Ok(App {
        http_inputs: Default::default(),
        stream: Default::default(),
        telemetry: None,
        operands,
        install: None,
        timeout: None,
        presentation: Default::default(),
        request_example: None,
        response_schema: None,
        plan: Plan { name, doc, fields },
        function,
        form_identity: None,
    })
}

fn compile_fields(py: Python<'_>, fields: Vec<Description>, row: bool) -> PyResult<Vec<Field>> {
    fields
        .into_iter()
        .map(
            |(name, ty, choices, default, keyword_only, nullable, required)| {
                if row
                    && (matches!(
                        ty.as_str(),
                        "records" | "strings" | "integers" | "floats" | "booleans" | "file"
                    ) || name.contains('.')
                        || name.starts_with('_'))
                {
                    return Err(PlanError::new_err("Expected public scalar row fields."));
                }
                let choices = if ty == "records" {
                    let children = choices.extract::<Vec<Description>>(py)?;
                    if nullable || !(1..=hug_core::MAX_COLUMNS).contains(&children.len()) {
                        return Err(PlanError::new_err(
                            "Expected a list of records with 1 to 16 fields.",
                        ));
                    }
                    let fields = compile_fields(py, children, true)?;
                    let default = match default {
                        None if required => None,
                        Some(v)
                            if !required
                                && v.bind(py).cast::<PyList>().is_ok_and(|l| l.is_empty()) =>
                        {
                            Some(Value::Array(Vec::new()))
                        }
                        _ => {
                            return Err(PlanError::new_err(
                                "Use a required record list or default_factory=list.",
                            ))
                        }
                    };
                    return Ok(Field {
                        name: name.clone(),
                        kind: Kind::Records(Box::new(Plan {
                            name,
                            doc: String::new(),
                            fields,
                        })),
                        keyword_only,
                        omit_if_missing: false,
                        nullable,
                        default,
                    });
                } else {
                    choices.extract::<Vec<String>>(py)?
                };
                let kind = match ty.as_str() {
                    "file" if required && !nullable && default.is_none() && choices.len() == 2 => {
                        let max_bytes = choices[0]
                            .parse::<usize>()
                            .ok()
                            .filter(|size| (1..=49152).contains(size))
                            .ok_or_else(|| {
                                PlanError::new_err("Expected file size from 1 to 49152 bytes")
                            })?;
                        let accept = (!choices[1].is_empty()).then(|| choices[1].clone());
                        Kind::File { max_bytes, accept }
                    }
                    "strings" => Kind::Strings,
                    "integers" => Kind::ScalarList(Box::new(Kind::Integer)),
                    "floats" => Kind::ScalarList(Box::new(Kind::Float)),
                    "booleans" => Kind::ScalarList(Box::new(Kind::Boolean)),
                    "date" => Kind::Date,
                    "time" => Kind::Time,
                    "datetime" => Kind::DateTime,
                    "email" => Kind::Email,
                    "nonempty" => Kind::NonEmpty,
                    "textarea" | "nonempty_textarea" => {
                        let rows = choices
                            .first()
                            .and_then(|v| v.parse().ok())
                            .ok_or_else(|| PyValueError::new_err("Expected textarea height"))?;
                        if ty == "textarea" {
                            Kind::TextArea(rows)
                        } else {
                            Kind::NonEmptyTextArea(rows)
                        }
                    }
                    "range_int" | "range_float" | "length_str" if choices.len() == 2 => {
                        let (_, scalar) = ty.split_once('_').unwrap();
                        Kind::Bounded(Box::new(ScalarRule::new(scalar, &choices[0])?.0))
                    }
                    "int" => Kind::Integer,
                    "float" => Kind::Float,
                    "bool" => Kind::Boolean,
                    "str" if !choices.is_empty() => Kind::Choices(choices),
                    "str" => Kind::Text,
                    _ => {
                        return Err(PyValueError::new_err(format!(
                            "Unsupported type for {name}"
                        )));
                    }
                };
                let default = if nullable && !required && default.is_none() {
                    Some(Value::Null)
                } else if kind.repeated()
                    && default
                        .as_ref()
                        .is_some_and(|v| v.bind(py).cast::<PyList>().is_ok_and(|l| l.is_empty()))
                {
                    // field(default_factory=list) omits the argument on a missing input.
                    Some(Value::Array(Vec::new()))
                } else {
                    default.map(|x| scalar(x.bind(py))).transpose()?
                };
                let field = Field {
                    name,
                    kind,
                    keyword_only,
                    // Non-nullable PATCH fields can be absent without having
                    // a JSON default. Keep the key out of Python kwargs.
                    omit_if_missing: !required && default.is_none(),
                    nullable,
                    default,
                };
                field.validate_default().map_err(PlanError::new_err)?;
                Ok(field)
            },
        )
        .collect()
}

#[pyfunction]
fn prepare_dev(port: u16) -> PyResult<()> {
    Ok(web::prepare_dev(port)?)
}

type Route = (
    String,
    String,
    Handler,
    Option<u32>,
    Option<String>,
    Option<String>,
    Option<Py<PyAny>>,
);

// The Python worker keeps this reservation through lifespan teardown.
#[pyclass]
struct Upstream {
    #[cfg(unix)]
    endpoint: Option<(String, web::socket::Reserved)>,
    #[cfg(unix)]
    _guard: web::socket::Guard,
}

#[cfg(unix)]
#[pyfunction]
fn reserve(authority: String, path: std::path::PathBuf) -> PyResult<Upstream> {
    let (reserved, guard) = web::socket::bind(&path)?;
    Ok(Upstream {
        endpoint: Some((authority, reserved)),
        _guard: guard,
    })
}

#[pyclass(frozen)]
struct Profiler(web::profile::Output);

#[pyfunction]
fn profiler(path: Option<std::path::PathBuf>) -> PyResult<Profiler> {
    Ok(Profiler(web::profile::Output::new(path)?))
}

#[pyclass(frozen)]
struct PreparedSite {
    theme: hug_render::PreparedSite,
    source: Option<std::path::PathBuf>,
}

#[pyfunction]
#[pyo3(signature=(pages,navigation,accent,font,spacing,source=None))]
fn prepare_site(
    pages: Vec<String>,
    navigation: Vec<(String, String)>,
    accent: Option<String>,
    font: Option<String>,
    spacing: Option<String>,
    source: Option<std::path::PathBuf>,
) -> PyResult<PreparedSite> {
    let site = hug_render::Site {
        navigation,
        accent,
        font,
        spacing,
    };
    if pages.is_empty()
        || site
            .navigation
            .iter()
            .any(|(_, path)| !pages.contains(path))
    {
        return Err(PyValueError::new_err(
            "Use hug.site with registered composed pages and link only to their exact paths.",
        ));
    }
    Ok(PreparedSite {
        theme: site.prepare().map_err(PyValueError::new_err)?,
        source,
    })
}

fn compile_routes(
    py: Python<'_>,
    routes: Vec<Route>,
    site: Option<std::sync::Arc<hug_render::PreparedSite>>,
    install: Option<std::sync::Arc<web::pwa::Install>>,
) -> PyResult<Vec<(String, String, App)>> {
    routes
        .into_iter()
        .map(
            |(kind, path, handler, timeout_ms, title, button, form_identity)| {
                let mut app = compile_for(py, &kind, handler)?;
                app.configure_route(
                    py,
                    if kind == "stream_post" { "post" } else { &kind },
                    &path,
                )?;
                if matches!(kind.as_str(), "stream" | "stream_post") {
                    app.stream = web::stream::Format::read(app.function.bind(py))?;
                }
                app.telemetry = app
                    .function
                    .bind(py)
                    .getattr_opt("__hug_telemetry__")?
                    .map(|hook| std::sync::Arc::new(hook.unbind()));
                app.form_identity = form_identity;
                app.presentation = hug_render::Presentation::registered(title, button);
                if kind == "page" {
                    app.presentation.site = site.clone();
                    app.install = install.clone();
                }
                app.timeout = timeout_ms.map(|ms| std::time::Duration::from_millis(ms.into()));
                Ok((kind, path, app))
            },
        )
        .collect()
}

#[pyfunction]
fn serve_websockets(
    py: Python<'_>,
    routes: Vec<Route>,
    sockets: std::collections::BTreeMap<String, Py<PyAny>>,
) -> PyResult<()> {
    let routes = compile_routes(py, routes, None, None)?;
    for (index, path) in sockets.keys().enumerate() {
        hug_core::route::parameters(path).map_err(PyValueError::new_err)?;
        if let Some(other) = routes
            .iter()
            .map(|(_, other, _)| other)
            .chain(sockets.keys().take(index))
            .find(|other| hug_core::route::overlaps(path, other))
        {
            return Err(PyValueError::new_err(format!(
                "WebSocket path {path} conflicts with {other}."
            )));
        }
    }
    Ok(py.detach(move || {
        web::listen(
            routes,
            false,
            (false, "/".into(), 0),
            vec![],
            None,
            None,
            sockets,
        )
    })?)
}

fn website_theme(
    site: Option<PyRef<'_, PreparedSite>>,
) -> PyResult<Option<std::sync::Arc<hug_render::PreparedSite>>> {
    // CSS belongs only to a composed HTML site. Flutter and standalone
    // registrations never need to open the site's presentation companion.
    let site = if let Some(declared) = site {
        let theme = declared.theme.clone();
        Some(std::sync::Arc::new(
            if let Some(source) = &declared.source {
                theme.with_website(source).map_err(PyValueError::new_err)?
            } else {
                theme
            },
        ))
    } else {
        None
    };
    Ok(site)
}

#[pyfunction]
#[pyo3(signature=(routes,site=None,assets=None, *, defer_cleanup=false))]
fn fixture_routes(
    py: Python<'_>,
    routes: Vec<Route>,
    site: Option<PyRef<'_, PreparedSite>>,
    assets: Option<Vec<(String, std::path::PathBuf)>>,
    defer_cleanup: bool,
) -> PyResult<web::HttpClient> {
    let routes = compile_routes(py, routes, website_theme(site)?, None)?;
    Ok(web::HttpClient::new(
        routes,
        assets.unwrap_or_default(),
        defer_cleanup,
    )?)
}

#[pyfunction]
#[pyo3(signature=(routes,assets,profile,proxy,site,browser,marker=None,pwa=None,port=0))]
#[allow(clippy::too_many_arguments)]
fn dev(
    py: Python<'_>,
    routes: Vec<Route>,
    assets: Vec<(String, std::path::PathBuf)>,
    profile: Option<PyRef<'_, Profiler>>,
    proxy: Option<PyRefMut<'_, Upstream>>,
    site: Option<PyRef<'_, PreparedSite>>,
    browser: (bool, String),
    marker: Option<&str>,
    pwa: Option<(String, String, String, bool)>,
    port: u16,
) -> PyResult<()> {
    let install = pwa
        .map(web::pwa::Install::new)
        .transpose()?
        .map(std::sync::Arc::new);
    if install.is_some() && !routes.iter().any(|r| r.0 == "page" && r.1 == "/") {
        return Err(PyValueError::new_err(
            "hug.pwa needs a composed @hug.page('/') as the launch page.",
        ));
    }
    let profile = profile.map(|p| p.0.clone());
    let started = profile.is_some().then(std::time::Instant::now);
    let site = website_theme(site)?;
    let routes = compile_routes(py, routes, site, install)?;
    if let Some(start) = started {
        eprintln!(
            "hug profile startup native_planning={}us",
            start.elapsed().as_micros()
        );
    }
    if let Some(mut upstream) = proxy {
        #[cfg(unix)]
        {
            let (authority, reserved) = upstream
                .endpoint
                .take()
                .ok_or_else(|| PyValueError::new_err("Worker socket already consumed."))?;
            drop(upstream);
            return Ok(py.detach(move || web::start(routes, assets, authority, reserved))?);
        }
        #[cfg(not(unix))]
        {
            let _ = &mut upstream;
            return Err(PyValueError::new_err(
                "The private socket trial requires Unix.",
            ));
        }
    }
    py.detach(move || {
        web::listen(
            routes,
            false,
            (browser.0, browser.1, port),
            assets,
            profile,
            marker,
            Default::default(),
        )
    })
    .map_err(|err| {
        use std::io::ErrorKind;
        if port != 0
            && matches!(
                err.kind(),
                ErrorKind::AddrInUse | ErrorKind::PermissionDenied
            )
        {
            PlanError::new_err(format!(
                "Cannot listen on 127.0.0.1:{port}. Choose another port or omit --port."
            ))
        } else {
            err.into()
        }
    })
}

#[pyfunction]
fn openapi_operation(
    py: Python<'_>,
    handler: Handler,
    method: &str,
    path: &str,
    result: &str,
    timeout_ms: Option<u32>,
) -> PyResult<String> {
    let result = serde_json::from_str(result)
        .map_err(|_| PyValueError::new_err("Invalid response schema"))?;
    let app = compile(py, handler)?;
    app.plan.validate_route(path).map_err(PlanError::new_err)?;
    Ok(api::operation(&app.plan, &app.operands, method, path, result, timeout_ms).to_string())
}

/// A JSON call without an HTTP listener. Reuse the real binder, public
/// projection and field corrections. Never serialize Python exceptions.
#[pyfunction]
fn invoke_json(py: Python<'_>, handler: Handler, body: String) -> PyResult<String> {
    use serde_json::json;
    let app = compile(py, handler)?;
    let Ok(inputs) = api::parse(body.as_bytes()) else {
        return Ok(json!({"status":"invalid","errors":[]}).to_string());
    };
    let reply = match app.bind_http(
        inputs,
        hug_core::Source::Json,
        Inputs::new(),
        Some(body.as_bytes()),
        None,
    ) {
        Err(errors) => json!({"status":"invalid","errors":errors}),
        Ok(values) => match app.call(py, values, None)? {
            Outcome::Success(value) => json!({"status":"ok","value":value}),
            Outcome::IncompleteLibraryResult => {
                json!({"status":"incomplete","detail":incomplete_library_result()})
            }
            Outcome::Busy => json!({"status":"busy"}),
            Outcome::Rejected(errors) => json!({"status":"correction","errors":errors}),
        },
    };
    Ok(reply.to_string())
}

#[pyfunction]
fn fixture_http(py: Python<'_>, handler: Handler, body: String) -> PyResult<(u16, String, String)> {
    let app = compile(py, handler)?;
    Ok(py.detach(move || web::Client::new(app, "post")?.send(Some(body)))?)
}

fn apply_presentation(app: &mut App, settings: Option<&str>) -> Result<(), String> {
    if let Some(settings) = settings {
        app.presentation = serde_json::from_str(settings).map_err(|e| e.to_string())?;
        app.presentation.validate_plan(&app.plan)?;
    }
    Ok(())
}

fn compile_for(py: Python<'_>, kind: &str, handler: Handler) -> PyResult<App> {
    let app = compile(py, handler)?;
    if kind == "ui" {
        hug_render::validate_web_form(&app.plan).map_err(PlanError::new_err)?;
    }
    Ok(app)
}

#[pyfunction]
#[pyo3(signature = (handler, settings=None))]
fn fixture_ui(py: Python<'_>, handler: Handler, settings: Option<&str>) -> PyResult<web::Client> {
    let mut app = compile_for(py, "ui", handler)?;
    apply_presentation(&mut app, settings).map_err(PyValueError::new_err)?;
    Ok(web::Client::new(app, "ui")?)
}

#[pyfunction]
fn fixture_page(py: Python<'_>, handler: Handler) -> PyResult<web::Client> {
    Ok(web::Client::new(compile_for(py, "page", handler)?, "page")?)
}

#[pyclass(frozen)]
struct PreparedForm(std::sync::Arc<App>);

#[pyfunction]
#[pyo3(signature = (handler, settings=None))]
fn prepare_form(
    py: Python<'_>,
    handler: Handler,
    settings: Option<&str>,
) -> PyResult<PreparedForm> {
    let mut app = compile_for(py, "ui", handler)?;
    apply_presentation(&mut app, settings).map_err(PyValueError::new_err)?;
    Ok(PreparedForm(std::sync::Arc::new(app)))
}

#[pyfunction]
fn check_plan(py: Python<'_>, handler: Handler, cli: bool) -> PyResult<Option<String>> {
    let app = compile(py, handler)?;
    Ok(if cli {
        app.plan.check_flags().err()
    } else {
        None
    })
}

#[pyfunction]
fn check_display_args(
    py: Python<'_>,
    handler: Handler,
    args: Vec<String>,
    positionals: Vec<(String, Option<String>)>,
    help: bool,
) -> PyResult<Option<String>> {
    let plan = compile(py, handler)?.plan;
    let result = if help {
        plan.check_help_args(&args, &positionals)
    } else {
        plan.check_version_args(&args, &positionals)
    };
    Ok(result.err())
}

#[pyfunction]
fn surface_document(facts: &str) -> PyResult<String> {
    let facts = serde_json::from_str(facts)
        .map_err(|_| PyValueError::new_err("Expected JSON inspection evidence."))?;
    hug_source::surface::project(&facts)
        .map(|doc| doc.to_string())
        .map_err(PyValueError::new_err)
}

#[pyfunction]
fn presentation_source(
    py: Python<'_>,
    source: std::path::PathBuf,
) -> PyResult<Option<Bound<'_, PyBytes>>> {
    hug_render::presentation_source(&source)
        .map(|data| data.map(|bytes| PyBytes::new(py, &bytes)))
        .map_err(PyValueError::new_err)
}

#[pyfunction]
fn presentation(source: std::path::PathBuf, name: &str, fields: Vec<String>) -> PyResult<String> {
    hug_render::load_presentation(&source, name, &fields)
        .map(|v| v.to_string())
        .map_err(PyValueError::new_err)
}

// Only a closed command tree can complete without the native matcher.
// Leave single functions, extensions and any option or argument on that path.
fn command_tree(shell: &str, program: &str, manifest: &str) -> Option<String> {
    if manifest.len() > 1_048_576 {
        return None;
    }
    let data: Value = serde_json::from_str(manifest).ok()?;
    let commands = data.as_object()?;
    for (path, entry) in commands {
        if path.is_empty()
            || !entry["flags"].as_object()?.is_empty()
            || !entry["positional"].as_array()?.is_empty()
        {
            return None;
        }
    }
    hug_launch::completion::command_script(
        shell,
        program,
        commands.iter().map(|(path, entry)| {
            (
                path.as_str(),
                entry["description"].as_str().unwrap_or_default(),
                entry["help_option"] != false,
            )
        }),
    )
}

#[pyfunction(signature = (shell, program, manifest, *, extensions=false, trace=false))]
fn completion_script(
    shell: &str,
    program: &str,
    manifest: &str,
    extensions: bool,
    trace: bool,
) -> Option<String> {
    if extensions {
        hug_launch::completion::extension_script(shell, manifest)
    } else if trace {
        hug_launch::completion::traced_script(shell, program, manifest)
    } else {
        command_tree(shell, program, manifest)
            .or_else(|| hug_launch::completion::script(shell, program, manifest))
    }
}

#[pyfunction]
fn command_boolean(word: &str) -> PyResult<bool> {
    hug_core::command_boolean(word).map_err(PyValueError::new_err)
}

/// Return the same transcript for Python entry points and the native launcher.
/// The caller owns the streams, including redirection during in-process tests.
#[allow(clippy::too_many_arguments)]
#[pyfunction(signature = (handler, args, json, positionals=None, defaults=None, spellings=None, *, show_extra=false, env_hints=None, choice_hints=None, widths=None, return_unknown=false, show_extra_option=None))]
fn run_command(
    py: Python<'_>,
    handler: Handler,
    args: Vec<String>,
    json: bool,
    positionals: Option<Vec<(String, Option<String>)>>,
    defaults: Option<&Bound<'_, PyAny>>,
    spellings: Option<std::collections::BTreeMap<String, String>>,
    show_extra: bool,
    env_hints: Option<std::collections::BTreeMap<String, Vec<String>>>,
    choice_hints: Option<std::collections::BTreeMap<String, Vec<String>>>,
    widths: Option<std::collections::BTreeMap<String, usize>>,
    return_unknown: bool,
    show_extra_option: Option<String>,
) -> PyResult<(u8, String)> {
    let app = compile(py, handler)?;
    app.plan.check_flags().map_err(PlanError::new_err)?;
    let positionals = positionals.as_deref().unwrap_or_default();
    let widths = widths.unwrap_or_default();
    let parsed = match show_extra_option {
        Some(flag)
            if !app
                .plan
                .fields
                .iter()
                .any(|f| hug_source::hide_default(&f.name)) =>
        {
            app.plan
                .command_inputs_showing_option(&args, positionals, &widths, &flag)
        }
        // A denied request must not fall back to broader word disclosure.
        mode => app.plan.command_inputs_detailed(
            &args,
            positionals,
            &widths,
            mode.is_none() && show_extra,
        ),
    };
    let inputs = match parsed {
        Ok(inputs) => Ok(inputs),
        Err(error) => {
            if let Some(flag) = error.unknown_option.filter(|_| return_unknown) {
                return Err(_UnknownOption::new_err((
                    diagnostic(flag),
                    command_parse_message(&app, &error.message),
                )));
            }
            Err(error.message)
        }
    };
    let (code, value) = command_result(
        py,
        &app,
        inputs,
        positionals,
        defaults,
        CommandLabels {
            spellings,
            env_hints,
            choice_hints,
            launcher: None,
        },
    )?;
    Ok((code, command_text(code, value, json)))
}

fn command_text(code: u8, value: Value, json: bool) -> String {
    if code == 0 && json {
        value.to_string()
    } else {
        display(value)
    }
}

// Quote untrusted text before joining diagnostic lines. Fixture replay
// uses one line per field and must never mistake input for another error.
fn diagnostic(text: &str) -> String {
    use std::fmt::Write;
    let mut result = String::with_capacity(text.len());
    for ch in text.chars() {
        if ch.is_control() {
            write!(result, "\\x{:02x}", ch as u32).unwrap();
        } else if matches!(ch, '\u{2028}' | '\u{2029}') {
            write!(result, "\\u{:04x}", ch as u32).unwrap();
        } else {
            result.push(ch);
        }
    }
    result
}

#[derive(Default)]
struct CommandLabels {
    launcher: Option<&'static str>,
    spellings: Option<std::collections::BTreeMap<String, String>>,
    env_hints: Option<std::collections::BTreeMap<String, Vec<String>>>,
    choice_hints: Option<std::collections::BTreeMap<String, Vec<String>>>,
}

fn command_parse_message(app: &App, error: &str) -> String {
    format!("{}: {}", diagnostic(&app.plan.name), diagnostic(error))
}

fn launcher_usage(app: &App, command: &str) -> String {
    let mut usage = format!("Usage: {command} [OPTIONS]");
    for field in app.plan.fields.iter().filter(|field| !field.named()) {
        usage.push_str(&format!(" {{{}}}", diagnostic(&field.name)));
    }
    usage
}

fn command_result(
    py: Python<'_>,
    app: &App,
    inputs: Result<Inputs, String>,
    positionals: &[(String, Option<String>)],
    defaults: Option<&Bound<'_, PyAny>>,
    labels: CommandLabels,
) -> PyResult<(u8, Value)> {
    let mut raw = match inputs {
        Ok(raw) => raw,
        Err(error) => return Ok((2, command_parse_message(app, &error).into())),
    };
    let name = diagnostic(&app.plan.name);
    if let Some(defaults) = defaults {
        // Resolve only absent fields. Never parse fallback data as more argv.
        let missing = app
            .plan
            .fields
            .iter()
            .filter(|f| !raw.contains_key(&f.name))
            .map(|f| f.name.as_str())
            .collect::<Vec<_>>();
        let extra = defaults.call1((missing,))?;
        for (key, value) in extra.cast::<PyDict>()?.iter() {
            let key = key.extract::<String>()?;
            if let std::collections::btree_map::Entry::Vacant(slot) = raw.entry(key) {
                let field = app.plan.fields.iter().find(|f| f.name == *slot.key());
                let kind = field.map(|f| &f.kind);
                let data = if let Ok(items) = value.cast::<PyList>() {
                    let item = match kind {
                        Some(Kind::ScalarList(item)) => Some(item.as_ref()),
                        _ => None,
                    };
                    items
                        .iter()
                        .map(|v| command_default(&v, item))
                        .collect::<PyResult<Vec<_>>>()
                        .map(Value::Array)
                } else {
                    command_default(&value, kind)
                };
                let Ok(data) = data else {
                    return Ok((
                        2,
                        format!("Invalid default for {}.", diagnostic(slot.key())).into(),
                    ));
                };
                slot.insert(data);
            }
        }
    }
    let inputs = match app.plan.bind(&raw, hug_core::Source::Command) {
        Ok(inputs) => inputs,
        Err(errors) => {
            let mut usage = String::new();
            if let Some(prefix) = labels
                .launcher
                .filter(|_| errors.iter().any(|e| e.code == "required"))
            {
                let command = format!("{prefix}{name}");
                usage = format!(
                    "{}\nTry '{command} --help' for help.\n",
                    launcher_usage(app, &command)
                );
            }
            let details = errors
                .into_iter()
                .map(|e| {
                    let mut message = e.message;
                    if let Some(field) = app.plan.fields.iter().find(|f| f.name == e.field) {
                        let named =
                            field.named() && !positionals.iter().any(|(key, _)| *key == e.field);
                        let label = if named {
                            labels
                                .spellings
                                .as_ref()
                                .and_then(|flags| flags.get(&e.field))
                                .cloned()
                                .unwrap_or_else(|| format!("--{}", e.field.replace('_', "-")))
                        } else {
                            e.field.clone()
                        };
                        if e.code == "required" && labels.spellings.is_some() {
                            let kind = if named { "option" } else { "argument" };
                            message = format!("Error: Missing {kind} '{label}'.");
                            if let Some(words) = labels
                                .choice_hints
                                .as_ref()
                                .and_then(|hints| hints.get(&e.field))
                            {
                                message.push_str(&format!(" Choose from: {}.", words.join(", ")));
                            }
                        } else if e.code == "outside_bounds" || e.code.starts_with("invalid_") {
                            // The label already names the CLI input. Do not repeat
                            // a Python field name or echo a rejected argument.
                            if e.code == "invalid_integer" && labels.spellings.is_some() {
                                message = "Input should be a valid integer.".to_owned();
                            }
                            message = format!("Invalid value for '{label}': {message}");
                            if named {
                                if let Some(names) = labels
                                    .env_hints
                                    .as_ref()
                                    .and_then(|hints| hints.get(&e.field))
                                {
                                    message
                                        .push_str(&format!(" (env var: '{}')", names.join("', '")));
                                }
                            }
                        }
                    }
                    diagnostic(&format!("{} / {} · {message}", e.field, e.code))
                })
                .collect::<Vec<_>>()
                .join("\n");
            return Ok((2, format!("{usage}{name}: {details}").into()));
        }
    };
    match app.call(py, inputs, None)? {
        Outcome::IncompleteLibraryResult => Err(_IncompleteLibraryResult::new_err(())),
        Outcome::Busy => Ok((75, BUSY_MESSAGE.into())),
        Outcome::Success(value) => Ok((0, value)),
        Outcome::Rejected(errors) => Ok((
            2,
            errors
                .into_iter()
                .map(|error| {
                    diagnostic(&format!(
                        "{name}: {} ({}): {}",
                        error.field, error.code, error.message
                    ))
                })
                .collect::<Vec<_>>()
                .join("\n")
                .into(),
        )),
    }
}

// Use the same stream as the handler so buffered Python output is flushed
// in order and a closed reader is handled before interpreter shutdown.
fn print_command(py: Python<'_>, code: u8, text: String, silent: bool) -> PyResult<u8> {
    py.import("hug._worker")?
        .call_method1("_print_command", (py.None(), code, text, silent))?
        .extract()
}

#[pyfunction]
fn execute(
    py: Python<'_>,
    action: &str,
    handler: Handler,
    args: Vec<String>,
    json: bool,
    settings: Option<&str>,
    visible_defaults: Vec<String>,
) -> PyResult<u8> {
    let mut app = compile_for(py, action, handler)?;
    match action {
        "run" | "run-file" | "run-module" => {
            let launcher = match action {
                "run-file" => Some("hug run [FILE.py]:"),
                "run-module" => Some("hug run [FILE.py] "),
                _ => None,
            };
            if let Err(error) = app.plan.check_flags() {
                eprintln!("{error}");
                return Ok(2);
            }
            if args == ["--help"] {
                let mut help = format!("{}\n{}", app.plan.name, app.plan.doc);
                for field in &app.plan.fields {
                    let flag = if field.named() {
                        format!("--{}", field.name.replace('_', "-"))
                    } else {
                        field.name.clone()
                    };
                    let hint = match &field.kind {
                        Kind::File { .. } => "Browser file".to_owned(),
                        Kind::Text | Kind::TextArea(_) => "Text".to_owned(),
                        Kind::Email => format!("Text (must be {})", Kind::EMAIL_REQUIREMENT),
                        Kind::NonEmpty | Kind::NonEmptyTextArea(_) => {
                            format!("Text (must be {})", Kind::NONEMPTY_REQUIREMENT)
                        }
                        Kind::Records(_) => "JSON ARRAY (up to 32 records)".to_owned(),
                        Kind::Strings => "TEXT (repeat for each item)".to_owned(),
                        Kind::ScalarList(item) => format!("{item:?} (repeat for each item)"),
                        Kind::Choices(values) => {
                            let labels: Vec<_> = values
                                .iter()
                                .map(|choice| {
                                    if choice.is_empty()
                                        || choice.chars().any(|c| {
                                            c.is_control()
                                                || c.is_whitespace()
                                                || matches!(c, ',' | '{' | '}' | '"')
                                        })
                                    {
                                        format!("{choice:?}")
                                    } else {
                                        choice.clone()
                                    }
                                })
                                .collect();
                            format!("{{{}}}", labels.join(","))
                        }
                        Kind::Boolean if field.default.is_some() => {
                            format!("/ --no-{}", field.name.replace('_', "-"))
                        }
                        Kind::Boolean => "Boolean".to_owned(),
                        Kind::Bounded(rule) => {
                            format!("{} (must be {})", rule.scalar, rule.requirement())
                        }
                        Kind::Integer => "Integer".to_owned(),
                        Kind::Float => "Float".to_owned(),
                        Kind::Date => "Date".to_owned(),
                        Kind::Time => "Time".to_owned(),
                        Kind::DateTime => "DateTime".to_owned(),
                    };
                    let null = if field.nullable {
                        format!(" / --null-{}", field.name.replace('_', "-"))
                    } else {
                        String::new()
                    };
                    // Planning has already checked that a choice default is
                    // one of the public values printed in the hint above.
                    let default = match &field.default {
                        Some(v)
                            if visible_defaults.contains(&field.name)
                                && (v.is_number()
                                    || v.is_boolean()
                                    || v.is_null()
                                    || matches!(field.kind, Kind::Choices(_))) =>
                        {
                            format!(" (default {v})")
                        }
                        Some(_) => " (default hidden)".into(),
                        None => " (required)".into(),
                    };
                    help.push_str(&format!("\n  {flag} {hint}{null}{default}"));
                }
                if let Some(prefix) = launcher {
                    let command = format!("{prefix}{}", diagnostic(&app.plan.name));
                    help.push_str(&format!(
                        "\n  --help  Show this help.\n{}",
                        launcher_usage(&app, &command)
                    ));
                }
                return print_command(py, 0, help, false);
            }
            let (code, value) = command_result(
                py,
                &app,
                app.plan.command_inputs(&args, &[]),
                &[],
                None,
                CommandLabels {
                    launcher,
                    ..CommandLabels::default()
                },
            )?;
            // Decide before rendering. A returned string "null" is still text.
            let silent = action == "run-module" && !json && value.is_null();
            return print_command(py, code, command_text(code, value, json), silent);
        }
        "ui" => {
            if let Err(error) = apply_presentation(&mut app, settings) {
                eprintln!("{error}");
                return Ok(2);
            }
            py.detach(move || {
                let marker = match args.as_slice() {
                    [flag, ready, value]
                        if flag == "--no-open"
                            && ready == "--library-ready"
                            && value.len() == 32
                            && value.bytes().all(|b| b.is_ascii_hexdigit()) =>
                    {
                        Some(value.as_str())
                    }
                    _ => None,
                };
                web::serve(app, false, args.is_empty(), marker)
            })?
        }
        "serve" => {
            if let [request] = args.as_slice() {
                // Validate with the actual request binder. Keep omitted defaults omitted.
                let Some(inputs) = api::parse(request.as_bytes())
                    .ok()
                    .filter(|inputs| app.plan.bind(inputs, hug_core::Source::Json).is_ok())
                else {
                    eprintln!("The selected example does not match the live JSON request.");
                    return Ok(2);
                };
                app.request_example = Some(inputs);
            }
            app.response_schema = settings
                .map(serde_json::from_str)
                .transpose()
                .map_err(|_| PyValueError::new_err("Invalid response schema"))?;
            py.detach(move || web::serve(app, true, false, None))?
        }
        _ => return Err(PyValueError::new_err("Unknown action")),
    }
    Ok(0)
}

#[pyfunction]
fn project_name(surface: &str, parts: Vec<String>, label: &str, mode: &str) -> String {
    hug_source::project::public_name(surface, &parts, label, mode)
}

#[pyfunction]
fn project_script(path: std::path::PathBuf) -> PyResult<String> {
    let script =
        hug_source::script_metadata(&path).map_err(pyo3::exceptions::PyValueError::new_err)?;
    serde_json::to_string(&script)
        .map_err(|e| pyo3::exceptions::PyValueError::new_err(e.to_string()))
}

/// Project only inert public metadata. The path labels a buffer and grants no disk access.
#[pyfunction]
fn development_report(path: std::path::PathBuf, text: &str) -> String {
    let diagnostics = hug_source::check_text(&path, text);
    let parsed = !diagnostics.iter().any(|d| d.code == "HUG-SOURCE-001");
    let findings: Vec<_> = diagnostics
        .iter()
        .map(|d| {
            serde_json::json!({
                "code": d.code, "severity": d.severity,
                "line": d.span.line, "column": d.span.column,
                "end_line": d.span.end_line, "end_column": d.span.end_column,
            })
        })
        .collect();
    // An unresolved export must never fall back to all non-underscore names.
    let functions = hug_source::symbols_from_text(&path, text)
        .ok()
        .map(|symbols| {
            symbols
                .into_iter()
                .filter(|s| s.public)
                .map(|s| {
                    serde_json::json!({
                        "name": s.name, "line": s.line, "asynchronous": s.is_async,
                        "private_inputs_required": s.requires_private_input,
                        "surfaces": s.authored_surfaces,
                        "parameters": s.fields.iter().map(|field| serde_json::json!({
                            "name": field.name, "required": field.required,
                            "binding": field.binding, "control": field.control,
                        })).collect::<Vec<_>>(),
                    })
                })
                .collect::<Vec<_>>()
        });
    serde_json::json!({"parsed": parsed, "diagnostics": findings, "functions": functions})
        .to_string()
}

#[pyfunction]
fn composition_review(path: std::path::PathBuf, text: &str) -> PyResult<String> {
    let symbols = hug_source::symbols_from_text(&path, text)
        .map_err(pyo3::exceptions::PyValueError::new_err)?;
    let reviews = symbols.into_iter().filter_map(|symbol| {
        let c = symbol.composition?;
        Some((symbol.name,serde_json::json!({
            "python_signature":symbol.signature,
            "hug_signature":c.hug_signature,
            "dependencies":c.dependencies,
            "local":c.local,
            "unresolved":c.unresolved,
            "inputs":symbol.fields.iter().map(|field| (&field.name,field.required)).collect::<Vec<_>>(),
        })))
    }).collect::<std::collections::BTreeMap<_,_>>();
    Ok(serde_json::json!(reviews).to_string())
}

#[pyfunction]
fn check_project_file(root: std::path::PathBuf, path: std::path::PathBuf) -> PyResult<()> {
    hug_source::project::check_file(&root, &path).map_err(pyo3::exceptions::PyValueError::new_err)
}

#[pyfunction]
fn project_sources(
    root: std::path::PathBuf,
    exclude: Vec<String>,
    depth: Option<usize>,
) -> PyResult<String> {
    let project = hug_source::project::discover(&root, &exclude, depth)
        .map_err(pyo3::exceptions::PyValueError::new_err)?;
    serde_json::to_string(&project)
        .map_err(|e| pyo3::exceptions::PyValueError::new_err(e.to_string()))
}

#[pymodule]
fn _native(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_class::<ScalarRule>()?;
    module.add_class::<web::websocket::WebSocketPath>()?;
    module.add("PROTOCOL", "28")?;
    module.add("MAX_ITEMS", hug_core::MAX_ITEMS)?;
    module.add("MAX_ROWS", hug_core::MAX_ROWS)?;
    module.add("_LibraryChanged", module.py().get_type::<_LibraryChanged>())?;
    module.add(
        "_IncompleteLibraryResult",
        module.py().get_type::<_IncompleteLibraryResult>(),
    )?;
    module.add("_BusyRefusal", module.py().get_type::<_BusyRefusal>())?;
    module.add_function(wrap_pyfunction!(project_name, module)?)?;
    module.add_function(wrap_pyfunction!(project_script, module)?)?;
    module.add_function(wrap_pyfunction!(development_report, module)?)?;
    module.add_function(wrap_pyfunction!(composition_review, module)?)?;
    module.add_function(wrap_pyfunction!(check_project_file, module)?)?;
    module.add_function(wrap_pyfunction!(project_sources, module)?)?;
    module.add_function(wrap_pyfunction!(prepare_site, module)?)?;
    module.add_function(wrap_pyfunction!(profiler, module)?)?;
    module.add_function(wrap_pyfunction!(prepare_dev, module)?)?;
    #[cfg(unix)]
    module.add_function(wrap_pyfunction!(reserve, module)?)?;
    module.add("PlanError", module.py().get_type::<PlanError>())?;
    module.add("_UnknownOption", module.py().get_type::<_UnknownOption>())?;
    module.add_function(wrap_pyfunction!(version, module)?)?;
    module.add_function(wrap_pyfunction!(address::page_address, module)?)?;
    module.add_function(wrap_pyfunction!(check_route, module)?)?;
    module.add_function(wrap_pyfunction!(route_conflict, module)?)?;
    module.add_function(wrap_pyfunction!(cancelled, module)?)?;
    module.add_function(wrap_pyfunction!(dev, module)?)?;
    module.add_function(wrap_pyfunction!(serve_websockets, module)?)?;
    module.add_function(wrap_pyfunction!(check_plan, module)?)?;
    module.add_function(wrap_pyfunction!(prepare_form, module)?)?;
    module.add_function(wrap_pyfunction!(web::assets::desktop_images, module)?)?;
    module.add_function(wrap_pyfunction!(desktop::desktop_form, module)?)?;
    module.add_function(wrap_pyfunction!(desktop::desktop_submit, module)?)?;
    module.add_function(wrap_pyfunction!(openapi_operation, module)?)?;
    module.add_function(wrap_pyfunction!(invoke_json, module)?)?;
    module.add_function(wrap_pyfunction!(fixture_http, module)?)?;
    module.add_function(wrap_pyfunction!(fixture_routes, module)?)?;
    module.add_function(wrap_pyfunction!(fixture_page, module)?)?;
    module.add_function(wrap_pyfunction!(fixture_ui, module)?)?;
    module.add_function(wrap_pyfunction!(surface_document, module)?)?;
    module.add_function(wrap_pyfunction!(presentation_source, module)?)?;
    module.add_function(wrap_pyfunction!(presentation, module)?)?;
    module.add_function(wrap_pyfunction!(completion_script, module)?)?;
    module.add_function(wrap_pyfunction!(check_display_args, module)?)?;
    module.add_function(wrap_pyfunction!(command_boolean, module)?)?;
    module.add_function(wrap_pyfunction!(run_command, module)?)?;
    module.add_function(wrap_pyfunction!(execute, module)?)
}
