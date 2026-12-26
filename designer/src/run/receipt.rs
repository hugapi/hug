//! Bounded stdout for trusted CLI commands. Check the complete reply and
//! exit status together. Never pass unparsed output to the editor.
use super::Running;
use serde_json::Value;
use std::{
    io::Read,
    process::Command,
    sync::mpsc,
    thread,
    time::{Duration, Instant},
};

const LIMIT: u64 = 64 * 1024;
fn read_receipt(output: impl Read) -> Result<Vec<u8>, ()> {
    let mut bytes = Vec::new();
    output
        .take(LIMIT + 1)
        .read_to_end(&mut bytes)
        .map_err(|_| ())?;
    if bytes.len() as u64 > LIMIT {
        return Err(());
    }
    Ok(bytes)
}

pub(super) fn collect(
    mut command: Command,
    timeout: Duration,
    failure: &'static str,
    expired: &'static str,
) -> Result<(i32, Vec<u8>), String> {
    // Running owns shutdown and reaping on every early return, including a
    // full pipe, a stalled read, or shutdown that blocks after closing stdout.
    let mut worker = Running {
        id: String::new(),
        details: Value::Null,
        child: command.spawn().map_err(|_| failure)?,
    };
    let start = Instant::now();
    let stdout = worker.child.stdout.take().ok_or(failure)?;
    let (tx, rx) = mpsc::sync_channel(1);
    thread::Builder::new()
        .spawn(move || {
            let _ = tx.send(read_receipt(stdout));
        })
        .map_err(|_| failure)?;
    let bytes = rx
        .recv_timeout(timeout)
        .map_err(|error| match error {
            mpsc::RecvTimeoutError::Timeout => expired,
            mpsc::RecvTimeoutError::Disconnected => failure,
        })?
        .map_err(|_| failure)?;
    loop {
        match worker.child.try_wait().map_err(|_| failure)? {
            Some(status) => return Ok((status.code().ok_or(failure)?, bytes)),
            None if start.elapsed() >= timeout => return Err(expired.into()),
            None => thread::sleep(Duration::from_millis(10)),
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn bounded_output() {
        let content = vec![b'x'; LIMIT as usize];
        assert_eq!(read_receipt(&content[..]).unwrap(), content);
        assert!(read_receipt(std::io::repeat(b'x')).is_err());
    }
}
