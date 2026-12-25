//! Bound HTTP shutdown after a stop signal. This is not a request timeout.
use std::{
    future::{Future, IntoFuture},
    io::{self, Write},
    sync::Arc,
    time::Duration,
};
use tokio::sync::{futures::OwnedNotified, Notify};

// Leave the development supervisor time to finish Python teardown inside
// its separate two-second process deadline.
const HTTP_GRACE: Duration = Duration::from_secs(1);

pub(super) async fn serve<S>(
    stop: impl Future<Output = ()>,
    start: impl FnOnce(OwnedNotified) -> S,
) -> io::Result<()>
where
    S: IntoFuture<Output = io::Result<()>>,
{
    let close = Arc::new(Notify::new());
    let server = start(close.clone().notified_owned()).into_future();
    tokio::pin!(server);
    tokio::select! {
        result = &mut server => return result,
        () = stop => close.notify_one(),
    }
    match tokio::time::timeout(HTTP_GRACE, server).await {
        Ok(result) => result,
        Err(_) => {
            // Callers own a dedicated runtime and drop it immediately after
            // block_on returns. That drops outstanding connection tasks but
            // waits for already running blocking callbacks before teardown.
            let _ = writeln!(
                io::stderr().lock(),
                "hug: closing outstanding HTTP connections after 1 second of shutdown. Check pending writes."
            );
            Ok(())
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[tokio::test(start_paused = true)]
    async fn drain_budget_only_starts_on_stop() {
        let result = serve(tokio::time::sleep(HTTP_GRACE * 10), |closed| async move {
            closed.await;
            tokio::time::sleep(HTTP_GRACE / 2).await;
            // A normally completed server must propagate its actual result.
            Err(io::Error::from(io::ErrorKind::ConnectionReset))
        })
        .await;
        assert_eq!(result.unwrap_err().kind(), io::ErrorKind::ConnectionReset);
    }
}
