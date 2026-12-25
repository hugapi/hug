//! Supervise one pinned development file. Only the worker serves requests.
use std::{
    fs, io,
    net::TcpListener,
    path::Path,
    process::{Child, Command, Stdio},
    time::{Duration, Instant},
};
use tokio::time::sleep;

const POLL: Duration = Duration::from_millis(40);
const DRAIN: Duration = Duration::from_secs(2);

fn source(path: &Path) -> Result<Vec<u8>, String> {
    let diagnostic = |e: io::Error| format!("{}: {e}", path.display());
    let file = fs::symlink_metadata(path).map_err(diagnostic)?;
    if !file.is_file() || path.canonicalize().map_err(diagnostic)? != path {
        return Err(format!("Restore {} without symlinks.", path.display()));
    }
    fs::read(path).map_err(diagnostic)
}

fn start(mut command: Command, port: u16) -> Result<Child, String> {
    // Let the supervisor handle terminal interrupts. Closing this private pipe
    // also requests graceful shutdown if the supervisor unexpectedly exits.
    #[cfg(unix)]
    {
        use std::os::unix::process::CommandExt;
        command.process_group(0);
    }
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        const CREATE_NEW_PROCESS_GROUP: u32 = 0x200;
        command.creation_flags(CREATE_NEW_PROCESS_GROUP);
    }
    command
        .env("HUG_INTERNAL_PORT", port.to_string())
        .stdin(Stdio::piped())
        .spawn()
        .map_err(|e| {
            format!(
                "Cannot run {}: {e}",
                command.get_program().to_string_lossy()
            )
        })
}

async fn drain(mut worker: Child) -> io::Result<()> {
    drop(worker.stdin.take());
    let deadline = Instant::now() + DRAIN;
    while worker.try_wait()?.is_none() {
        if Instant::now() >= deadline {
            eprintln!("hug: worker did not drain in 2 seconds. Stopping it. Check pending writes.");
            // A Windows venv may launch the interpreter through a redirector.
            #[cfg(windows)]
            {
                let system = std::env::var_os("SystemRoot")
                    .ok_or_else(|| io::Error::other("Missing SystemRoot"))?;
                let status = Command::new(Path::new(&system).join("System32/taskkill.exe"))
                    .args(["/T", "/F", "/PID", &worker.id().to_string()])
                    .stdout(Stdio::null())
                    .status()?;
                if !status.success() && worker.try_wait()?.is_none() {
                    return Err(io::Error::other("Could not stop the worker process tree"));
                }
            }
            #[cfg(unix)]
            worker.kill()?;
            worker.wait()?;
            break;
        }
        sleep(Duration::from_millis(10)).await;
    }
    Ok(())
}

pub fn supervise(
    path: &Path,
    mut launch: impl FnMut() -> Result<Command, String>,
) -> Result<u8, String> {
    let runtime = tokio::runtime::Builder::new_current_thread()
        .enable_all()
        .build()
        .map_err(|e| e.to_string())?;
    runtime
        .block_on(async {
            #[cfg(unix)]
            let (mut interrupt, mut terminate) = {
                use tokio::signal::unix::{signal, SignalKind};
                (
                    signal(SignalKind::interrupt())?,
                    signal(SignalKind::terminate())?,
                )
            };
            #[cfg(windows)]
            let (mut interrupt, mut terminate) = {
                use tokio::signal::windows::{ctrl_break, ctrl_c};
                (ctrl_c()?, ctrl_break()?)
            };
            let port = TcpListener::bind(("127.0.0.1", 0))?.local_addr()?.port();
            let mut previous = None;
            let mut worker: Option<Child> = None;
            loop {
                tokio::select! {
                    biased;
                    _ = interrupt.recv() => break,
                    _ = terminate.recv() => break,
                    _ = sleep(if previous.is_none() { Duration::ZERO } else { POLL }) => {}
                }
                if let Some(child) = &mut worker {
                    if let Some(status) = child.try_wait()? {
                        eprintln!(
                            "hug: {}: worker exited ({status}). Unavailable until edited.",
                            path.display()
                        );
                        worker = None;
                    }
                }
                let current = source(path);
                if previous.as_ref() == Some(&current) {
                    continue;
                }
                if let Some(child) = worker.take() {
                    eprintln!(
                        "hug: {} changed. Unavailable during reload.",
                        path.display()
                    );
                    drain(child).await?;
                    // Honor interrupts and pick up any edits made while draining.
                    previous = None;
                    continue;
                }
                let next = current
                    .as_ref()
                    .map_err(Clone::clone)
                    .and_then(|_| launch());
                if source(path) != current {
                    previous = None;
                    continue;
                }
                previous = Some(current);
                match next.and_then(|command| start(command, port)) {
                    Ok(child) => worker = Some(child),
                    Err(e) => eprintln!("hug: {e} Unavailable until edited."),
                }
            }
            if let Some(child) = worker {
                drain(child).await?;
            }
            Ok::<_, io::Error>(0)
        })
        .map_err(|e| format!("Cannot supervise {}: {e}", path.display()))
}
