//! Explicitly trusted local runs. Neither a draft nor an opened project
//! authorizes an import. The browser never supplies a path or an argument.
mod adaptive;
mod browser;
mod eligibility;
mod focus;
pub(crate) use focus::Focus;
mod examples;
mod flutter;
mod inspection;
mod interfaces;
mod libraries;
mod native;
mod receipt;

use crate::{pages, storage::Snapshot};
use serde::Deserialize;
use serde_json::{json, Value};
use std::{
    env,
    io::{self, BufRead, BufReader, Read},
    path::{Path, PathBuf},
    process::{Child, Command, Stdio},
    sync::mpsc,
    thread,
    time::{Duration, Instant},
};

const INSTALL: &str = "Run requires hug, Python and hug studio in one trusted environment. Install both wheels together and reopen the editor.";
const STALE: &str = "Reopen the saved target and review the local run again.";
const START: &str = "hug did not report a local address. Check the trusted project, its imports and dependencies in a terminal.";
const STOP: &str = "Could not confirm shutdown. Check the local application before trying again.";
const TTL: Duration = Duration::from_secs(60);
const START_LIMIT: Duration = Duration::from_secs(8);

pub(crate) fn nonce() -> Result<String, String> {
    let mut bytes = [0; 32];
    getrandom::fill(&mut bytes).map_err(|_| "Could not create a private run identifier.")?;
    Ok(bytes.iter().map(|byte| format!("{byte:02x}")).collect())
}

// Always derive the endpoint from a literal loopback address. In particular,
// a module's output is never an arbitrary link, log or error in the editor.
fn address(line: &str, expected_path: &str) -> Option<String> {
    let line = line.strip_suffix('\n')?;
    let line = line.strip_suffix('\r').unwrap_or(line);
    let port = line
        .strip_prefix("http://127.0.0.1:")?
        .strip_suffix(expected_path)?;
    let number = port.parse::<u16>().ok()?;
    (number >= 1024 && port == number.to_string()).then(|| line.to_owned())
}

fn safe_route(route: &str) -> bool {
    route.starts_with('/')
        && !route.contains("//")
        && !route.split('/').any(|part| matches!(part, "." | ".."))
        && route
            .bytes()
            .all(|c| c.is_ascii_alphanumeric() || b"/._-~".contains(&c))
}

fn version(path: &Path, snapshot: &Snapshot, page: bool) -> Result<String, String> {
    if page {
        pages::revision(path, snapshot).map_err(|_| STALE.into())
    } else {
        Ok(snapshot.revision().to_owned())
    }
}

fn placeholder(file: &str, name: &str, line: usize) -> String {
    format!("{name} in {file} has a placeholder body. Replace raise NotImplementedError on line {line} and save before trying the function.")
}

fn page_placeholder(
    source: &Path,
    name: &str,
    snapshot: &Snapshot,
    revision: &str,
) -> Option<String> {
    // Only inspect the page's reviewed workspace. Never follow a filename
    // taken from a control, or assume the first same-named function is it.
    let (current, files) = pages::workspace(source, snapshot).ok()?;
    if current != revision || !files.values().any(|s| s.contains("NotImplementedError")) {
        return None;
    }
    let path = Path::new(source.file_name()?);
    let text = files.get(path.to_str()?)?;
    let catalog = hug_source::control_section_catalog(path, text, &files).ok()?;
    let page = catalog
        .guarded
        .iter()
        .map(|p| &p.layout)
        .chain(&catalog.pages)
        .find(|p| p.name == name)?;
    let mut stack = vec![&page.root];
    let mut inspected = std::collections::BTreeMap::new();
    while let Some(node) = stack.pop() {
        stack.extend(node.children.iter().rev());
        let (Some(file), Some(target)) = (node.form_source(), node.target.as_deref()) else {
            continue;
        };
        let Some(body) = files.get(file) else {
            continue;
        };
        if !body.contains("NotImplementedError") {
            continue;
        }
        let functions = inspected.entry(file).or_insert_with(|| {
            hug_source::symbols_from_text(Path::new(file), body).unwrap_or_default()
        });
        let mut matches = functions.iter().filter(|s| s.name == target);
        if let Some(line) = matches.next().and_then(|s| s.placeholder_line) {
            if matches.next().is_none() {
                return Some(placeholder(file, target, line));
            }
        }
    }
    None
}

struct Review {
    flutter_page: Option<flutter::Page>,
    check_siblings: bool,
    unfinished: Option<String>,
    imports: Vec<libraries::Import>,
    target: usize,
    source: PathBuf,
    name: String,
    revision: String,
    kind: &'static str,
    page: bool,
    focus_node: Option<String>,
    page_context: Option<native::PageContext>,
    route: Option<String>,
    approval: String,
    issued: Instant,
}

impl Review {
    fn sign_in(&self) -> bool {
        self.page_context
            .as_ref()
            .is_some_and(|context| context.actor.is_some())
    }

    fn test_notice(&self, review: &str) -> String {
        match &self.unfinished {
            Some(note) => format!("{note} {review}"),
            None => review.to_owned(),
        }
    }

    fn describe(&self) -> Value {
        let file = self
            .flutter_page
            .as_ref()
            .and_then(|page| self.source.strip_prefix(&page.root).ok())
            .or_else(|| {
                env::current_dir()
                    .ok()
                    .and_then(|cwd| self.source.strip_prefix(cwd).ok())
            })
            .unwrap_or_else(|| Path::new(self.source.file_name().unwrap_or_default()));
        let mut description = json!({
            "target":self.target, "file": file.to_string_lossy(), "name": self.name,
            "kind":self.kind, "route":self.route,
        });
        if let Some(node) = &self.focus_node {
            description["focus_node"] = json!(node);
        }
        if self.kind == "native" || self.page_context.is_some() {
            description["sign_in"] = json!(self.sign_in());
        }
        if !self.imports.is_empty() {
            description["libraries"] = json!(self
                .imports
                .iter()
                .map(|item| &item.label)
                .collect::<Vec<_>>());
        }
        description
    }

    fn command(&self, hug: &Path) -> Result<Command, String> {
        let file = self
            .source
            .file_name()
            .and_then(|s| s.to_str())
            .ok_or(STALE)?;
        let mut cmd = child_command(
            hug,
            self.flutter_page
                .as_ref()
                .map(|p| p.root.as_path())
                .or_else(|| self.source.parent())
                .ok_or(STALE)?,
            self.kind == "native",
        )?;
        if matches!(self.kind, "flutter_native" | "flutter_web") {
            let desktop = self.kind == "flutter_native";
            if self.page {
                flutter::prefix(&mut cmd, desktop)?;
                self.flutter_page.as_ref().ok_or(STALE)?.append(
                    &mut cmd,
                    self.route.as_deref().ok_or(STALE)?,
                    self.sign_in(),
                    self.page_context.as_ref().ok_or(STALE)?.focus.as_ref(),
                );
            } else {
                flutter::command(&mut cmd, desktop, file, Some(&self.name))?;
            }
        } else if self.kind == "example" {
            cmd.arg("test").arg(format!("./{file}:{}", self.name));
        } else if self.kind == "native" {
            cmd.arg("ui");
            if self.page {
                let route = self.route.as_deref().ok_or(STALE)?;
                if route != "/" {
                    cmd.args(["--page", route]);
                }
                cmd.arg(format!("./{file}"));
                if self.sign_in() {
                    cmd.arg("--sign-in");
                }
            } else {
                cmd.arg(format!("./{file}:{}", self.name));
            }
        } else if self.kind == "dev" {
            cmd.args(["dev", &format!("./{file}")]);
        } else {
            cmd.args(["web", "--no-open"]);
            let target = if self.page {
                if let Some(route) = self.route.as_deref().filter(|path| *path != "/") {
                    cmd.args(["--page", route]);
                }
                format!("./{file}")
            } else {
                format!("./{file}:{}", self.name)
            };
            cmd.arg(target);
        }
        Ok(cmd)
    }
}

fn child_command(hug: &Path, directory: &Path, desktop: bool) -> Result<Command, String> {
    let (hug, python) = installation(hug)?;
    let mut cmd = Command::new(hug);
    cmd.current_dir(directory)
        .env_clear()
        .env("HUG_PYTHON", python)
        .stdin(Stdio::null())
        .stdout(Stdio::piped())
        .stderr(Stdio::null());
    if desktop {
        native::display(&mut cmd)?;
        cmd.stdout(Stdio::null());
    }
    #[cfg(unix)]
    {
        use std::os::unix::process::CommandExt;
        cmd.process_group(0);
    }
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        let root = system_root()?;
        if desktop {
            // PySide6 prepends its DLL directory to an existing PATH on
            // Windows. Start from System32 only, never the project or caller.
            cmd.env("PATH", root.join("System32"));
        }
        cmd.env("SystemRoot", root).creation_flags(0x200); // CREATE_NEW_PROCESS_GROUP
    }
    Ok(cmd)
}

// Never look up hug or Python on PATH or trust an interpreter override from
// the project. A venv's python may itself be a symlink. Preserve that path.
fn installation(hug: &Path) -> Result<(PathBuf, PathBuf), String> {
    let editor = env::current_exe().map_err(|_| INSTALL)?;
    let sibling = |name: &str| editor.with_file_name(format!("{name}{}", env::consts::EXE_SUFFIX));
    let expected = sibling("hug").canonicalize().map_err(|_| INSTALL)?;
    if !hug.is_absolute()
        || !hug.is_file()
        || hug.is_symlink()
        || hug.canonicalize().map_err(|_| INSTALL)? != expected
    {
        return Err(INSTALL.into());
    }
    let python = sibling("python");
    if !python.is_file() {
        return Err(INSTALL.into());
    }
    Ok((expected, python))
}

#[cfg(windows)]
fn system_root() -> Result<PathBuf, String> {
    env::var_os("SystemRoot")
        .map(PathBuf::from)
        .filter(|p| p.is_absolute() && p.join("System32/taskkill.exe").is_file())
        .ok_or_else(|| INSTALL.to_owned())
}

struct Running {
    id: String,
    child: Child,
    details: Value,
}

impl Running {
    fn launch(review: Review, hug: &Path) -> Result<Self, String> {
        if review.page && libraries::imports(&review.source, hug)? != review.imports {
            return Err(STALE.into());
        }
        let cmd = review.command(hug)?;
        let snapshot = Snapshot::read(&review.source)?;
        if version(&review.source, &snapshot, review.page)? != review.revision {
            return Err(STALE.into());
        }
        if let Some(page) = &review.flutter_page {
            page.verify()?;
        }
        if let Some(context) = &review.page_context {
            let current = native::page_context(
                &review.source,
                &review.name,
                review.route.as_deref().ok_or(STALE)?,
                &snapshot,
                review.focus_node.as_deref(),
            )?;
            if &current != context {
                return Err(STALE.into());
            }
        }
        if review.check_siblings {
            let bytes = snapshot.source_bytes()?;
            eligibility::standalone(
                &review.source,
                &review.name,
                std::str::from_utf8(&bytes).map_err(|_| STALE)?,
                true,
            )?;
        }
        Self::spawn(cmd, review.describe(), review.kind, review.route)
    }

    fn spawn(
        mut cmd: Command,
        details: Value,
        kind: &str,
        route: Option<String>,
    ) -> Result<Self, String> {
        let id = nonce()?;
        let start_error = match kind {
            "flutter_native" | "flutter_web" => flutter::FAILED,
            "native" => native::FAILED,
            _ => START,
        };
        let mut run = Self {
            id,
            child: cmd.spawn().map_err(|_| start_error)?,
            details,
        };
        run.details["running"] = json!(true);
        run.details["id"] = json!(run.id);
        // Native launch has no address or readiness message. Track process
        // lifetime only. The next status poll reports a failed startup.
        if matches!(kind, "native" | "flutter_native") {
            return Ok(run);
        }
        let output = run.child.stdout.take().ok_or(START)?;
        let (tx, rx) = mpsc::sync_channel(1);
        // hug web reports the selected page, while hug dev reports its root.
        // Accept only that exact path. Never navigate to arbitrary app output.
        let expected = if kind == "web" {
            route.as_deref().unwrap_or("/")
        } else {
            "/"
        }
        .to_owned();
        let private = kind == "flutter_web";
        thread::Builder::new()
            .spawn(move || {
                let mut reader = BufReader::new(output);
                let mut line = String::new();
                let reported = reader
                    .by_ref()
                    .take(if private {
                        96
                    } else {
                        64 + expected.len() as u64
                    })
                    .read_line(&mut line)
                    .ok()
                    .and_then(|_| {
                        if private {
                            flutter::link(&line)
                        } else {
                            address(&line, &expected)
                        }
                    });
                let _ = tx.send(reported);
                // Keep consuming stdout across reloads without retaining app logs.
                let _ = io::copy(&mut reader, &mut io::sink());
            })
            .map_err(|_| START)?;
        let mut url = rx
            .recv_timeout(START_LIMIT)
            .ok()
            .flatten()
            .ok_or(start_error)?;
        if !run.live()? {
            return Err(start_error.into());
        }
        if let Some(route) = route.filter(|_| kind == "dev") {
            url.push_str(&route[1..]);
        }
        run.details["url"] = json!(url);
        Ok(run)
    }

    fn live(&mut self) -> Result<bool, String> {
        self.child
            .try_wait()
            .map(|status| status.is_none())
            .map_err(|_| STOP.into())
    }

    fn stop(&mut self) -> Result<(), String> {
        if !self.live()? {
            return Ok(());
        }
        #[cfg(unix)]
        {
            use rustix::process::{kill_process_group, Pid, Signal};
            let group = Pid::from_child(&self.child);
            // Let hug drain in-flight work. Its development supervisor
            // also closes the private channel to its own Python worker.
            let _ = kill_process_group(group, Signal::INT);
            let deadline = Instant::now() + Duration::from_secs(3);
            while self.live()? {
                if Instant::now() >= deadline {
                    kill_process_group(group, Signal::KILL).map_err(|_| STOP)?;
                    break;
                }
                thread::sleep(Duration::from_millis(20));
            }
        }
        #[cfg(windows)]
        {
            // Include the venv redirector and the Python child.
            let status = Command::new(system_root()?.join("System32/taskkill.exe"))
                .args(["/T", "/F", "/PID", &self.child.id().to_string()])
                .stdout(Stdio::null())
                .stderr(Stdio::null())
                .status()
                .map_err(|_| STOP)?;
            if !status.success() && self.live()? {
                return Err(STOP.into());
            }
        }
        self.child.wait().map_err(|_| STOP)?;
        Ok(())
    }
}

impl Drop for Running {
    fn drop(&mut self) {
        let _ = self.stop();
    }
}

// The host supplies a default. Only the approved review selects a child.
#[derive(Clone, Copy, Deserialize, PartialEq)]
#[serde(rename_all = "snake_case")]
pub enum Surface {
    Native,
    Web,
    Dev,
    FlutterNative,
    FlutterWeb,
}

impl Surface {
    // Module and library runs attach different receipts to the same local
    // application launcher. Only the stored, reviewed surface selects it.
    fn form_command(self, hug: &Path, root: &Path) -> Result<Command, String> {
        let mut cmd = child_command(hug, root, self == Self::Native)?;
        self.form_args(&mut cmd)?;
        Ok(cmd)
    }

    fn form_args(self, cmd: &mut Command) -> Result<(), String> {
        match self {
            Self::Native => {
                cmd.arg("ui");
            }
            Self::Web => {
                cmd.args(["web", "--no-open"]);
            }
            Self::FlutterWeb | Self::FlutterNative => {
                flutter::prefix(cmd, self == Self::FlutterNative)?
            }
            Self::Dev => return Err(STALE.into()),
        }
        Ok(())
    }

    fn kind(self) -> &'static str {
        match self {
            Self::Native => "native",
            Self::Web => "web",
            Self::Dev => "dev",
            Self::FlutterNative => "flutter_native",
            Self::FlutterWeb => "flutter_web",
        }
    }
}

// The session mutex also serializes grouped saves with any launch.
pub struct Runner {
    default_surface: Surface,
    hug: PathBuf,
    review: Option<Review>,
    module: Option<adaptive::Approval>,
    browser: Option<browser::Approval>,
    example: Option<(Review, String)>,
    interfaces: Option<interfaces::Approval>,
    running: Option<Running>,
    library: Option<Box<libraries::Approval>>,
    inspection: Option<inspection::Approval>,
    inspected: Option<inspection::Receipt>,
}

impl Runner {
    pub fn new(hug: &Path) -> Self {
        Self {
            default_surface: Surface::Web,
            hug: hug.to_owned(),
            review: None,
            module: None,
            browser: None,
            example: None,
            interfaces: None,
            running: None,
            library: None,
            inspection: None,
            inspected: None,
        }
    }

    pub(crate) fn inspection_receipt(
        &self,
        token: &str,
        plan: &crate::library::Plan,
    ) -> Result<&[u8], String> {
        installation(&self.hug)?;
        self.inspected
            .as_ref()
            .ok_or("Inspect this signature first.")?
            .verified(token, plan)
    }
    pub fn native(hug: &Path) -> Self {
        Self {
            default_surface: Surface::Native,
            ..Self::new(hug)
        }
    }

    fn reap(&mut self) -> Result<(), String> {
        if let Some(run) = &mut self.running {
            if let Some(status) = run.child.try_wait().map_err(|_| STOP)? {
                let failure = match run.details["kind"].as_str() {
                    Some("native") => Some(native::FAILED),
                    Some("flutter_native" | "flutter_web") => Some(flutter::FAILED),
                    _ => None,
                };
                self.running = None;
                if let Some(message) = failure.filter(|_| !status.success()) {
                    return Err(message.into());
                }
            }
        }
        Ok(())
    }

    pub fn review_local(
        &mut self,
        target: usize,
        source: &Path,
        name: &str,
        revision: &str,
        surface: Option<Surface>,
        local: (Option<String>, Option<&Path>),
    ) -> Result<Value, String> {
        self.review(target, source, name, revision, surface, Some(local))
    }

    // Example and interface tests use separate review paths. A live Run
    // supplies its trusted discovery scope, never one chosen by a client.
    fn review(
        &mut self,
        target: usize,
        source: &Path,
        name: &str,
        revision: &str,
        surface: Option<Surface>,
        local: Option<(Option<String>, Option<&Path>)>,
    ) -> Result<Value, String> {
        let standalone = local.is_some();
        let (focus_node, root) = local.unwrap_or_default();
        let directory = root.is_some();
        self.reap()?;
        if self.running.is_some() {
            return Err("Stop the current application before starting another.".into());
        }
        self.module = None;
        self.browser = None;
        self.review = None;
        self.example = None;
        self.interfaces = None;
        installation(&self.hug)?;
        let snapshot = Snapshot::read(source)?;
        let file = source.file_name().and_then(|s| s.to_str()).ok_or(STALE)?;
        if file.contains([':', '\\']) || file.chars().any(char::is_control) {
            return Err("Choose a conventional Python file name before running it.".into());
        }
        let symbol =
            hug_source::resolve(source.parent().ok_or(STALE)?, &format!("./{file}:{name}"))
                .map_err(|_| STALE)?;
        if symbol.path != source || !symbol.public {
            return Err(STALE.into());
        }
        let surfaces = &symbol.authored_surfaces;
        let page = surfaces.contains(&"page");
        if version(source, &snapshot, page)? != revision {
            return Err(STALE.into());
        }
        let surface = surface.unwrap_or(self.default_surface);
        let native = surface == Surface::Native;
        let flutter = matches!(surface, Surface::FlutterNative | Surface::FlutterWeb);
        if flutter && (!flutter::valid_file(file) || (!page && !surfaces.is_empty())) {
            return Err("Flutter Run needs a public function or root page in a local Python module. Check the file name and registrations.".into());
        }
        let kind = if page {
            surface.kind()
        } else if surfaces.contains(&"ui") {
            if native {
                return Err("This function has a registered web form. Choose the web run to preserve its route and access checks.".into());
            }
            "dev"
        } else if surface == Surface::Dev {
            return Err("Live reload requires a registered page or form.".into());
        } else if surfaces.is_empty() {
            // A shadowed module binding can hide a decorator from the symbol
            // inventory even when page or route discovery sees its registration.
            let bytes = snapshot.source_bytes()?;
            let text = std::str::from_utf8(&bytes).map_err(|_| STALE)?;
            if !hug_author::routes::inspect("application", text)
                .is_ok_and(|claims| claims.iter().all(|r| r.name != name))
                || hug_source::pages_from_text(source, text)
                    .is_ok_and(|pages| pages.iter().any(|p| p.name == name))
            {
                return Err("Cannot verify a standalone function. Review the application’s imports and route registrations in Python.".into());
            }
            if standalone {
                if symbol.has_private_input {
                    return Err("This function has private inputs. Open its authored application to preserve provider bindings.".into());
                }
                eligibility::standalone(source, name, text, directory)?;
            }
            let selected = hug_source::selected_text(&symbol);
            hug_render::preview::candidate(&selected, snapshot.toml()).map_err(|_| STALE)?;
            surface.kind()
        } else {
            return Err("This function has authored bindings without a visual interface. Use its registered interface.".into());
        };
        let flutter_page = if page && flutter {
            Some(flutter::Page::review(
                root.or_else(|| source.parent()).ok_or(STALE)?,
                source,
            )?)
        } else {
            None
        };
        let route = if page {
            let path = hug_source::pages(source)
                .map_err(|_| STALE)?
                .into_iter()
                .find(|page| page.name == name)
                .and_then(|page| page.route)
                .filter(|path| safe_route(path) && hug_source::literal_route(path))
                .ok_or("No concrete page address could be verified. Check the route in Python and use hug dev separately.")?;
            Some(path)
        } else if surfaces.contains(&"ui") {
            let routes = crate::editor::form_routes(&symbol, &snapshot)?;
            match routes.as_slice() {
                [route] if safe_route(&route.path) => Some(route.path.clone()),
                _ => return Err("No single registered form route could be verified. Review the routes in Python and start hug dev separately.".into()),
            }
        } else {
            None
        };
        // A placeholder is a source fact, independent of this editor's undo
        // history. It never authorizes a handoff or a change to the function.
        let unfinished = if page {
            page_placeholder(source, name, &snapshot, revision)
        } else {
            symbol
                .placeholder_line
                .map(|line| placeholder(file, name, line))
        };
        if version(source, &Snapshot::read(source)?, page)? != revision {
            return Err(STALE.into());
        }
        if focus_node.is_some() && (!flutter || !page) {
            return Err(STALE.into());
        }
        let page_context = if (native || flutter) && page {
            let context = native::page_context(
                source,
                name,
                route.as_deref().ok_or(STALE)?,
                &snapshot,
                focus_node.as_deref(),
            )?;
            if context.revision != revision {
                return Err(STALE.into());
            }
            Some(context)
        } else {
            None
        };
        let review = Review {
            flutter_page,
            check_siblings: directory && surfaces.is_empty(),
            unfinished,
            imports: if page {
                libraries::imports(source, &self.hug)?
            } else {
                Vec::new()
            },
            target,
            source: source.into(),
            name: name.into(),
            revision: revision.into(),
            kind,
            page,
            focus_node,
            page_context,
            route,
            approval: nonce()?,
            issued: Instant::now(),
        };
        let mut response = review.describe();
        // Scope details belong only to the requesting review, not the
        // shared running status visible after switching pages.
        if let Some(context) = &review.page_context {
            response["page_context"] = json!(context);
        }
        if let Some(note) = &review.unfinished {
            response["unfinished"] = json!(note);
        }
        response["approval"] = json!(review.approval);
        self.review = Some(review);
        Ok(response)
    }

    // A refreshed catalog is shared by all tabs. Keep a pending approval
    // only while its exact target is continuously available. A running
    // process has its own id and remains stoppable after scope changes.
    pub fn retain_review(&mut self, visible: impl Fn(usize) -> bool) {
        self.module = None;
        self.browser = None;
        if self
            .interfaces
            .as_ref()
            .is_some_and(|a| !visible(a.review.target))
        {
            self.interfaces = None;
        }
        if self
            .example
            .as_ref()
            .is_some_and(|(review, _)| !visible(review.target))
        {
            self.example = None;
        }
        if self
            .review
            .as_ref()
            .is_some_and(|review| !visible(review.target))
        {
            self.review = None;
        }
    }

    pub fn start(
        &mut self,
        target: usize,
        revision: &str,
        approval: &str,
        trust: bool,
    ) -> Result<Value, String> {
        self.reap()?;
        let review = self.review.take().ok_or(STALE)?;
        if !trust
            || review.target != target
            || review.revision != revision
            || review.approval != approval
            || review.issued.elapsed() >= TTL
            || self.running.is_some()
        {
            return Err(STALE.into());
        }
        let run = Running::launch(review, &self.hug)?;
        let result = run.details.clone();
        self.running = Some(run);
        Ok(result)
    }

    pub fn status(&mut self) -> Result<Value, String> {
        self.reap()?;
        Ok(self
            .running
            .as_ref()
            .map(|run| run.details.clone())
            .unwrap_or(json!({"running":false})))
    }

    pub fn stop(&mut self, id: &str) -> Result<Value, String> {
        self.reap()?;
        let run = self
            .running
            .as_mut()
            .filter(|run| run.id == id)
            .ok_or("The selected run is no longer active. Check its status.")?;
        run.stop()?;
        self.running = None;
        Ok(json!({"running":false}))
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn reviewed_forms_keep_the_renderer_and_disallow_live_reload() {
        for (surface, expected) in [
            (Surface::FlutterWeb, vec!["web", "--flutter", "--no-open"]),
            (Surface::Web, vec!["web", "--no-open"]),
            (Surface::Native, vec!["ui"]),
        ] {
            let mut cmd = Command::new("hug");
            surface.form_args(&mut cmd).unwrap();
            assert!(cmd.get_args().eq(expected));
        }
        assert!(Surface::Dev.form_args(&mut Command::new("hug")).is_err());
    }

    #[test]
    fn accept_only_explicit_loopback_addresses() {
        for bad in [
            "https://127.0.0.1:1234/\n",
            "http://127.0.0.1:1234@elsewhere/\n",
            "http://127.0.0.1:1234/?secret\n",
            "http://127.0.0.1:1234/other\n",
            "http://127.0.0.1:1234/",
            "http://127.0.0.1:443/\n",
            "http://127.0.0.1:07777/\n",
            "http://127.0.0.1:65536/\n",
            "http://0.0.0.0:3315/\n",
        ] {
            assert!(address(bad, "/").is_none());
        }
        assert_eq!(
            address("http://127.0.0.1:52431/\r\n", "/").unwrap(),
            "http://127.0.0.1:52431/"
        );
        for bad in [
            "//other",
            "/../route",
            "/%3F",
            r"/\host",
            "/quote?token",
            "/a#b",
            "",
        ] {
            assert!(!safe_route(bad));
        }
        assert!(address("http://127.0.0.1:52431/quotes\n", "/quotes").is_some());
        assert!(address("http://127.0.0.1:52431/other/quotes\n", "/quotes").is_none());
        assert!(address("http://127.0.0.1:52431/\n", "/quotes").is_none());
        assert!(safe_route("/"));
        assert!(safe_route("/quotes/box-size"));
    }

    fn pending() -> Runner {
        let mut runner = Runner::new(Path::new("unavailable"));
        runner.review = Some(Review {
            flutter_page: None,
            check_siblings: false,
            unfinished: None,
            imports: Vec::new(),
            target: 0,
            source: "never.py".into(),
            name: "quote".to_owned(),
            revision: "revision".to_owned(),
            kind: "web",
            page: false,
            focus_node: None,
            page_context: None,
            route: None,
            approval: "approval".to_owned(),
            issued: Instant::now(),
        });
        runner
    }

    #[test]
    fn retiring_a_selection_expires_only_its_own_pending_approval() {
        let mut runner = pending();
        runner.retain_review(|id| id != 1);
        assert!(runner.review.is_some());
        runner.retain_review(|id| id != 0);
        runner.retain_review(|_| true);
        assert!(runner.review.is_none());
        assert_eq!(
            runner.start(0, "revision", "approval", true).unwrap_err(),
            STALE
        );
    }

    #[test]
    fn old_review_cannot_reach_a_command() {
        let mut runner = pending();
        runner.review.as_mut().unwrap().issued = Instant::now() - TTL;
        assert_eq!(
            runner.start(0, "revision", "approval", true).unwrap_err(),
            STALE
        );
        assert!(runner.review.is_none());
    }
}
