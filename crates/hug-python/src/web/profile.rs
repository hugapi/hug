//! Opt-in local timings. Only pass registered route literals and static stage names.
use std::collections::{BTreeMap, VecDeque};
use std::fmt::Write as _;
use std::io::{self, Write};
use std::sync::{Arc, Mutex};
use std::time::{Duration, Instant};

const WINDOW: usize = 1024;

#[derive(Default)]
struct Distribution {
    count: u64,
    nanos: VecDeque<u64>,
}

impl Distribution {
    fn push(&mut self, elapsed: Duration) {
        if self.nanos.len() == WINDOW {
            self.nanos.pop_front();
        }
        self.nanos
            .push_back(elapsed.as_nanos().try_into().unwrap_or(u64::MAX));
        self.count = self.count.saturating_add(1);
    }

    fn describe(&self, line: &mut String, stage: &str) {
        let mut values: Vec<_> = self.nanos.iter().copied().collect();
        let n = values.len();
        if n == 0 {
            return;
        }
        values.sort_unstable();
        let _ = write!(line, " {stage}[n={} window={n}", self.count);
        if n == 1 {
            let _ = write!(line, " last={:.3}us", values[0] as f64 / 1000.0);
        }
        for (percentile, minimum) in [(50, 2), (95, 20), (99, 100)] {
            if n >= minimum {
                let rank = (percentile * n).div_ceil(100);
                let micros = values[rank - 1] as f64 / 1000.0;
                let _ = write!(line, " p{percentile}={micros:.3}us");
            }
        }
        line.push(']');
    }
}

#[derive(Default)]
struct Stats {
    total: Distribution,
    stages: BTreeMap<&'static str, Distribution>,
    refused: u64,
    active: u64,
    peak: u64,
    abandoned: u64,
    deadlines: u64,
    queued: u64,
    queue_peak: u64,
    queue_expired: u64,
    queue_cancelled: u64,
    first_refusal: Option<Instant>,
    pending: bool,
}

impl Stats {
    fn finish(&mut self, status: u16, elapsed: Duration) -> bool {
        self.total.push(elapsed);
        if status == 503 {
            self.refused = self.refused.saturating_add(1);
        }
        self.pending = true;
        self.total.count.is_power_of_two()
    }

    fn report(&mut self, method: &str, path: &str) -> Option<String> {
        if !self.pending {
            return None;
        }
        self.pending = false;
        let mut line = format!(
            "hug profile {method} {path} requests={} refused={}",
            self.total.count, self.refused
        );
        let unknown = if method == "POST" {
            self.deadlines.saturating_add(self.abandoned)
        } else {
            0
        };
        let _ = write!(
            line,
            " active={} peak={} abandoned={} deadlines={} unknown_writes={unknown}",
            self.active, self.peak, self.abandoned, self.deadlines
        );
        let _ = write!(
            line,
            " queued={} queue_peak={} queue_expired={} queue_cancelled={}",
            self.queued, self.queue_peak, self.queue_expired, self.queue_cancelled
        );
        self.total.describe(&mut line, "total");
        for (stage, distribution) in &self.stages {
            distribution.describe(&mut line, stage);
        }
        Some(line)
    }
}

fn method_key(method: &str) -> &'static str {
    match method {
        "GET" => "GET",
        "POST" => "POST",
        _ => "OTHER",
    }
}

fn emit(line: &str) {
    // Losing a local diagnostics stream must not turn a successful call into an error.
    let _ = writeln!(io::stderr().lock(), "{line}");
}

pub(crate) struct Route {
    path: String,
    methods: Mutex<BTreeMap<&'static str, Stats>>,
}

impl Route {
    pub(crate) fn new(path: String) -> Self {
        Self {
            path,
            methods: Mutex::default(),
        }
    }

    fn update(&self, method: &str, apply: impl FnOnce(&mut Stats)) {
        let mut methods = self.methods.lock().unwrap_or_else(|e| e.into_inner());
        let stats = methods.entry(method_key(method)).or_default();
        apply(stats);
        stats.pending = true;
    }

    pub(crate) fn full(&self, method: &str) {
        self.update(method, |stats| {
            stats.first_refusal.get_or_insert_with(Instant::now);
        });
    }

    pub(crate) fn enqueue(self: &Arc<Self>, method: &'static str) -> Queued {
        self.update(method, |stats| {
            stats.queued += 1;
            stats.queue_peak = stats.queue_peak.max(stats.queued);
        });
        Queued {
            route: self.clone(),
            method,
            start: Instant::now(),
            exit: QueueExit::Cancelled,
        }
    }

    pub(crate) fn admit(self: &Arc<Self>, method: &'static str) -> (Active, Awaiting) {
        self.update(method, |stats| {
            stats.active += 1;
            stats.peak = stats.peak.max(stats.active);
            if let Some(start) = stats.first_refusal.take() {
                stats
                    .stages
                    .entry("recovery")
                    .or_default()
                    .push(start.elapsed());
            }
        });
        (
            Active(self.clone(), method),
            Awaiting {
                route: self.clone(),
                method,
                finished: false,
            },
        )
    }

    pub(crate) fn sample(&self, method: &str, stage: &'static str, elapsed: Duration) {
        self.update(method, |stats| {
            stats.stages.entry(stage).or_default().push(elapsed)
        });
    }

    pub(crate) fn finish(&self, method: &str, status: u16, elapsed: Duration) {
        let method = method_key(method);
        let mut methods = self.methods.lock().unwrap_or_else(|e| e.into_inner());
        let stats = methods.entry(method).or_default();
        if stats.finish(status, elapsed) {
            let line = stats.report(method, &self.path);
            drop(methods);
            if let Some(line) = line {
                emit(&line);
            }
        }
    }
}

// A request leaving the queue has yet to invoke application code.
enum QueueExit {
    Admitted,
    Expired,
    Cancelled,
}

pub(crate) struct Queued {
    route: Arc<Route>,
    method: &'static str,
    start: Instant,
    exit: QueueExit,
}

impl Queued {
    pub(crate) fn finish(mut self, expired: bool) {
        self.exit = if expired {
            QueueExit::Expired
        } else {
            QueueExit::Admitted
        };
    }
}

impl Drop for Queued {
    fn drop(&mut self) {
        let elapsed = self.start.elapsed();
        self.route.update(self.method, |stats| {
            stats.queued -= 1;
            stats.stages.entry("queue_wait").or_default().push(elapsed);
            match self.exit {
                QueueExit::Admitted => {}
                QueueExit::Expired => stats.queue_expired = stats.queue_expired.saturating_add(1),
                QueueExit::Cancelled => {
                    stats.queue_cancelled = stats.queue_cancelled.saturating_add(1)
                }
            }
        });
    }
}

// A callback can outlive its HTTP future. Track them independently.
pub(crate) struct Active(Arc<Route>, &'static str);
impl Drop for Active {
    fn drop(&mut self) {
        self.0.update(self.1, |stats| stats.active -= 1);
    }
}

pub(crate) struct Awaiting {
    route: Arc<Route>,
    method: &'static str,
    finished: bool,
}
impl Awaiting {
    pub(crate) fn finish(mut self, expired: bool) {
        self.finished = true;
        if expired {
            self.route.update(self.method, |stats| {
                stats.deadlines = stats.deadlines.saturating_add(1)
            });
        }
    }
}
impl Drop for Awaiting {
    fn drop(&mut self) {
        if !self.finished {
            self.route.update(self.method, |stats| {
                stats.abandoned = stats.abandoned.saturating_add(1)
            });
        }
    }
}

impl Drop for Route {
    fn drop(&mut self) {
        for (method, stats) in self.methods.get_mut().unwrap_or_else(|e| e.into_inner()) {
            if let Some(line) = stats.report(method, &self.path) {
                emit(&line);
            }
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn queue_exits_record_one_wait_each_without_unknown_writes() {
        let route = Arc::new(Route::new("/write".into()));
        let admitted = route.enqueue("POST");
        let expired = route.enqueue("POST");
        let cancelled = route.enqueue("POST");
        admitted.finish(false);
        {
            let methods = route.methods.lock().unwrap();
            let stats = &methods["POST"];
            assert_eq!(stats.queued, 2);
            assert_eq!(stats.stages["queue_wait"].count, 1);
        }
        expired.finish(true);
        drop(cancelled);
        let mut methods = route.methods.lock().unwrap();
        let stats = methods.get_mut("POST").unwrap();
        let line = stats.report("POST", "/write").unwrap();
        assert!(line.contains("active=0 peak=0 abandoned=0 deadlines=0 unknown_writes=0"));
        assert!(line.contains(" queued=0 queue_peak=3 queue_expired=1 queue_cancelled=1"));
        assert!(line.contains(" queue_wait[n=3 window=3 "));
    }

    #[test]
    fn queue_depth_and_pending_reports_are_per_method() {
        let route = Arc::new(Route::new("/items".into()));
        let read = route.enqueue("GET");
        let write = route.enqueue("POST");
        {
            let mut methods = route.methods.lock().unwrap();
            let stats = methods.get_mut("GET").unwrap();
            let line = stats.report("GET", "/items").unwrap();
            assert!(line.contains(" queued=1 queue_peak=1 "));
            assert!(!line.contains("queue_wait"));
        }
        drop(read);
        write.finish(false);
        let mut methods = route.methods.lock().unwrap();
        let stats = methods.get_mut("GET").unwrap();
        assert!(stats
            .report("GET", "/items")
            .unwrap()
            .contains("queue_cancelled=1"));
        assert_eq!(methods["POST"].queue_cancelled, 0);
        assert_eq!(methods["POST"].queued, 0);
    }

    #[test]
    fn disconnect_and_deadline_leave_work_active_until_cleanup() {
        let route = Arc::new(Route::new("/write".into()));
        let (one, abandoned) = route.admit("POST");
        let (two, expired) = route.admit("POST");
        drop(abandoned);
        expired.finish(true);
        route.full("POST");
        route.full("POST");
        let line = route
            .methods
            .lock()
            .unwrap()
            .get_mut("POST")
            .unwrap()
            .report("POST", "/write")
            .unwrap();
        assert!(line.contains("active=2 peak=2 abandoned=1 deadlines=1 unknown_writes=2"));
        drop((one, two));
        let (active, ordinary) = route.admit("POST");
        ordinary.finish(false);
        drop(active);
        let methods = route.methods.lock().unwrap();
        assert_eq!(methods["POST"].active, 0);
        assert_eq!(methods["POST"].stages["recovery"].count, 1);
    }

    #[test]
    fn percentile_thresholds_and_nearest_ranks() {
        let mut samples = Distribution::default();
        for i in 1..=100 {
            samples.push(Duration::from_micros(101 - i));
            let mut line = String::new();
            samples.describe(&mut line, "binding");
            assert_eq!(line.contains("last=100.000us"), i == 1);
            assert_eq!(line.contains("p50="), i >= 2);
            assert_eq!(line.contains("p95="), i >= 20);
            assert_eq!(line.contains("p99="), i >= 100);
            if i == 100 {
                assert_eq!(
                    line,
                    " binding[n=100 window=100 p50=50.000us p95=95.000us p99=99.000us]"
                );
            }
        }
    }

    #[test]
    fn ring_evicts_old_values_but_retains_all_time_count() {
        let mut samples = Distribution::default();
        for _ in 0..WINDOW {
            samples.push(Duration::MAX);
        }
        for i in 1..=1024 {
            samples.push(Duration::from_micros(i));
        }
        let mut line = String::new();
        samples.describe(&mut line, "callback");
        assert_eq!(
            line,
            " callback[n=2048 window=1024 p50=512.000us p95=973.000us p99=1014.000us]"
        );
    }

    #[test]
    fn powers_of_two_and_one_pending_report() {
        let mut stats = Stats::default();
        let mut scheduled = vec![];
        for n in 1..=11 {
            if stats.finish(if n % 2 == 1 { 503 } else { 500 }, Duration::ZERO) {
                scheduled.push(n);
                assert!(stats.report("GET", "/").is_some());
                assert!(stats.report("GET", "/").is_none());
            }
        }
        assert_eq!(scheduled, [1, 2, 4, 8]);
        assert!(stats
            .report("GET", "/")
            .unwrap()
            .starts_with("hug profile GET / requests=11 refused=6 active=0 peak=0"));
        assert!(stats.report("GET", "/").is_none());
    }

    #[test]
    fn per_method_counts_never_include_arbitrary_method_names() {
        let mut route = Route::new("/quote".to_owned());
        route.finish("GET", 200, Duration::ZERO);
        route.finish("POST", 503, Duration::ZERO);
        route.finish("PATCH", 405, Duration::ZERO);
        route.finish("sensitive-method", 405, Duration::ZERO);
        route.sample("untrusted", "callback", Duration::from_nanos(123));
        let methods = route.methods.get_mut().unwrap();
        assert_eq!(methods.len(), 3);
        assert_eq!(methods["GET"].refused, 0);
        assert_eq!(methods["POST"].refused, 1);
        let line = methods
            .get_mut("OTHER")
            .unwrap()
            .report("OTHER", "/quote")
            .unwrap();
        assert!(line.starts_with("hug profile OTHER /quote requests=2 refused=0"));
        assert!(line.ends_with("callback[n=1 window=1 last=0.123us]"));
    }
}
