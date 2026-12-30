//! Windows rebinds its development port. Never bind an unapproved generation.
use std::{
    fs::{File, OpenOptions},
    io::{self, Read, Write},
    os::windows::fs::OpenOptionsExt,
    sync::Mutex,
};
use tokio::net::TcpListener;

static PENDING: Mutex<Option<(u16, File)>> = Mutex::new(None);

fn invalid() -> io::Error {
    io::Error::other("Missing or mismatched supervised worker channel")
}

pub(crate) fn prepare_dev(port: u16) -> io::Result<()> {
    let mut pending = PENDING.lock().map_err(|_| invalid())?;
    let name = std::env::var("HUG_INTERNAL_PIPE").map_err(|_| invalid())?;
    if pending.is_some()
        || port == 0
        || name.len() != 32
        || !name.bytes().all(|b| b.is_ascii_hexdigit())
    {
        return Err(invalid());
    }
    let channel = OpenOptions::new()
        .read(true)
        .write(true)
        .share_mode(0)
        // SECURITY_ANONYMOUS. The server never needs to impersonate Python.
        .security_qos_flags(0)
        .open(format!(r"\\.\pipe\hug-dev-{name}"))?;
    *pending = Some((port, channel));
    Ok(())
}

pub(super) async fn take(
    port: Option<u16>,
    listen_port: u16,
) -> io::Result<(TcpListener, Option<File>)> {
    let pending = PENDING.lock().map_err(|_| invalid())?.take();
    let (port, channel) = match (pending, port) {
        (None, None) => (listen_port, None),
        (Some((expected, mut channel)), Some(port)) if expected == port => {
            // Signal only after import. The supervisor rechecks source and
            // recovery markers before granting this launch permission to bind.
            channel.write_all(b"R")?;
            let mut grant = [0];
            channel.read_exact(&mut grant)?;
            if grant != *b"G" {
                return Err(invalid());
            }
            (port, Some(channel))
        }
        _ => return Err(invalid()),
    };
    let listener = TcpListener::bind(("127.0.0.1", port)).await?;
    Ok((listener, channel))
}

pub(super) async fn wait_for_close(mut channel: File) {
    // EOF, an error or any unexpected byte revokes this generation.
    let _ = tokio::task::spawn_blocking(move || channel.read(&mut [0])).await;
}
