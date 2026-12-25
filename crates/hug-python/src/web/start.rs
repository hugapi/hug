//! One explicitly configured Unix worker behind a same-account HTTPS proxy.
use super::{build_router, cancel, io, App, Ordering, Origin, Write};
use std::path::PathBuf;
use tokio::signal::unix::{signal, SignalKind};

pub(crate) fn start(
    routes: Vec<(String, String, App)>,
    assets: Vec<(String, PathBuf)>,
    authority: String,
    listener: std::os::unix::net::UnixListener,
) -> io::Result<()> {
    tokio::runtime::Builder::new_current_thread()
        .enable_all()
        .build()?
        .block_on(async move {
            let mut term = signal(SignalKind::terminate())?;
            let mut interrupt = signal(SignalKind::interrupt())?;
            let shutdown = cancel::Flag::default();
            let origin = Origin::https(authority.clone());
            let router = build_router(routes, false, assets, origin, 0, false, shutdown.clone())?;
            let listener = tokio::net::UnixListener::from_std(listener)?;
            println!("Ready for https://{authority}");
            io::stdout().flush()?;
            axum::serve(listener, router)
                .with_graceful_shutdown(async move {
                    tokio::select! {
                        _ = term.recv() => (),
                        _ = interrupt.recv() => (),
                    }
                    shutdown.store(true, Ordering::Release);
                })
                .await
        })
}
