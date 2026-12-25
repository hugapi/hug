//! Opt-in local timings. Only pass registered route literals and static stage names.
use std::collections::{BTreeMap, VecDeque};
use std::fmt::Write as _;
use std::io::{self, Write};
use std::sync::Mutex;
use std::time::Duration;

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

    pub(crate) fn sample(&self, method: &str, stage: &'static str, elapsed: Duration) {
        let mut methods = self.methods.lock().unwrap_or_else(|e| e.into_inner());
        let stats = methods.entry(method_key(method)).or_default();
        stats.stages.entry(stage).or_default().push(elapsed);
        stats.pending = true;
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
            .starts_with("hug profile GET / requests=11 refused=6 total[n=11 window=11"));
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
