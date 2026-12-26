//! Stop and reap a worker started in a dedicated process group.
use std::process::Child;
#[cfg(windows)]
use std::process::{Command, Stdio};

pub(crate) fn stop(child: &mut Child) {
    // Do not signal a reaped PID or its former process group.
    if matches!(child.try_wait(), Ok(Some(_))) {
        return;
    }
    #[cfg(unix)]
    {
        use rustix::process::{getpgid, kill_process_group, Pid, Signal};
        let pid = Pid::from_child(child);
        if pid != Pid::INIT && getpgid(Some(pid)) == Ok(pid) {
            let _ = kill_process_group(pid, Signal::KILL);
        }
    }
    // A Windows venv can run Python as the redirector's child.
    #[cfg(windows)]
    if let Some(root) = std::env::var_os("SystemRoot")
        .map(std::path::PathBuf::from)
        .filter(|p| p.is_absolute())
    {
        let _ = Command::new(root.join("System32/taskkill.exe"))
            .args(["/T", "/F", "/PID", &child.id().to_string()])
            .stdin(Stdio::null())
            .stdout(Stdio::null())
            .stderr(Stdio::null())
            .status();
    }
    let _ = child.kill();
    let _ = child.wait();
}
