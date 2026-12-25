//! The common subset of local HTML input values and Python ISO parsers.
//! Validate before acquiring a provider. Never attach or convert a timezone.

fn number(text: &str, width: usize) -> Option<u16> {
    if text.len() != width || !text.bytes().all(|b| b.is_ascii_digit()) {
        return None;
    }
    text.parse().ok()
}

pub(super) fn date(text: &str) -> bool {
    let mut parts = text.split('-');
    let (Some(year), Some(month), Some(day), None) = (
        parts.next().and_then(|s| number(s, 4)),
        parts.next().and_then(|s| number(s, 2)),
        parts.next().and_then(|s| number(s, 2)),
        parts.next(),
    ) else {
        return false;
    };
    let leap = year.is_multiple_of(4) && (!year.is_multiple_of(100) || year.is_multiple_of(400));
    let last = match month {
        2 if leap => 29,
        2 => 28,
        4 | 6 | 9 | 11 => 30,
        1 | 3 | 5 | 7 | 8 | 10 | 12 => 31,
        _ => return false,
    };
    year > 0 && (1..=last).contains(&day)
}

pub(super) fn time(text: &str) -> bool {
    let mut parts = text.split(':');
    let Some(0..=23) = parts.next().and_then(|s| number(s, 2)) else {
        return false;
    };
    let Some(0..=59) = parts.next().and_then(|s| number(s, 2)) else {
        return false;
    };
    let Some(seconds) = parts.next() else {
        return true;
    };
    if parts.next().is_some() {
        return false;
    }
    let seconds = if let Some((whole, fraction)) = seconds.split_once('.') {
        if !(1..=3).contains(&fraction.len()) || !fraction.bytes().all(|b| b.is_ascii_digit()) {
            return false;
        }
        whole
    } else {
        seconds
    };
    matches!(number(seconds, 2), Some(0..=59))
}

pub(super) fn datetime(text: &str) -> bool {
    text.split_once('T')
        .is_some_and(|(d, t)| date(d) && time(t))
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn calendar_boundaries() {
        for valid in ["0001-01-01", "2000-02-29", "2024-02-29", "9999-12-31"] {
            assert!(date(valid));
        }
        for invalid in [
            "0000-01-01",
            "1900-02-29",
            "2100-02-29",
            "2026-04-31",
            "2026-2-03",
            "2000-01-01-",
            "🍎",
        ] {
            assert!(!date(invalid));
        }
    }
    #[test]
    fn exact_local_times() {
        for valid in ["00:00", "23:59:59", "23:59:59.999", "09:30:01.5"] {
            assert!(time(valid));
        }
        for invalid in [
            "24:00",
            "12:30:60",
            "12:01:00.",
            "12:30:01.1234",
            "12:30Z",
            "12:30:01+00:00",
            "12:0a",
            "10:30:30:",
        ] {
            assert!(!time(invalid));
        }
        assert!(datetime("2026-12-31T23:59"));
        assert!(!datetime("2026-12-31 23:59"));
    }
}
