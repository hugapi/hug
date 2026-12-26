//! Isolate a supervised worker, then stop and reap its process group.
#[cfg(windows)]
use std::process::Stdio;
use std::process::{Child, Command};

pub(crate) fn isolate(command: &mut Command) {
    #[cfg(unix)]
    {
        use std::os::unix::process::CommandExt;
        command.process_group(0);
    }
    #[cfg(windows)]
    {
        // Keep the venv redirector alive until the supervisor can stop its
        // whole tree, even when the console interrupts the browser.
        use std::os::windows::process::CommandExt;
        const CREATE_NEW_PROCESS_GROUP: u32 = 0x200;
        command.creation_flags(CREATE_NEW_PROCESS_GROUP);
    }
}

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
