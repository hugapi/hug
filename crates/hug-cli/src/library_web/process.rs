//! One explicitly trusted Python worker. Its output is never application HTML,
//! a user-visible error, or an arbitrary redirect destination.
use std::{
    io::{self, BufRead, BufReader, Read},
    process::{Child, Command, Stdio},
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
        crate::library::worker::stop(&mut self.child);
    }
}

fn port(input: &mut impl BufRead, marker: &str) -> Option<u16> {
    // An import can print banners, URLs, binary data or a partial line.
    // Only the post-router announcement includes this launch's marker.
    let mut line = Vec::with_capacity(64);
    loop {
        line.clear();
        if input.take(64).read_until(b'\n', &mut line).ok()? == 0 {
            return None;
        }
        if line.starts_with(marker.as_bytes()) {
            break;
        }
        if !line.ends_with(b"\n") {
            input.skip_until(b'\n').ok()?;
        }
    }
    let line = std::str::from_utf8(&line).ok()?.strip_suffix('\n')?;
    let line = line.strip_prefix(marker)?;
    let line = line.strip_suffix('\r').unwrap_or(line);
    let digits = line.strip_prefix("http://127.0.0.1:")?.strip_suffix('/')?;
    let port = digits.parse::<u16>().ok()?;
    (port != 0 && digits == port.to_string()).then_some(port)
}

pub(super) async fn start(mut command: Command) -> Result<Running, String> {
    let mut random = [0; 16];
    getrandom::fill(&mut random).map_err(|_| FAILED)?;
    let marker = format!("{:032x}", u128::from_le_bytes(random));
    command
        .arg("--library-ready")
        .env("HUG_INTERNAL_LIBRARY_READY", &marker);
    // The preview server drains pending requests on shutdown. Listen before
    // spawning so that a blocked import cannot hold that drain open.
    let stopping = crate::preview::shutdown().map_err(|_| FAILED)?;
    tokio::select! {
        biased;
        _ = stopping => Err(FAILED.into()),
        result = launch(command, marker, Duration::from_secs(10)) => result,
    }
}

async fn launch(
    mut command: Command,
    marker: String,
    timeout: Duration,
) -> Result<Running, String> {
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
    let child = command
        .stdin(Stdio::null())
        .stdout(Stdio::piped())
        .stderr(Stdio::null())
        .spawn()
        .map_err(|_| FAILED)?;
    // Own the child before any fallible operation, including thread creation.
    let mut running = Running { port: 0, child };
    let stdout = running.child.stdout.take().ok_or(FAILED)?;
    let (send, receive) = tokio::sync::oneshot::channel();
    thread::Builder::new()
        .spawn(move || {
            let mut output = BufReader::new(stdout);
            let ready = port(&mut output, &marker);
            if send.send(ready).is_ok() && ready.is_some() {
                // Application prints must not block later form submissions.
                let _ = io::copy(&mut output, &mut io::sink());
            }
        })
        .map_err(|_| FAILED)?;
    // Keep ownership in this future. Dropping it stops and reaps the worker,
    // including when the client disconnects before readiness.
    running.port = match tokio::time::timeout(timeout, receive).await {
        Ok(Ok(Some(port))) if matches!(running.child.try_wait(), Ok(None)) => port,
        Err(_) => return Err(TIMEOUT.into()),
        _ => return Err(FAILED.into()),
    };
    Ok(running)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn only_an_exact_marked_loopback_url() {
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
            let marked = format!("mark{input}");
            assert_eq!(port(&mut marked.as_bytes(), "mark"), expected, "{input:?}");
        }
        let mut data = vec![0xff; 100_000];
        data.extend_from_slice(b"\nhttp://127.0.0.1:80/\nmarkhttp://127.0.0.1:321/\n");
        assert_eq!(port(&mut data.as_slice(), "mark"), Some(321));
    }

    #[cfg(unix)]
    fn fixture(script: &str) -> Command {
        let mut command = Command::new("/bin/sh");
        command.args(["-c", script]);
        command
    }

    #[tokio::test]
    #[cfg(unix)]
    async fn drop_reaps_the_worker() {
        use rustix::process::{waitpid, Pid, WaitOptions};
        let running = start(fixture(
            "echo ${HUG_INTERNAL_LIBRARY_READY}http://127.0.0.1:12345/; exec /bin/sleep 30",
        ))
        .await
        .unwrap();
        assert_eq!(running.port, 12345);
        let pid = Pid::from_child(&running.child);
        drop(running);
        assert_eq!(
            waitpid(Some(pid), WaitOptions::NOHANG).unwrap_err(),
            rustix::io::Errno::CHILD
        );
    }

    #[tokio::test]
    #[cfg(unix)]
    async fn startup_failures_are_bounded_and_private() {
        for program in [
            "echo private-canary >&2; exit 1",
            "echo private-canary",
            "printf '%100s' x",
        ] {
            assert_eq!(start(fixture(program)).await.err().as_deref(), Some(FAILED));
        }
        let partial = fixture("printf http://127.0.0.1:80/; exec /bin/sleep 30");
        assert_eq!(
            launch(partial, "mark".into(), Duration::from_millis(100))
                .await
                .err()
                .as_deref(),
            Some(TIMEOUT)
        );
    }
}
