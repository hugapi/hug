//! A development worker inherits one listener before importing application code.
use std::{
    io::{self, Read, Write},
    net::TcpListener,
    os::unix::net::UnixStream,
    sync::Mutex,
};

static PENDING: Mutex<Option<(TcpListener, UnixStream)>> = Mutex::new(None);

pub(crate) fn prepare_dev(port: u16) -> io::Result<()> {
    let mut pending = PENDING
        .lock()
        .map_err(|_| io::Error::other("Worker control lock poisoned"))?;
    if pending.is_some() {
        return Err(io::Error::other("Worker listener already prepared"));
    }
    let channel = hug_reload::take_control()?;
    let listener = hug_reload::receive_listener(&channel, port)?;
    *pending = Some((listener, channel));
    Ok(())
}

pub(super) fn take(port: Option<u16>) -> io::Result<Option<(tokio::net::TcpListener, UnixStream)>> {
    let pending = PENDING
        .lock()
        .map_err(|_| io::Error::other("Worker control lock poisoned"))?
        .take();
    match (pending, port) {
        (None, None) => Ok(None),
        (Some((listener, channel)), Some(port)) if listener.local_addr()?.port() == port => Ok(
            Some((tokio::net::TcpListener::from_std(listener)?, channel)),
        ),
        // Losing the port during application import must not silently create
        // an unsupervised server on a different address.
        _ => Err(io::Error::other(
            "Missing or mismatched supervised worker listener",
        )),
    }
}

// Only signal readiness after the router has been built. The supervisor
// drains the previous generation before granting this one permission to serve.
pub(super) fn ready(mut channel: UnixStream) -> io::Result<tokio::net::UnixStream> {
    channel.set_nonblocking(false)?;
    channel.write_all(b"R")?;
    let mut grant = [0];
    channel.read_exact(&mut grant)?;
    if grant != *b"G" {
        return Err(io::Error::other("Unexpected worker activation message"));
    }
    channel.set_nonblocking(true)?;
    tokio::net::UnixStream::from_std(channel)
}

pub(super) async fn wait_for_close(channel: tokio::net::UnixStream) {
    // The grant was the final message. EOF, a broken channel or an unexpected
    // message all revoke this generation. Retry spurious readiness only.
    while channel.readable().await.is_ok() {
        match channel.try_read(&mut [0]) {
            Err(e) if e.kind() == io::ErrorKind::WouldBlock => continue,
            _ => break,
        }
    }
}
