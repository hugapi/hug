//! One explicitly configured Unix worker behind a same-account HTTPS proxy.
use super::{build_router, cancel, io, App, Ordering, Origin, Write};
use std::path::PathBuf;
use tokio::signal::unix::{signal, SignalKind};

pub(crate) fn start(
    routes: Vec<(String, String, App)>,
    assets: Vec<(String, PathBuf)>,
    authority: String,
    reserved: super::socket::Reserved,
) -> io::Result<()> {
    tokio::runtime::Builder::new_current_thread()
        .enable_all()
        .build()?
        .block_on(async move {
            let mut term = signal(SignalKind::terminate())?;
            let mut interrupt = signal(SignalKind::interrupt())?;
            let shutdown = cancel::Flag::default();
            let origin = Origin::https(authority.clone());
            let router = build_router(routes, false, assets, origin, 0, None, shutdown.clone())?;
            let listener = reserved.listen()?;
            println!("Ready for https://{authority}");
            io::stdout().flush()?;
            let stop = async move {
                tokio::select! {
                    _ = term.recv() => (),
                    _ = interrupt.recv() => (),
                }
                shutdown.store(true, Ordering::Release);
            };
            super::drain::serve(stop, |closed| {
                axum::serve(listener, router).with_graceful_shutdown(closed)
            })
            .await
        })
}
