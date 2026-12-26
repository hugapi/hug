//! One explicitly trusted Python worker. Its output is never application HTML,
//! a user-visible error, or an arbitrary redirect destination.
use std::{
    io::{self, BufRead, BufReader, Read},
    process::{Child, Command, Stdio},
    sync::mpsc,
    thread,
    time::Duration,
};

const FAILED: &str =
    "The function could not open. Check its imports, signature and selected input types.";
const TIMEOUT: &str =
    "The function took too long to open. Check the library's startup code before trying again.";

pub(super) struct Running {
    pub(super) port: u16,
    child: Child,
}

impl Drop for Running {
    fn drop(&mut self) {
        if matches!(self.child.try_wait(), Ok(Some(_))) {
            return;
        }
        stop_tree(&self.child);
        let _ = self.child.kill();
        let _ = self.child.wait();
    }
}

#[cfg(unix)]
fn stop_tree(child: &Child) {
    use rustix::process::{getpgid, kill_process_group, Pid, Signal};
    let pid = Pid::from_child(child);
    // Never signal another group or a reaped PID.
    if pid != Pid::INIT && getpgid(Some(pid)) == Ok(pid) {
        let _ = kill_process_group(pid, Signal::KILL);
    }
}

#[cfg(windows)]
fn stop_tree(child: &Child) {
    // A venv redirector may have started Python as a grandchild.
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
}

fn port(input: &mut impl BufRead) -> Option<u16> {
    let mut line = Vec::new();
    input.take(32).read_until(b'\n', &mut line).ok()?;
    let line = std::str::from_utf8(&line).ok()?.strip_suffix('\n')?;
    let line = line.strip_suffix('\r').unwrap_or(line);
    let digits = line.strip_prefix("http://127.0.0.1:")?.strip_suffix('/')?;
    let port = digits.parse::<u16>().ok()?;
    (port != 0 && digits == port.to_string()).then_some(port)
}

pub(super) fn start(command: Command) -> Result<Running, String> {
    launch(command, Duration::from_secs(10))
}

fn launch(mut command: Command, timeout: Duration) -> Result<Running, String> {
    #[cfg(unix)]
    {
        use std::os::unix::process::CommandExt;
        command.process_group(0);
    }
    let child = command
        .stdin(Stdio::null())
        .stdout(Stdio::piped())
        .stderr(Stdio::null())
        .spawn()
        .map_err(|_| FAILED)?;
    // Own the child before any fallible operation, including thread creation.
    let mut running = Running { port: 0, child };
    let stdout = running.child.stdout.take().ok_or(FAILED)?;
    let (send, receive) = mpsc::channel();
    thread::Builder::new()
        .spawn(move || {
            let mut output = BufReader::new(stdout);
            let ready = port(&mut output);
            if send.send(ready).is_ok() && ready.is_some() {
                // Application prints must not block later form submissions.
                let _ = io::copy(&mut output, &mut io::sink());
            }
        })
        .map_err(|_| FAILED)?;
    running.port = match receive.recv_timeout(timeout) {
        Ok(Some(port)) if matches!(running.child.try_wait(), Ok(None)) => port,
        Err(mpsc::RecvTimeoutError::Timeout) => return Err(TIMEOUT.into()),
        _ => return Err(FAILED.into()),
    };
    Ok(running)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn only_an_exact_loopback_url_on_the_first_line() {
        for (input, expected) in [
            ("http://127.0.0.1:1/\nignored", Some(1)),
            ("http://127.0.0.1:65535/\r\n", Some(65535)),
            ("http://127.0.0.1:65536/\n", None),
            ("http://127.0.0.1:0/\n", None),
            ("http://127.0.0.1:+80/\n", None),
            ("http://127.0.0.1:080/\n", None),
            ("http://127.0.0.1:80/", None),
            ("http://127.0.0.1:80/path\n", None),
            ("http://127.0.0.1:80@other/\n", None),
            ("http://localhost:80/\n", None),
            ("http://127.0.0.1:80/?a=1\n", None),
            ("http://127.0.0.1:80/ \n", None),
            ("debug\nhttp://127.0.0.1:80/\n", None),
        ] {
            assert_eq!(port(&mut input.as_bytes()), expected, "{input:?}");
        }
        let mut data = &[0xff; 1024][..];
        assert_eq!(port(&mut data), None);
        assert_eq!(data.len(), 1024 - 32);
    }

    #[cfg(unix)]
    fn fixture(script: &str) -> Command {
        let mut command = Command::new("/bin/sh");
        command.args(["-c", script]);
        command
    }

    #[test]
    #[cfg(unix)]
    fn drop_reaps_the_worker() {
        use rustix::process::{waitpid, Pid, WaitOptions};
        let running = start(fixture("echo http://127.0.0.1:12345/; exec /bin/sleep 30")).unwrap();
        assert_eq!(running.port, 12345);
        let pid = Pid::from_child(&running.child);
        drop(running);
        assert_eq!(
            waitpid(Some(pid), WaitOptions::NOHANG).unwrap_err(),
            rustix::io::Errno::CHILD
        );
    }

    #[test]
    #[cfg(unix)]
    fn startup_failures_are_bounded_and_private() {
        for program in [
            "echo private-canary >&2; exit 1",
            "echo private-canary; exec /bin/sleep 30",
            "printf '%100s' x; exec /bin/sleep 30",
        ] {
            assert_eq!(start(fixture(program)).err().as_deref(), Some(FAILED));
        }
        let partial = fixture("printf http://127.0.0.1:80/; exec /bin/sleep 30");
        assert_eq!(
            launch(partial, Duration::from_millis(100)).err().as_deref(),
            Some(TIMEOUT)
        );
    }
}
