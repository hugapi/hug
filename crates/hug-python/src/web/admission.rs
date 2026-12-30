//! One bounded line for callbacks across all routes. The asset pool is independent.
use super::{cancel, profile, Arc, Duration, Ordering, Slot, StatusCode};
use tokio::sync::{OwnedSemaphorePermit, Semaphore};
use tokio::time::Instant;

const WAIT: Duration = Duration::from_millis(5);

pub(super) struct Capacity {
    running: Arc<Semaphore>,
    waiting: Semaphore,
}

impl Capacity {
    pub(super) fn worker() -> Self {
        Self::with_limit(16)
    }

    pub(super) fn with_limit(limit: usize) -> Self {
        Self {
            running: Arc::new(Semaphore::new(limit)),
            waiting: Semaphore::new(8),
        }
    }

    async fn acquire(
        &self,
        method: &'static str,
        route: Option<&Arc<profile::Route>>,
        shutdown: &cancel::Flag,
    ) -> Option<OwnedSemaphorePermit> {
        if shutdown.load(Ordering::Acquire) {
            return None;
        }
        if let Ok(permit) = self.running.clone().try_acquire_owned() {
            return Some(permit);
        }
        let start = Instant::now();
        let end = start + WAIT;
        let _place = self.waiting.try_acquire().ok()?;
        let queued = route.map(|p| p.enqueue(method));
        let permit = tokio::time::timeout_at(end, self.running.clone().acquire_owned()).await;
        // A late poll can see both the permit and timer ready. Expiry wins.
        let now = Instant::now();
        let expired = now >= end || permit.is_err();
        super::telemetry::queue_wait(now - start);
        if let Some(observation) = queued {
            observation.finish(expired);
        }
        if expired || shutdown.load(Ordering::Acquire) {
            return None;
        }
        permit.ok()?.ok()
    }
}

impl super::Site {
    // A page or identity check has no action deadline. Only the permit
    // follows Python into the worker. The observation belongs to the
    // waiting HTTP future, including when a provider refuses access.
    pub(super) async fn blocking<T: Send + 'static>(
        self: Arc<Self>,
        method: &'static str,
        stage: &'static str,
        work: impl FnOnce(&super::Shared) -> Result<T, StatusCode> + Send + 'static,
    ) -> Result<T, StatusCode> {
        let (permit, waiting) = self.admit(method).await?;
        let result = cancel::blocking(self.shutdown.clone(), move || {
            let _permit = permit;
            self.measure(method, stage, || work(&self))
        })
        .await;
        if let Some(observation) = waiting {
            observation.finish(false);
        }
        result.map_err(|_| StatusCode::INTERNAL_SERVER_ERROR)?
    }

    pub(super) async fn admit(
        &self,
        method: &'static str,
    ) -> Result<(Slot, Option<profile::Awaiting>), StatusCode> {
        let route = self.profile.as_ref();
        let start = route.map(|_| std::time::Instant::now());
        let permit = self.capacity.acquire(method, route, &self.shutdown).await;
        if let (Some(p), Some(start)) = (route, start) {
            p.sample(method, "admission", start.elapsed());
        }
        let permit = permit.ok_or_else(|| {
            if let Some(p) = route {
                if !self.shutdown.load(Ordering::Acquire) {
                    p.full(method);
                }
            }
            StatusCode::SERVICE_UNAVAILABLE
        })?;
        let (active, waiting) = route.map(|p| p.admit(method)).unzip();
        Ok(((active, permit), waiting))
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::future::Future;
    use std::task::{Context, Waker};

    #[tokio::test(start_paused = true)]
    async fn bounded_waiters_cancel_recover_and_stop() {
        let pool = Capacity::worker();
        let stop = cancel::Flag::default();
        let all = pool.running.acquire_many(16).await.unwrap();
        let mut cx = Context::from_waker(Waker::noop());
        let mut queued = Vec::new();
        for _ in 0..8 {
            let mut call = Box::pin(pool.acquire("POST", None, &stop));
            assert!(call.as_mut().poll(&mut cx).is_pending());
            queued.push(call);
        }
        let mut extra = Box::pin(pool.acquire("POST", None, &stop));
        assert!(matches!(
            extra.as_mut().poll(&mut cx),
            std::task::Poll::Ready(None)
        ));
        drop(queued.remove(0));
        assert_eq!(pool.waiting.available_permits(), 1);
        drop(all);
        assert!(queued.remove(0).await.is_some());
        stop.store(true, Ordering::Release);
        assert!(queued.remove(0).await.is_none());
        drop(queued);
        assert_eq!(pool.running.available_permits(), 16);
        assert_eq!(pool.waiting.available_permits(), 8);
    }

    #[tokio::test(start_paused = true)]
    async fn late_permit_cannot_resurrect_expired_work() {
        let pool = Capacity::worker();
        let stop = cancel::Flag::default();
        let all = pool.running.acquire_many(16).await.unwrap();
        let mut call = Box::pin(pool.acquire("POST", None, &stop));
        assert!(call
            .as_mut()
            .poll(&mut Context::from_waker(Waker::noop()))
            .is_pending());
        tokio::time::sleep(WAIT).await;
        drop(all);
        assert!(call.await.is_none());
        assert_eq!(pool.running.available_permits(), 16);
    }
}
