//! Explicitly trusted local runs. Neither a draft nor an opened project
//! authorizes an import. The browser never supplies a path or flags.
mod adaptive;
mod browser;
mod eligibility;
mod focus;
pub(crate) use focus::{numeric_focus, Focus};
mod examples;
mod flutter;
mod inspection;
mod interfaces;
mod libraries;
mod native;
mod receipt;
mod terminal;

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

#[derive(Default)]
pub(crate) struct Local<'a> {
    pub sections: std::collections::BTreeSet<String>,
    pub root: Option<&'a Path>,
    pub focus_node: Option<String>,
    pub page_param: Option<String>,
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

    fn approval_details(&self) -> Value {
        let mut response = self.describe();
        // Scope details belong only to the requesting review, not the
        // shared running status visible after switching pages.
        if let Some(context) = &self.page_context {
            response["page_context"] = json!(context);
            if let Some(id) = &context.numeric {
                response["page_template"] = json!(self.route);
                response["page_parameter"] = json!(id.parameter);
                response["page_param"] = json!(id.value);
                response["route"] = json!(id.route);
            }
        }
        if let Some(note) = &self.unfinished {
            response["unfinished"] = json!(note);
        }
        response["approval"] = json!(self.approval);
        response
    }

    fn command(&self, hug: &Path) -> Result<Command, String> {
        let file = self
            .source
            .file_name()
            .and_then(|s| s.to_str())
            .ok_or(STALE)?;
        if self.kind == "terminal" {
            let page = self.flutter_page.as_ref().ok_or(STALE)?;
            let mut cmd = terminal::command(hug, &page.root)?;
            page.append(
                &mut cmd,
                self.route.as_deref().ok_or(STALE)?,
                false,
                None,
                None,
            );
            return Ok(cmd);
        }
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
                let context = self.page_context.as_ref().ok_or(STALE)?;
                self.flutter_page.as_ref().ok_or(STALE)?.append(
                    &mut cmd,
                    self.route.as_deref().ok_or(STALE)?,
                    self.sign_in(),
                    context.focus.as_ref(),
                    context.numeric.as_ref(),
                );
            } else {
                flutter::command(&mut cmd, desktop, file, Some(&self.name))?;
            }
        } else if self.kind == "example" {
            cmd.arg("test").arg(format!("./{file}:{}", self.name));
        } else if self.kind == "native" {
            cmd.args(["ui", "--qt"]);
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
            cmd.args(["web", "--html", "--no-open"]);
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
                context.numeric.as_ref().map(|id| id.value.as_str()),
            )?;
            if &current != context {
                return Err(STALE.into());
            }
            if let Some(page) = &review.flutter_page {
                page.verify_numeric(
                    hug,
                    &review.name,
                    review.route.as_deref().ok_or(STALE)?,
                    context,
                )?;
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
            "terminal" => terminal::FAILED,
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
        if matches!(kind, "native" | "flutter_native" | "terminal") {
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
    Terminal,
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
                cmd.args(["ui", "--qt"]);
            }
            Self::Web => {
                cmd.args(["web", "--html", "--no-open"]);
            }
            Self::FlutterWeb | Self::FlutterNative => {
                flutter::prefix(cmd, self == Self::FlutterNative)?
            }
            Self::Dev | Self::Terminal => return Err(STALE.into()),
        }
        Ok(())
    }

    fn kind(self) -> &'static str {
        match self {
            Self::Native => "native",
            Self::Web => "web",
            Self::Dev => "dev",
            Self::Terminal => "terminal",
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
                    Some("terminal") => Some(terminal::FAILED),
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
        local: Local<'_>,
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
        local: Option<Local<'_>>,
    ) -> Result<Value, String> {
        let standalone = local.is_some();
        let Local {
            sections,
            focus_node,
            root,
            page_param,
        } = local.unwrap_or_default();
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
        let terminal = surface == Surface::Terminal;
        if terminal {
            if !standalone
                || !page
                || page_param.is_some()
                || focus_node.is_some()
                || !flutter::valid_file(file)
            {
                return Err(terminal::PAGE.into());
            }
            terminal::available()?;
        }
        let native = surface == Surface::Native;
        let flutter = matches!(surface, Surface::FlutterNative | Surface::FlutterWeb);
        if (focus_node.is_some() || page_param.is_some()) && (!flutter || !page) {
            return Err(STALE.into());
        }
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
        let flutter_page = if page && (flutter || terminal) {
            Some(flutter::Page::review(
                root.or_else(|| source.parent()).ok_or(STALE)?,
                source,
            )?)
        } else {
            None
        };
        let route = if page {
            let bytes = snapshot.source_bytes()?;
            let path = hug_source::pages_from_text(source, std::str::from_utf8(&bytes).map_err(|_| STALE)?)
                .map_err(|_| STALE)?
                .into_iter()
                .find(|page| page.name == name)
                .and_then(|page| page.route)
                .filter(|path| page_param.is_some() || (safe_route(path) && hug_source::literal_route(path)))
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
        let page_context = if (native || flutter || terminal) && page {
            let context = native::page_context(
                source,
                name,
                route.as_deref().ok_or(STALE)?,
                &snapshot,
                focus_node.as_deref(),
                page_param.as_deref(),
            )?;
            if context
                .focus
                .as_ref()
                .is_some_and(|p| !p.in_scope(&sections))
            {
                return Err(
                    "Open the full module to run a component inside a shared section.".into(),
                );
            }
            if terminal && context.actor.is_some() {
                return Err(terminal::PAGE.into());
            }
            if context.revision != revision {
                return Err(STALE.into());
            }
            if let Some(page) = &flutter_page {
                page.verify_numeric(&self.hug, name, route.as_deref().ok_or(STALE)?, &context)?;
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
        let response = review.approval_details();
        self.review = Some(review);
        Ok(response)
    }

    // A refreshed catalog is shared by all tabs. Keep a pending approval
    // only while its target and any required section stay visible. A running
    // process has its own id and remains stoppable after scope changes.
    pub fn retain_review(&mut self, visible: impl Fn(usize, Option<&str>) -> bool) {
        self.module = None;
        self.browser = None;
        if self
            .interfaces
            .as_ref()
            .is_some_and(|a| !visible(a.review.target, None))
        {
            self.interfaces = None;
        }
        if self
            .example
            .as_ref()
            .is_some_and(|(review, _)| !visible(review.target, None))
        {
            self.example = None;
        }
        if self.review.as_ref().is_some_and(|review| {
            let helper = review
                .page_context
                .as_ref()
                .and_then(|context| context.focus.as_ref())
                .and_then(focus::Placement::required_section);
            !visible(review.target, helper)
        }) {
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
            (Surface::Web, vec!["web", "--html", "--no-open"]),
            (Surface::Native, vec!["ui", "--qt"]),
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

    const TEMPLATE: &str = "/books/{book_id}";
    const BOOK: &str = "import hug
@hug.page('/books/{book_id}')
def book(book_id: int):
    return hug.column(hug.heading('Details'), hug.text(str(book_id)))
";

    #[test]
    fn numeric_id_belongs_to_one_review_only() {
        let request = json!({"op":"runreview", "target":0, "revision":"v",
            "surface":"flutter_web", "page_param":"7"});
        assert!(serde_json::from_value::<crate::editor::Action>(request.clone()).is_ok());
        for invalid in [json!(7), json!({"book_id":"7"}), json!(["7"])] {
            let mut bad = request.clone();
            bad["page_param"] = invalid;
            assert!(serde_json::from_value::<crate::editor::Action>(bad).is_err());
        }
        assert!(serde_json::from_value::<crate::editor::Action>(json!({
            "op":"run", "target":0, "revision":"v", "approval":"ticket",
            "trust":true, "page_param":"8"
        }))
        .is_err());

        let dir = tempfile::tempdir().unwrap();
        let root = dir.path().canonicalize().unwrap();
        let file = root.join("app.py");
        std::fs::write(&file, BOOK).unwrap();
        let snapshot = Snapshot::read(&file).unwrap();
        let page = flutter::Page::review(&root, &file).unwrap();
        for value in ["0", "7", "2147483647"] {
            let context =
                native::page_context(&file, "book", TEMPLATE, &snapshot, None, Some(value))
                    .unwrap();
            assert!(context.actor.is_none() && context.focus.is_none());
            let mut cmd = Command::new("hug");
            page.append(&mut cmd, TEMPLATE, false, None, context.numeric.as_ref());
            let args = cmd.get_args().collect::<Vec<_>>();
            assert_eq!(args[0], "--project-review");
            assert!(!args[1].is_empty());
            assert_eq!(
                &args[2..],
                [
                    "--page",
                    TEMPLATE,
                    "--page-param",
                    &format!("book_id={value}"),
                    "app.py"
                ]
            );
            let mut review = pending().review.unwrap();
            review.route = Some(TEMPLATE.into());
            review.page_context = Some(context);
            let response = review.approval_details();
            assert_eq!(response["page_template"], TEMPLATE);
            assert_eq!(response["page_parameter"], "book_id");
            assert_eq!(response["page_param"], value);
            assert_eq!(response["route"], format!("/books/{value}"));
            assert!(response["page_context"].get("numeric").is_none());
            let status = review.describe();
            assert_eq!(status["route"], TEMPLATE);
            assert!(status.get("page_param").is_none());
            assert!(status.get("page_context").is_none());
        }
        std::fs::write(&file, BOOK.replace("book_id: int", "book_id: str")).unwrap();
        assert!(page.verify().is_err());
    }

    #[test]
    fn numeric_focus_binds_the_exact_value_and_visible_component_together() {
        let dir = tempfile::tempdir().unwrap();
        let root = dir.path().canonicalize().unwrap();
        let file = root.join("app.py");
        let app = r#"import hug
raise AssertionError("no imports")
def annotate(note: str) -> str: return note
@hug.page('/books/{book_id}')
def book(book_id: int):
    return hug.column(hug.heading('Reading notes'), hug.form(annotate, key='review'), hug.text(str(book_id)), hug.text('Static'))
"#;
        std::fs::write(&file, app).unwrap();
        let snapshot = Snapshot::read(&file).unwrap();
        let page = flutter::Page::review(&root, &file).unwrap();
        let doc = pages::describe(&file, "book", &snapshot).unwrap().unwrap();
        assert_eq!(doc["numeric_focus"], json!(["0.0", "0.1", "0.3"]));
        let context = |address, value| {
            native::page_context(&file, "book", TEMPLATE, &snapshot, Some(address), value)
        };
        for (address, node, args) in [
            ("0.0", "0.0", vec![]),
            ("0.1", "0.1", vec![]),
            ("0.1/action", "0.1", vec!["--focus-action"]),
            ("0.1/result", "0.1", vec!["--focus-result"]),
            ("0.1/field/note", "0.1", vec!["--focus-field", "note"]),
            ("0.3", "0.3", vec![]),
        ] {
            let ctx = context(address, Some("7")).unwrap();
            assert_ne!(context(address, Some("8")).unwrap(), ctx);
            assert!(context(address, None).is_err());
            assert!(context(address, Some("07")).is_err());
            let mut cmd = Command::new("hug");
            page.append(
                &mut cmd,
                TEMPLATE,
                false,
                ctx.focus.as_ref(),
                ctx.numeric.as_ref(),
            );
            assert!(cmd.get_args().skip(2).eq([
                "--page",
                TEMPLATE,
                "--page-param",
                "book_id=7",
                "--focus-node",
                node
            ]
            .into_iter()
            .chain(args)
            .chain(["app.py"])));
        }
        for address in [
            "0",
            "0.2",
            "0.2/action",
            "0.1/field/book_id",
            "0.1/field/_actor",
            "0.0/action",
            "0.01",
            "0.1.0",
            "0.4",
        ] {
            assert!(context(address, Some("7")).is_err(), "{address}");
        }
        let mut prior = doc.clone();
        prior.as_object_mut().unwrap().remove("numeric_focus");
        assert!(focus::placement(&prior, "0.1/field/note").is_err());
        let mut r = pending().review.unwrap();
        r.route = Some(TEMPLATE.into());
        r.focus_node = Some("0.1/field/note".into());
        r.page_context = Some(context("0.1/field/note", Some("7")).unwrap());
        let data = r.approval_details();
        assert_eq!(data["route"], "/books/7");
        assert_eq!(data["focus_node"], "0.1/field/note");
        assert_eq!(data["page_context"]["focus"]["key"], "review");
        assert_eq!(data["page_context"]["focus"]["field"], "note");
        assert!(r.describe().get("page_param").is_none());
        assert_eq!(r.describe()["route"], TEMPLATE);
        for denied in [
            app.replace(", key='review'", ""),
            app.replace("note: str", "note: str, *, _actor: str"),
            app.replace("note: str", "note: Unknown"),
            app.replace(
                "def annotate(note: str) -> str: return note",
                "from other import annotate",
            ),
        ] {
            std::fs::write(&file, denied).unwrap();
            assert!(context("0.1", Some("7")).is_err());
            assert!(page.verify().is_err());
            assert!(native::page_context(
                &file,
                "book",
                TEMPLATE,
                &Snapshot::read(&file).unwrap(),
                Some("0.1"),
                Some("7")
            )
            .is_err());
        }
    }

    #[test]
    fn numeric_review_requires_an_unambiguous_unguarded_page_and_verified_focus() {
        let dir = tempfile::tempdir().unwrap();
        let file = dir.path().canonicalize().unwrap().join("app.py");
        let review = |source: &str, route: &str, focus: Option<&str>, value: Option<&str>| {
            std::fs::write(&file, source).unwrap();
            native::page_context(
                &file,
                "book",
                route,
                &Snapshot::read(&file).unwrap(),
                focus,
                value,
            )
        };
        for value in [
            None,
            Some("-1"),
            Some("+7"),
            Some("07"),
            Some("2147483648"),
            Some(""),
            Some("book_id=7"),
            Some("7/8"),
            Some("7 --sign-in"),
        ] {
            assert!(review(BOOK, TEMPLATE, None, value).is_err());
        }
        assert!(review(BOOK, TEMPLATE, Some("0.0"), Some("7")).is_ok());
        assert!(review(BOOK, TEMPLATE, Some("0.1"), Some("7")).is_err());
        let literal = BOOK.replace(TEMPLATE, "/books").replace("book_id: int", "");
        assert!(review(&literal, "/books", None, Some("7")).is_err());
        for invalid in [
            BOOK.replace("book_id: int", "book_id: str"),
            BOOK.replace("book_id: int", "book_id: int, extra: int"),
            BOOK.replace("hug.column(", "unknown("),
            BOOK.replace("}')", "}', provide={'_actor': identify})"),
            format!("{BOOK}@hug.get('/books/2')\ndef duplicate(): return 0\n"),
        ] {
            assert!(
                review(&invalid, TEMPLATE, None, Some("7")).is_err(),
                "{invalid}"
            );
        }
    }

    #[test]
    fn pending_expanded_focus_expires_when_the_helper_leaves_scope() {
        use crate::editor::{Action, Project};
        use std::{fs, sync::Mutex};
        let dir = tempfile::tempdir().unwrap();
        let file = dir.path().canonicalize().unwrap().join("app.py");
        let source = r#"import hug

def send(note: str) -> str: return note
def note_form():
    return hug.column(hug.heading("New"), hug.form(send, key="review"))

@hug.page("/desk")
def desk():
    return hug.column(hug.heading("Notes"), note_form())
"#;
        fs::write(&file, source).unwrap();
        let focus = "0.1.1/field/note";
        let context = || {
            native::page_context(
                &file,
                "desk",
                "/desk",
                &Snapshot::read(&file).unwrap(),
                Some(focus),
                None,
            )
            .unwrap()
        };
        let expected = context();
        for action in [Action::Rescan {}, Action::Actors] {
            let project = Project::file(&file).unwrap();
            let runner = Mutex::new(pending());
            let catalog = project.handle(Action::Project, &runner).unwrap();
            let target = catalog["targets"]
                .as_array()
                .unwrap()
                .iter()
                .position(|item| item["name"] == "desk")
                .unwrap();
            {
                let mut guard = runner.lock().unwrap();
                let review = guard.review.as_mut().unwrap();
                review.target = target;
                review.source = file.clone();
                review.page = true;
                review.kind = "flutter_web";
                review.route = Some("/desk".into());
                review.flutter_page =
                    Some(flutter::Page::review(file.parent().unwrap(), &file).unwrap());
                review.name = "desk".into();
                review.revision = expected.revision.clone();
                review.focus_node = Some(focus.into());
                review.page_context = Some(context());
            }
            project.handle(Action::Rescan {}, &runner).unwrap();
            assert!(runner.lock().unwrap().review.is_some());
            fs::write(&file, source.replace("note_form", "other_form")).unwrap();
            let changed = project.handle(action, &runner).unwrap();
            assert_eq!(changed["targets"][target]["removed"], false);
            fs::write(&file, source).unwrap();
            assert_eq!(context(), expected);
            assert!(runner.lock().unwrap().review.is_none());
            project.handle(Action::Rescan {}, &runner).unwrap();
            assert_eq!(
                runner
                    .lock()
                    .unwrap()
                    .start(target, &expected.revision, "approval", true)
                    .unwrap_err(),
                STALE
            );
        }
    }

    #[test]
    fn retiring_a_selection_expires_only_its_own_pending_approval() {
        let mut runner = pending();
        runner.retain_review(|id, _| id != 1);
        assert!(runner.review.is_some());
        runner.retain_review(|id, _| id != 0);
        runner.retain_review(|_, _| true);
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
