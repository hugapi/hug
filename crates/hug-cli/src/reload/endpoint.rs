//! Keep one loopback address across worker generations. A stopped worker's
//! connections are never transferred. Only the listening socket is shared.
use std::{
    io,
    net::TcpListener,
    process::{Child, Command, Stdio},
};

#[cfg(unix)]
use {
    std::os::{fd::OwnedFd, unix::net::UnixStream},
    tokio::io::{AsyncReadExt, AsyncWriteExt},
};

pub(super) struct Worker {
    pub child: Child,
    #[cfg(unix)]
    channel: tokio::net::UnixStream,
    #[cfg(unix)]
    waiting: bool,
}

pub(super) struct Endpoint {
    port: u16,
    #[cfg(unix)]
    listener: TcpListener,
    #[cfg(unix)]
    fallback: Option<tokio::task::JoinHandle<()>>,
}

impl Endpoint {
    pub fn bind() -> io::Result<Self> {
        let listener = TcpListener::bind(("127.0.0.1", 0))?;
        listener.set_nonblocking(true)?;
        Ok(Self {
            port: listener.local_addr()?.port(),
            #[cfg(unix)]
            listener,
            #[cfg(unix)]
            fallback: None,
        })
    }

    pub fn pause(&mut self) -> io::Result<()> {
        #[cfg(unix)]
        if self.fallback.is_none() {
            self.fallback = Some(super::unavailable::serve(&self.listener)?);
        }
        Ok(())
    }

    pub fn start(&self, mut command: Command) -> io::Result<Worker> {
        command.env("HUG_INTERNAL_PORT", self.port.to_string());
        #[cfg(unix)]
        {
            use std::os::unix::process::CommandExt;
            let (channel, worker) = UnixStream::pair()?;
            // Queue the descriptor before launching. The adapter takes it
            // before importing app code, then awaits permission to accept.
            hug_reload::send_listener(&channel, &self.listener)?;
            channel.set_nonblocking(true)?;
            let channel = tokio::net::UnixStream::from_std(channel)?;
            let child = command
                .process_group(0)
                .stdin(Stdio::from(OwnedFd::from(worker)))
                .spawn()?;
            Ok(Worker {
                child,
                channel,
                waiting: true,
            })
        }
        #[cfg(windows)]
        {
            use std::os::windows::process::CommandExt;
            const CREATE_NEW_PROCESS_GROUP: u32 = 0x200;
            let child = command
                .creation_flags(CREATE_NEW_PROCESS_GROUP)
                .stdin(Stdio::piped())
                .spawn()?;
            Ok(Worker { child })
        }
    }

    pub async fn activate(&mut self, worker: &mut Worker) -> io::Result<()> {
        #[cfg(unix)]
        {
            if let Some(task) = self.fallback.take() {
                task.abort();
                let _ = task.await;
            }
            worker.channel.write_all(b"G").await?;
        }
        #[cfg(windows)]
        let _ = worker;
        Ok(())
    }
}

impl Worker {
    pub fn stop(self) -> Child {
        // Drop the private channel. On Windows this is the stdin pipe.
        let mut child = self.child;
        drop(child.stdin.take());
        child
    }
}

// Reading one byte is cancellation safe. Never treat EOF as readiness.
pub(super) async fn ready(worker: &mut Option<Worker>) -> bool {
    #[cfg(unix)]
    if let Some(worker) = worker.as_mut().filter(|w| w.waiting) {
        let mut byte = [0];
        let received = worker.channel.read(&mut byte).await;
        worker.waiting = false;
        return matches!(received, Ok(1)) && byte == *b"R";
    }
    #[cfg(windows)]
    let _ = worker;
    std::future::pending().await
}
