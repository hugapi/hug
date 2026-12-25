//! The awaiting HTTP future can disappear while its blocking callback still runs.
//! Hold capacity until Python has finished, including asynchronous cleanup.
use std::{
    cell::RefCell,
    sync::{
        atomic::{AtomicBool, Ordering},
        Arc,
    },
};

pub(super) type Flag = Arc<AtomicBool>;

struct Request {
    disconnected: Flag,
    shutdown: Flag,
}

thread_local! {
    static CURRENT: RefCell<Option<Request>> = const { RefCell::new(None) };
}

pub(crate) fn cancelled() -> bool {
    CURRENT.with_borrow(|scope| {
        scope.as_ref().is_some_and(|r| {
            r.disconnected.load(Ordering::Relaxed) || r.shutdown.load(Ordering::Relaxed)
        })
    })
}

struct Restore(Option<Request>);
impl Drop for Restore {
    fn drop(&mut self) {
        CURRENT.replace(self.0.take());
    }
}

pub(super) struct Disconnect(Flag);
impl Drop for Disconnect {
    fn drop(&mut self) {
        self.0.store(true, Ordering::Relaxed);
    }
}

pub(super) async fn blocking<T: Send + 'static>(
    shutdown: Flag,
    work: impl FnOnce() -> T + Send + 'static,
) -> Result<T, tokio::task::JoinError> {
    let (_guard, task) = start(shutdown, work);
    task.await
}

// For a stream the disconnect guard moves from the response future into
// the response body, staying live until the client stops reading.
pub(super) fn start<T: Send + 'static>(
    shutdown: Flag,
    work: impl FnOnce() -> T + Send + 'static,
) -> (Disconnect, tokio::task::JoinHandle<T>) {
    let disconnected = Flag::default();
    let guard = Disconnect(disconnected.clone());
    let task = tokio::task::spawn_blocking(move || {
        let _restore = Restore(CURRENT.replace(Some(Request {
            disconnected,
            shutdown,
        })));
        work()
    });
    (guard, task)
}
