//! Keep one loopback address across worker generations. A stopped worker's
//! connections are never transferred. Only Unix shares a listening socket.
use std::{
    io,
    net::TcpListener,
    process::{Child, Command, Stdio},
};

#[cfg(unix)]
use std::os::{fd::OwnedFd, unix::net::UnixStream};
use tokio::io::{AsyncReadExt, AsyncWriteExt};
#[cfg(windows)]
use tokio::net::windows::named_pipe::{NamedPipeServer, ServerOptions};

pub(super) struct Worker {
    pub child: Child,
    #[cfg(unix)]
    channel: tokio::net::UnixStream,
    #[cfg(windows)]
    channel: NamedPipeServer,
    #[cfg(windows)]
    connected: bool,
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

    pub fn port(&self) -> u16 {
        self.port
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
            // A venv redirector can interpose another PID. Use one local
            // channel per launch, independent of process IDs and stdio.
            let mut nonce = [0; 16];
            getrandom::fill(&mut nonce).map_err(|error| io::Error::other(error.to_string()))?;
            let name = format!("{:032x}", u128::from_le_bytes(nonce));
            let channel = ServerOptions::new()
                .first_pipe_instance(true)
                .max_instances(1)
                .reject_remote_clients(true)
                .create(format!(r"\\.\pipe\hug-dev-{name}"))?;
            let child = command
                .creation_flags(CREATE_NEW_PROCESS_GROUP)
                .env("HUG_INTERNAL_PIPE", name)
                .stdin(Stdio::null())
                .spawn()?;
            Ok(Worker {
                child,
                channel,
                connected: false,
                waiting: true,
            })
        }
    }

    pub async fn activate(&mut self, worker: &mut Worker) -> io::Result<()> {
        #[cfg(unix)]
        if let Some(task) = self.fallback.take() {
            task.abort();
            let _ = task.await;
        }
        worker.channel.write_all(b"G").await
    }
}

impl Worker {
    pub fn stop(self) -> Child {
        // Revoke before draining. On Windows pending overlapped IO can
        // outlive the server object until the next completion notification.
        #[cfg(windows)]
        let _ = self.channel.disconnect();
        self.child
    }
}

// Reading one byte is cancellation safe. Never treat EOF as readiness.
pub(super) async fn ready(worker: &mut Option<Worker>) -> bool {
    if let Some(worker) = worker.as_mut().filter(|w| w.waiting) {
        #[cfg(windows)]
        if !worker.connected {
            if worker.channel.connect().await.is_err() {
                worker.waiting = false;
                return false;
            }
            worker.connected = true;
        }
        let mut byte = [0];
        let received = worker.channel.read(&mut byte).await;
        worker.waiting = false;
        return matches!(received, Ok(1)) && byte == *b"R";
    }
    std::future::pending().await
}
