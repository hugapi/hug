//! Supervise one pinned development file. Only the active worker invokes Python.
mod endpoint;
#[cfg(unix)]
mod unavailable;
mod watch;
use endpoint::{Endpoint, Worker};
use std::{
    io,
    path::Path,
    process::Command,
    time::{Duration, Instant},
};
use tokio::time::{sleep, sleep_until};

const POLL: Duration = Duration::from_millis(40);
const DRAIN: Duration = Duration::from_secs(2);

async fn drain(worker: Worker) -> io::Result<()> {
    let mut worker = worker.stop();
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
                    .stdout(std::process::Stdio::null())
                    .status()?;
                if !status.success() && worker.try_wait()?.is_none() {
                    return Err(io::Error::other("Could not stop the worker process tree"));
                }
            }
            #[cfg(unix)]
            {
                use rustix::process::{getpgid, kill_process_group, Pid, Signal};

                // Endpoint::start creates a dedicated group with process_group(0).
                // Check its leader while we still own the unreaped child. Never
                // signal a group looked up after wait, or a different group.
                let pid = Pid::from_child(&worker);
                // A negative PID of -1 would broadcast instead of targeting a group.
                if pid == Pid::INIT
                    || getpgid(Some(pid)) != Ok(pid)
                    || kill_process_group(pid, Signal::KILL).is_err()
                {
                    worker.kill()?;
                }
            }
            worker.wait()?;
            break;
        }
        sleep(Duration::from_millis(2)).await;
    }
    Ok(())
}

pub fn supervise(
    path: &Path,
    filters: &crate::project::Filters,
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
            let mut endpoint = Endpoint::bind()?;
            endpoint.pause()?;
            if path.is_dir() {
                // The supervisor owns the address even before the first .py file.
                println!("http://127.0.0.1:{}/", endpoint.port());
            }
            let mut previous: Option<watch::Snapshot> = None;
            let mut verified = Instant::now();
            let mut worker: Option<Worker> = None;
            let mut next_poll = tokio::time::Instant::now();
            loop {
                let ready = tokio::select! {
                    biased;
                    _ = interrupt.recv() => break,
                    _ = terminate.recv() => break,
                    ready = endpoint::ready(&mut worker) => ready,
                    _ = sleep_until(next_poll) => {
                        next_poll = tokio::time::Instant::now() + POLL;
                        false
                    },
                };
                if let Some(child) = &mut worker {
                    if let Some(status) = child.child.try_wait()? {
                        endpoint.pause()?;
                        eprintln!(
                            "hug: {}: worker exited ({status}). Unavailable until edited.",
                            path.display()
                        );
                        worker = None;
                    }
                }
                // Poll cheap metadata first. Also compare bytes periodically
                // for coarse timestamps, and always before granting readiness.
                if !ready
                    && verified.elapsed() < Duration::from_secs(1)
                    && matches!(&previous, Some(Ok(graph)) if graph.unchanged(path))
                {
                    continue;
                }
                // Scan for a grouped save only before launch or handoff,
                // keeping ordinary idle polls independent of directory size.
                let current = if worker.is_none() || ready {
                    watch::check_recovery(path)
                        .and_then(|()| watch::snapshot_with(path, filters, previous.as_ref()))
                } else {
                    watch::snapshot_with(path, filters, previous.as_ref())
                };
                verified = Instant::now();
                if current.is_err() {
                    next_poll = tokio::time::Instant::now() + Duration::from_millis(500);
                }
                if previous.as_ref() == Some(&current) {
                    previous = Some(current);
                    // Recheck the local source graph after imports and before
                    // releasing the worker. Edits during startup win.
                    if let Some(next) = worker.as_mut().filter(|_| ready) {
                        if let Err(error) = endpoint.activate(next).await {
                            eprintln!("hug: worker activation failed: {error}");
                            endpoint.pause()?;
                            if let Some(failed) = worker.take() {
                                drain(failed).await?;
                            }
                        }
                    }
                    continue;
                }
                if let Some(child) = worker.take() {
                    endpoint.pause()?;
                    eprintln!(
                        "hug: {} changed. Unavailable during reload.",
                        path.display()
                    );
                    drain(child).await?;
                    // Honor interrupts and pick up any edits made while draining.
                    previous = None;
                    next_poll = tokio::time::Instant::now();
                    continue;
                }
                let next = current
                    .as_ref()
                    .map_err(Clone::clone)
                    .and_then(|_| launch());
                if current.is_ok()
                    && (watch::snapshot_with(path, filters, Some(&current)) != current
                        || watch::check_recovery(path).is_err())
                {
                    previous = None;
                    next_poll = tokio::time::Instant::now();
                    continue;
                }
                previous = Some(current);
                match next.and_then(|command| endpoint.start(command).map_err(|e| e.to_string())) {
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
