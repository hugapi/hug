//! Unix listener handoff between Hug's supervisor and one trusted worker.
//! Keep control traffic separate from application input, stdout and stderr.
#![cfg(unix)]
#![forbid(unsafe_code)]

use rustix::io::{fcntl_dupfd_cloexec, fcntl_setfd, retry_on_intr, FdFlags};
use rustix::net::{
    getsockname, recvmsg, sendmsg, sockopt, AddressFamily, RecvAncillaryBuffer,
    RecvAncillaryMessage, RecvFlags, ReturnFlags, SendAncillaryBuffer, SendAncillaryMessage,
    SendFlags, SocketType,
};
use std::fs::File;
use std::io::{self, IoSlice, IoSliceMut};
use std::mem::MaybeUninit;
use std::net::{Ipv4Addr, SocketAddr, TcpListener};
use std::os::fd::AsFd;
use std::os::unix::net::UnixStream;

const LISTENER: u8 = b'L';

fn invalid() -> io::Error {
    io::Error::new(io::ErrorKind::InvalidData, "Invalid Hug listener handoff")
}

/// Take the inherited socket pair endpoint before importing the application.
/// This replaces the process's standard input, so call it once at worker startup.
pub fn take_control() -> io::Result<UnixStream> {
    let control = fcntl_dupfd_cloexec(io::stdin(), 3)?;
    if getsockname(&control)?.address_family() != AddressFamily::UNIX
        || sockopt::socket_type(&control)? != SocketType::STREAM
    {
        return Err(invalid());
    }
    let channel = UnixStream::from(control);
    channel.peer_addr()?;
    rustix::stdio::dup2_stdin(File::open("/dev/null")?)?;
    Ok(channel)
}

/// Send a single marker and a duplicate of the listener. The supervisor keeps
/// ownership of the original socket and coordinates which process may accept.
pub fn send_listener(channel: &UnixStream, listener: &TcpListener) -> io::Result<()> {
    let rights = [listener.as_fd()];
    let mut storage = [MaybeUninit::uninit(); rustix::cmsg_space!(ScmRights(1))];
    let mut control = SendAncillaryBuffer::new(&mut storage);
    if !control.push(SendAncillaryMessage::ScmRights(&rights)) {
        return Err(invalid());
    }
    #[cfg(target_vendor = "apple")]
    let flags = {
        sockopt::set_socket_nosigpipe(channel, true)?;
        SendFlags::empty()
    };
    #[cfg(not(target_vendor = "apple"))]
    let flags = SendFlags::NOSIGNAL;
    let data = [IoSlice::new(&[LISTENER])];
    if retry_on_intr(|| sendmsg(channel, &data, &mut control, flags))? != 1 {
        return Err(io::ErrorKind::WriteZero.into());
    }
    Ok(())
}

/// Receive exactly one listener on the expected IPv4 loopback endpoint.
/// Use an unbuffered channel. Platforms without MSG_CMSG_CLOEXEC (including
/// macOS) must receive before starting application threads that can spawn.
pub fn receive_listener(channel: &UnixStream, expected_port: u16) -> io::Result<TcpListener> {
    let flags = RecvFlags::empty();
    #[cfg(any(
        target_os = "linux",
        target_os = "android",
        target_os = "freebsd",
        target_os = "dragonfly",
        target_os = "netbsd",
        target_os = "openbsd"
    ))]
    let flags = flags | RecvFlags::CMSG_CLOEXEC;

    let mut byte = [0];
    let mut storage = [MaybeUninit::uninit(); rustix::cmsg_space!(ScmRights(1))];
    let mut control = RecvAncillaryBuffer::new(&mut storage);
    let msg = retry_on_intr(|| {
        recvmsg(
            channel,
            &mut [IoSliceMut::new(&mut byte)],
            &mut control,
            flags,
        )
    })?;
    if msg.bytes == 0 {
        return Err(io::ErrorKind::UnexpectedEof.into());
    }
    // rustix owns and drops all rights left in the buffer or iterator,
    // including on a malformed message or truncated ancillary data.
    if byte != [LISTENER] || msg.flags.contains(ReturnFlags::CTRUNC) {
        return Err(invalid());
    }
    let mut received = None;
    for message in control.drain() {
        let RecvAncillaryMessage::ScmRights(mut fds) = message else {
            return Err(invalid());
        };
        if received.is_some() || fds.len() != 1 {
            return Err(invalid());
        }
        received = fds.next();
    }
    let fd = received.ok_or_else(invalid)?;
    if flags.is_empty() {
        fcntl_setfd(&fd, FdFlags::CLOEXEC)?;
    }
    if sockopt::socket_type(&fd)? != SocketType::STREAM
        || getsockname(&fd)?.address_family() != AddressFamily::INET
    {
        return Err(invalid());
    }
    #[cfg(not(target_vendor = "apple"))]
    if !sockopt::socket_acceptconn(&fd)? {
        return Err(invalid());
    }
    // Darwin lacks SO_ACCEPTCONN. Reject a connected stream even if its local
    // endpoint matches the listener (for instance an already accepted client).
    #[cfg(target_vendor = "apple")]
    if !matches!(
        rustix::net::getpeername(&fd),
        Err(rustix::io::Errno::NOTCONN)
    ) {
        return Err(invalid());
    }
    let listener = TcpListener::from(fd);
    if expected_port == 0
        || listener.local_addr()? != SocketAddr::from((Ipv4Addr::LOCALHOST, expected_port))
    {
        return Err(invalid());
    }
    listener.set_nonblocking(true)?;
    Ok(listener)
}

#[cfg(test)]
mod tests {
    use super::*;
    use rustix::io::fcntl_getfd;
    use std::io::{Read, Write};
    use std::net::{TcpStream, UdpSocket};
    use std::os::fd::{BorrowedFd, OwnedFd};
    use std::process::{Command, Stdio};

    fn send(channel: &UnixStream, byte: u8, rights: &[BorrowedFd<'_>]) {
        let mut storage = [MaybeUninit::uninit(); rustix::cmsg_space!(ScmRights(8))];
        let mut control = SendAncillaryBuffer::new(&mut storage);
        assert!(control.push(SendAncillaryMessage::ScmRights(rights)));
        let data = [byte];
        assert_eq!(
            sendmsg(
                channel,
                &[IoSlice::new(&data)],
                &mut control,
                SendFlags::empty()
            )
            .unwrap(),
            1
        );
    }

    #[test]
    fn same_listener_is_nonblocking_and_survives_a_generation() -> io::Result<()> {
        let (tx, rx) = UnixStream::pair()?;
        let listener = TcpListener::bind((Ipv4Addr::LOCALHOST, 0))?;
        let address = listener.local_addr()?;
        for _ in 0..2 {
            send_listener(&tx, &listener)?;
            let inherited = receive_listener(&rx, address.port())?;
            assert!(fcntl_getfd(&inherited)?.contains(FdFlags::CLOEXEC));
            assert_eq!(inherited.local_addr()?, address);
            assert_eq!(
                inherited.accept().unwrap_err().kind(),
                io::ErrorKind::WouldBlock
            );
            let client = TcpStream::connect(address)?;
            assert_eq!(inherited.accept()?.1, client.local_addr()?);
        }
        Ok(())
    }

    #[test]
    fn wrong_port_datagram_and_connected_stream_are_rejected() -> io::Result<()> {
        let (tx, rx) = UnixStream::pair()?;
        let listener = TcpListener::bind((Ipv4Addr::LOCALHOST, 0))?;
        let address = listener.local_addr()?;
        send_listener(&tx, &listener)?;
        assert!(receive_listener(&rx, address.port() ^ 1).is_err());
        let udp = UdpSocket::bind((Ipv4Addr::LOCALHOST, 0))?;
        send(&tx, LISTENER, &[udp.as_fd()]);
        assert!(receive_listener(&rx, udp.local_addr()?.port()).is_err());
        let _client = TcpStream::connect(address)?;
        let (connected, _) = listener.accept()?;
        send(&tx, LISTENER, &[connected.as_fd()]);
        assert!(receive_listener(&rx, address.port()).is_err());
        Ok(())
    }

    #[test]
    fn missing_rights_and_closed_peer() -> io::Result<()> {
        let (mut tx, rx) = UnixStream::pair()?;
        tx.write_all(&[LISTENER])?;
        assert!(receive_listener(&rx, 8000).is_err());
        drop(tx);
        assert_eq!(
            receive_listener(&rx, 8000).unwrap_err().kind(),
            io::ErrorKind::UnexpectedEof
        );
        Ok(())
    }

    #[test]
    fn malformed_messages_close_all_received_descriptors() -> io::Result<()> {
        for (marker, count) in [(b'?', 1), (LISTENER, 2), (LISTENER, 8)] {
            let (tx, rx) = UnixStream::pair()?;
            let (a, mut peer) = UnixStream::pair()?;
            send(&tx, marker, &vec![a.as_fd(); count]);
            drop(a);
            assert!(receive_listener(&rx, 8000).is_err());
            // A concurrent subprocess test can briefly inherit our descriptors
            // between fork and exec. Await EOF rather than checking instantly.
            peer.set_read_timeout(Some(std::time::Duration::from_secs(2)))?;
            assert_eq!(peer.read(&mut [0])?, 0);
        }
        Ok(())
    }

    #[test]
    fn control_from_stdin_is_private_after_exec() -> io::Result<()> {
        const PORT: &str = "HUG_TEST_RELOAD_PARENT_PORT";
        if let Ok(port) = std::env::var(PORT) {
            let channel = take_control()?;
            assert!(fcntl_getfd(&channel)?.contains(FdFlags::CLOEXEC));
            assert_eq!(io::stdin().read(&mut [0])?, 0);
            let listener = receive_listener(&channel, port.parse().unwrap())?;
            assert!(fcntl_getfd(&listener)?.contains(FdFlags::CLOEXEC));
            return Ok(());
        }

        // Exercise dup2 only in a disposable test process.
        let (tx, rx) = UnixStream::pair()?;
        let listener = TcpListener::bind((Ipv4Addr::LOCALHOST, 0))?;
        send_listener(&tx, &listener)?;
        drop(tx);
        let child = Command::new(std::env::current_exe()?)
            .args(["--exact", "tests::control_from_stdin_is_private_after_exec"])
            .env(PORT, listener.local_addr()?.port().to_string())
            .stdin(Stdio::from(OwnedFd::from(rx)))
            .output()?;
        assert!(child.status.success(), "{child:?}");
        Ok(())
    }
}
