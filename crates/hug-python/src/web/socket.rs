//! A private, application-owned Unix socket. Never unlink a path to make room.

use rustix::{
    fs::{open, statat, unlinkat, AtFlags, FileType, Mode, OFlags, Stat},
    net::{self, AddressFamily, SocketAddrUnix, SocketType},
    process::geteuid,
};
use std::{
    ffi::OsString,
    fs::File,
    io,
    os::{
        fd::OwnedFd,
        unix::{fs::MetadataExt, net::UnixListener as Listener},
    },
    path::Path,
};

pub(crate) struct Guard {
    directory: File,
    name: OsString,
    created: Stat,
    // An open reference also prevents immediate inode reuse after unlink.
    #[cfg(target_os = "linux")]
    _pin: File,
}

impl Drop for Guard {
    fn drop(&mut self) {
        // Work relative to the original directory, even after a rename. The
        // private parent keeps unrelated users out between stat and unlink.
        if let Ok(now) = statat(&self.directory, &self.name, AtFlags::SYMLINK_NOFOLLOW) {
            if FileType::from_raw_mode(now.st_mode).is_socket()
                && now.st_dev == self.created.st_dev
                && now.st_ino == self.created.st_ino
            {
                let _ = unlinkat(&self.directory, &self.name, AtFlags::empty());
            }
        }
    }
}

// A bound path excludes other workers without accepting writes while Python
// imports modules or enters lifespans. Only startup can promote it to a listener.
pub(crate) struct Reserved(OwnedFd);

impl Reserved {
    pub(super) fn listen(self) -> io::Result<tokio::net::UnixListener> {
        net::listen(&self.0, 128)?;
        let listener = Listener::from(self.0);
        listener.set_nonblocking(true)?;
        tokio::net::UnixListener::from_std(listener)
    }
}

fn reserve(path: &Path) -> io::Result<Reserved> {
    // Require space for the terminator expected by ordinary Unix clients.
    std::os::unix::net::SocketAddr::from_pathname(path)?;
    let address = SocketAddrUnix::new(path)?;
    #[cfg(not(any(target_vendor = "apple", target_os = "aix", target_os = "haiku")))]
    let fd = net::socket_with(
        AddressFamily::UNIX,
        SocketType::STREAM,
        net::SocketFlags::CLOEXEC,
        None,
    )?;
    // Reserve before importing application code or starting worker threads.
    #[cfg(any(target_vendor = "apple", target_os = "aix", target_os = "haiku"))]
    let fd = {
        let fd = net::socket(AddressFamily::UNIX, SocketType::STREAM, None)?;
        rustix::io::fcntl_setfd(&fd, rustix::io::FdFlags::CLOEXEC)?;
        fd
    };
    net::bind(&fd, &address)?;
    Ok(Reserved(fd))
}

pub(crate) fn bind(path: &Path) -> io::Result<(Reserved, Guard)> {
    let invalid = || {
        io::Error::new(
            io::ErrorKind::InvalidInput,
            "Use an absolute Unix socket path.",
        )
    };
    let parent = path.parent().ok_or_else(invalid)?;
    let name = path.file_name().ok_or_else(invalid)?;
    if !path.is_absolute() || parent.join(name).as_os_str() != path.as_os_str() {
        return Err(invalid());
    }
    if parent.canonicalize()? != parent {
        return Err(io::Error::new(
            io::ErrorKind::InvalidInput,
            "Use a socket directory without symlinks.",
        ));
    }
    let flags = OFlags::DIRECTORY | OFlags::RDONLY | OFlags::NOFOLLOW | OFlags::CLOEXEC;
    let directory = File::from(open(parent, flags, Mode::empty())?);
    let info = directory.metadata()?;
    if info.uid() != geteuid().as_raw() || info.mode() & 0o7777 != 0o700 {
        return Err(io::Error::new(
            io::ErrorKind::PermissionDenied,
            "Use a private socket directory owned by the current user with mode 0700.",
        ));
    }
    // bind itself refuses occupied names, including stale sockets and dangling
    // symlinks. Do not implement a separate existence check or pre-bind unlink.
    let socket = reserve(path)?;
    #[cfg(target_os = "linux")]
    let pin = File::from(rustix::fs::openat(
        &directory,
        name,
        OFlags::PATH | OFlags::NOFOLLOW | OFlags::CLOEXEC,
        Mode::empty(),
    )?);
    #[cfg(target_os = "linux")]
    let created = rustix::fs::fstat(&pin)?;
    #[cfg(not(target_os = "linux"))]
    let created = statat(&directory, name, AtFlags::SYMLINK_NOFOLLOW)?;
    if !FileType::from_raw_mode(created.st_mode).is_socket() {
        return Err(io::Error::other("Unix socket path changed during startup."));
    }
    let guard = Guard {
        directory,
        name: name.to_owned(),
        created,
        #[cfg(target_os = "linux")]
        _pin: pin,
    };
    Ok((socket, guard))
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::{
        fs::{self, DirBuilder, Permissions},
        os::unix::fs::{symlink, DirBuilderExt, FileTypeExt, PermissionsExt},
        path::PathBuf,
    };

    struct Private(PathBuf);

    impl Private {
        fn new() -> Self {
            let root = std::env::temp_dir()
                .canonicalize()
                .unwrap()
                .join(format!("hug-{:x}", getrandom::u64().unwrap()));
            DirBuilder::new().mode(0o700).create(&root).unwrap();
            Self(root)
        }
    }

    impl Drop for Private {
        fn drop(&mut self) {
            fs::remove_dir_all(&self.0).unwrap();
        }
    }

    #[tokio::test]
    async fn accepts_connections_and_cleans_up_on_drop() {
        let dir = Private::new();
        let path = dir.0.join("app.sock");
        let (reserved, guard) = bind(&path).unwrap();
        assert!(rustix::io::fcntl_getfd(&reserved.0)
            .unwrap()
            .contains(rustix::io::FdFlags::CLOEXEC));
        assert!(bind(&path).is_err());
        assert!(tokio::net::UnixStream::connect(&path).await.is_err());
        let listener = reserved.listen().unwrap();
        let _client = tokio::net::UnixStream::connect(&path).await.unwrap();
        listener.accept().await.unwrap();
        drop(listener);
        assert!(path.symlink_metadata().unwrap().file_type().is_socket());
        drop(guard);
        assert!(!path.try_exists().unwrap());
    }

    #[tokio::test]
    async fn requires_a_private_real_directory_and_absolute_path() {
        let dir = Private::new();
        assert!(bind(Path::new("app.sock")).is_err());
        assert!(bind(&dir.0.join("missing/app.sock")).is_err());
        let alias = dir.0.join("alias");
        symlink(&dir.0, &alias).unwrap();
        assert!(bind(&alias.join("app.sock")).is_err());
        for mode in [0o755, 0o750, 0o701, 0o1700] {
            fs::set_permissions(&dir.0, Permissions::from_mode(mode)).unwrap();
            assert!(bind(&dir.0.join("app.sock")).is_err());
        }
        assert!(!dir.0.join("app.sock").exists());
    }

    #[tokio::test]
    async fn refuses_existing_objects_including_stale_socket() {
        let dir = Private::new();
        let path = dir.0.join("app.sock");
        fs::write(&path, "keep").unwrap();
        assert!(bind(&path).is_err());
        assert_eq!(fs::read(&path).unwrap(), b"keep");
        fs::remove_file(&path).unwrap();
        symlink("absent", &path).unwrap();
        assert!(bind(&path).is_err());
        assert!(path.is_symlink());
        fs::remove_file(&path).unwrap();
        drop(Listener::bind(&path).unwrap());
        assert!(bind(&path).is_err());
        assert!(path.symlink_metadata().unwrap().file_type().is_socket());
    }

    #[tokio::test]
    async fn cleanup_follows_the_original_directory_after_rename() {
        let dir = Private::new();
        let parent = dir.0.join("run");
        let moved = dir.0.join("old");
        DirBuilder::new().mode(0o700).create(&parent).unwrap();
        let path = parent.join("app.sock");
        let (listener, guard) = bind(&path).unwrap();
        drop(listener);
        fs::rename(&parent, &moved).unwrap();
        DirBuilder::new().mode(0o700).create(&parent).unwrap();
        let _replacement = Listener::bind(&path).unwrap();
        drop(guard);
        assert!(!moved.join("app.sock").try_exists().unwrap());
        assert!(path.symlink_metadata().unwrap().file_type().is_socket());
    }

    #[tokio::test]
    async fn preserves_replacement_files_and_listeners() {
        let dir = Private::new();
        let path = dir.0.join("app.sock");
        let (listener, guard) = bind(&path).unwrap();
        drop(listener);
        fs::remove_file(&path).unwrap();
        fs::write(&path, "replacement").unwrap();
        drop(guard);
        assert_eq!(fs::read(&path).unwrap(), b"replacement");
        fs::remove_file(&path).unwrap();
        let (listener, guard) = bind(&path).unwrap();
        drop(listener);
        let spare = dir.0.join("new.sock");
        let replacement = Listener::bind(&spare).unwrap();
        fs::rename(spare, &path).unwrap();
        drop(guard);
        assert!(path.symlink_metadata().unwrap().file_type().is_socket());
        drop(replacement);
    }
}
