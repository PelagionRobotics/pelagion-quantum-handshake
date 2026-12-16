use std::fmt::Write as _;

const CLASSES: [&str; 4] = ["hybrid", "classical", "missing", "unknown"];
// A resumed session can report the group of the handshake that created it, so it is counted apart.
const SESSIONS: [&str; 2] = ["fresh", "resumed"];

#[derive(Default, Clone)]
pub struct Metrics {
    requests: [u64; 4],
    // Indexed by session, then class. Only records that carry the reuse flag land here.
    sessions: [[u64; 4]; 2],
    pub invalid: u64,
    pub source_up: bool,
}

fn class(group: &str) -> usize {
    match group.to_ascii_lowercase().as_str() {
        "x25519mlkem768" | "secp256r1mlkem768" | "secp384r1mlkem1024" | "0x11eb" | "0x11ec"
        | "0x11ed" => 0,
        "x25519" | "x448" | "prime256v1" | "secp256r1" | "secp384r1" | "secp521r1" | "p-256"
        | "p-384" | "p-521" | "ffdhe2048" | "ffdhe3072" | "ffdhe4096" | "ffdhe6144"
        | "ffdhe8192" | "0x0017" | "0x0018" | "0x0019" | "0x001d" | "0x001e" | "0x0100"
        | "0x0101" | "0x0102" | "0x0103" | "0x0104" => 1,
        "-" | "" => 2,
        _ => 3,
    }
}

impl Metrics {
    pub fn record(&mut self, line: &[u8]) {
        match Self::parse(line) {
            Some((class, session)) => {
                self.requests[class] += 1;
                if let Some(session) = session {
                    self.sessions[session][class] += 1;
                }
            }
            None => self.invalid += 1,
        }
    }

    // A valid record gives its class and, when the format carries the reuse flag, its session.
    // pqtls1 has no flag. pqtls2 ends with NGINX's $ssl_session_reused: "." or "r".
    fn parse(line: &[u8]) -> Option<(usize, Option<usize>)> {
        let line = line.strip_suffix(b"\r").unwrap_or(line);
        let mut fields = std::str::from_utf8(line).ok()?.split('|');
        let format = fields.next()?;
        let protocol = fields.next()?;
        let group = fields.next()?;
        let reuse = fields.next();
        if fields.next().is_some()
            || !matches!(protocol, "TLSv1" | "TLSv1.1" | "TLSv1.2" | "TLSv1.3")
        {
            return None;
        }
        let session = match (format, reuse) {
            ("pqtls1", None) => None,
            ("pqtls2", Some(".")) => Some(0),
            ("pqtls2", Some("r")) => Some(1),
            _ => return None,
        };
        Some((class(group), session))
    }

    pub fn render(&self) -> String {
        let mut out = String::from("# HELP pqtls_live_requests_total HTTPS access-log requests by negotiated key exchange class.\n# TYPE pqtls_live_requests_total counter\n");
        for (name, count) in CLASSES.iter().zip(self.requests) {
            writeln!(out, "pqtls_live_requests_total{{class=\"{name}\"}} {count}").unwrap();
        }
        out.push_str("# HELP pqtls_live_session_requests_total HTTPS access-log requests in the pqtls2 format, by key exchange class and fresh or resumed TLS session.\n# TYPE pqtls_live_session_requests_total counter\n");
        for (session, counts) in SESSIONS.iter().zip(self.sessions) {
            for (name, count) in CLASSES.iter().zip(counts) {
                writeln!(out, "pqtls_live_session_requests_total{{class=\"{name}\",session=\"{session}\"}} {count}").unwrap();
            }
        }
        writeln!(out, "# HELP pqtls_live_invalid_records_total Invalid or oversized completed log records.\n# TYPE pqtls_live_invalid_records_total counter\npqtls_live_invalid_records_total {}", self.invalid).unwrap();
        writeln!(out, "# HELP pqtls_live_log_source_up Last file poll could read the configured source.\n# TYPE pqtls_live_log_source_up gauge\npqtls_live_log_source_up {}", u8::from(self.source_up)).unwrap();
        out
    }
}

// Preserve a split write across polls. Discard an oversized line through its newline.
#[derive(Default)]
pub struct Lines {
    pending: Vec<u8>,
    oversized: bool,
    pub skip_partial: bool,
}

impl Lines {
    pub fn feed(&mut self, bytes: &[u8], metrics: &mut Metrics) {
        for piece in bytes.split_inclusive(|&b| b == b'\n') {
            let completed = piece.ends_with(b"\n");
            let body = if completed {
                &piece[..piece.len() - 1]
            } else {
                piece
            };
            if !self.skip_partial && !self.oversized {
                if self.pending.len() + body.len() <= 512 {
                    self.pending.extend_from_slice(body);
                } else {
                    self.oversized = true;
                }
            }
            if completed {
                if !self.skip_partial {
                    if self.oversized {
                        metrics.invalid += 1;
                    } else {
                        metrics.record(&self.pending);
                    }
                }
                self.pending.clear();
                self.oversized = false;
                self.skip_partial = false;
            }
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn exact_group_allowlist() {
        for name in [
            "X25519MLKEM768",
            "SecP256r1MLKEM768",
            "SecP384r1MLKEM1024",
            "0x11EC",
        ] {
            assert_eq!(class(name), 0);
        }
        for name in ["X25519", "0x001D", "prime256v1", "ffdhe8192"] {
            assert_eq!(class(name), 1);
        }
        for name in ["", "-"] {
            assert_eq!(class(name), 2);
        }
        for name in [
            "MLKEM768",
            "X25519MLKEM768:X25519",
            "future-value",
            "0xfefe",
        ] {
            assert_eq!(class(name), 3);
        }
    }
    #[test]
    fn handles_boundaries_and_malformed_input() {
        let mut lines = Lines::default();
        let mut m = Metrics::default();
        lines.feed(b"pqtls1|TLSv1.3|X25", &mut m);
        assert_eq!(m.requests, [0; 4]);
        lines.feed(b"519\r\npqtls1|TLSv1.3|-\npqtls1|TLSv1.3|\n", &mut m);
        lines.feed(&[b'x'; 8000], &mut m);
        lines.feed(b"\noldlog\npqtls1|TLSv1.3|X25519|bad\n\xff\n", &mut m);
        assert_eq!(m.invalid, 4);
        assert_eq!(m.requests, [0, 1, 2, 0]);
    }

    #[test]
    fn every_two_chunk_split_gives_the_same_counts() {
        let wire = b"pqtls1|TLSv1.3|0x11ed\r\npqtls1|TLSv1.2|prime256v1\npqtls1|TLSv1.3|\npqtls1|TLSv1.3|new\n";
        for split in 0..=wire.len() {
            let mut lines = Lines::default();
            let mut m = Metrics::default();
            lines.feed(&wire[..split], &mut m);
            lines.feed(&wire[split..], &mut m);
            assert_eq!(m.requests, [1, 1, 1, 1], "split at {split}");
            assert_eq!(m.invalid, 0);
        }
    }

    #[test]
    fn maximum_record_length_is_inclusive_and_parser_recovers() {
        let mut lines = Lines::default();
        let mut m = Metrics::default();
        for size in [512, 513] {
            let mut record = b"pqtls1|TLSv1.3|".to_vec();
            record.resize(size, b'x');
            lines.feed(&record, &mut m);
            lines.feed(b"\n", &mut m);
        }
        lines.feed(b"pqtls1|TLSv1.3|X25519MLKEM768\n", &mut m);
        assert_eq!(m.requests, [1, 0, 0, 1]);
        assert_eq!(m.invalid, 1);
    }

    #[test]
    fn invalid_schema_does_not_inflate_request_totals() {
        let mut m = Metrics::default();
        for bad in [
            &b"pqtls2|TLSv1.3|X25519"[..],
            b"pqtls1||X25519",
            b"pqtls1|TLSv1.3",
            b"pqtls1|TLSv1.3|X25519|extra",
            b"",
            b"pqtls1|TLSv1.3|\xff",
        ] {
            m.record(bad);
        }
        assert_eq!(m.invalid, 6);
        assert_eq!(m.requests, [0; 4]);
    }

    fn session_count(output: &str, class: &str, session: &str) -> Option<u64> {
        let prefix = format!(
            "pqtls_live_session_requests_total{{class=\"{class}\",session=\"{session}\"}} "
        );
        output
            .lines()
            .find_map(|line| line.strip_prefix(prefix.as_str()))
            .and_then(|value| value.parse().ok())
    }

    #[test]
    fn reuse_flag_splits_fresh_from_resumed_requests() {
        let mut m = Metrics::default();
        for line in [
            "pqtls2|TLSv1.3|X25519MLKEM768|.",
            "pqtls2|TLSv1.3|X25519MLKEM768|r",
            "pqtls2|TLSv1.3|0x11ec|r",
            "pqtls2|TLSv1.2|prime256v1|r",
            "pqtls2|TLSv1.3|-|.",
            "pqtls2|TLSv1.3|future-value|.",
        ] {
            m.record(line.as_bytes());
        }
        assert_eq!(m.invalid, 0);
        // The request totals keep their meaning: every valid record, resumed or not.
        assert_eq!(m.requests, [3, 1, 1, 1]);
        let output = m.render();
        for (class, session, count) in [
            ("hybrid", "fresh", 1),
            ("hybrid", "resumed", 2),
            ("classical", "fresh", 0),
            ("classical", "resumed", 1),
            ("missing", "fresh", 1),
            ("missing", "resumed", 0),
            ("unknown", "fresh", 1),
            ("unknown", "resumed", 0),
        ] {
            assert_eq!(
                session_count(&output, class, session),
                Some(count),
                "{class} {session}"
            );
        }
    }

    #[test]
    fn records_without_a_reuse_flag_stay_out_of_the_session_split() {
        let mut m = Metrics::default();
        m.record(b"pqtls1|TLSv1.3|X25519MLKEM768");
        m.record(b"pqtls1|TLSv1.2|prime256v1");
        assert_eq!(m.invalid, 0);
        assert_eq!(m.requests, [1, 1, 0, 0]);
        let output = m.render();
        for class in CLASSES {
            for session in ["fresh", "resumed"] {
                assert_eq!(
                    session_count(&output, class, session),
                    Some(0),
                    "{class} {session}"
                );
            }
        }
    }

    #[test]
    fn reuse_flag_must_be_exactly_r_or_dot() {
        let mut m = Metrics::default();
        let bad = [
            &b"pqtls2|TLSv1.3|X25519|"[..],
            b"pqtls2|TLSv1.3|X25519|R",
            b"pqtls2|TLSv1.3|X25519|reused",
            b"pqtls2|TLSv1.3|X25519|r|extra",
            b"pqtls2||X25519|r",
            b"pqtls1|TLSv1.3|X25519|r",
            b"pqtls1|TLSv1.3|X25519|.",
            b"pqtls3|TLSv1.3|X25519|r",
        ];
        for line in bad {
            m.record(line);
        }
        assert_eq!(m.invalid, bad.len() as u64);
        assert_eq!(m.requests, [0; 4]);
        let output = m.render();
        for class in CLASSES {
            for session in ["fresh", "resumed"] {
                assert_eq!(
                    session_count(&output, class, session),
                    Some(0),
                    "{class} {session}"
                );
            }
        }
    }

    #[test]
    fn reuse_flag_survives_every_two_chunk_split() {
        let wire = b"pqtls2|TLSv1.3|0x11ed|r\r\npqtls2|TLSv1.2|prime256v1|.\npqtls1|TLSv1.3|\npqtls2|TLSv1.3|new|r\n";
        for split in 0..=wire.len() {
            let mut lines = Lines::default();
            let mut m = Metrics::default();
            lines.feed(&wire[..split], &mut m);
            lines.feed(&wire[split..], &mut m);
            assert_eq!(m.requests, [1, 1, 1, 1], "split at {split}");
            assert_eq!(m.invalid, 0);
            let output = m.render();
            assert_eq!(
                session_count(&output, "hybrid", "resumed"),
                Some(1),
                "split at {split}"
            );
            assert_eq!(
                session_count(&output, "classical", "fresh"),
                Some(1),
                "split at {split}"
            );
            assert_eq!(
                session_count(&output, "unknown", "resumed"),
                Some(1),
                "split at {split}"
            );
            assert_eq!(
                session_count(&output, "missing", "fresh"),
                Some(0),
                "split at {split}"
            );
        }
    }

    #[test]
    fn session_split_exposes_a_fixed_set_of_series() {
        let mut m = Metrics::default();
        for i in 0..128 {
            m.record(format!("pqtls2|TLSv1.3|future-group-{i}|r").as_bytes());
        }
        let output = m.render();
        assert_eq!(
            output
                .lines()
                .filter(|s| s.starts_with("pqtls_live_session_requests_total{"))
                .count(),
            8
        );
        assert!(!output.contains("future-group"));
        assert_eq!(session_count(&output, "unknown", "resumed"), Some(128));
        // The original request series are unchanged in name, labels and number.
        assert_eq!(
            output
                .lines()
                .filter(|s| s.starts_with("pqtls_live_requests_total{"))
                .count(),
            4
        );
        assert!(output.contains("pqtls_live_requests_total{class=\"unknown\"} 128\n"));
    }

    #[test]
    fn unknown_names_do_not_become_prometheus_labels() {
        let mut m = Metrics::default();
        for i in 0..128 {
            m.record(format!("pqtls1|TLSv1.3|future-group-{i}").as_bytes());
        }
        let output = m.render();
        assert_eq!(
            output
                .lines()
                .filter(|s| s.starts_with("pqtls_live_requests_total{"))
                .count(),
            4
        );
        assert!(!output.contains("future-group"));
        assert!(output.contains("pqtls_live_requests_total{class=\"unknown\"} 128\n"));
    }

    #[test]
    fn skipped_startup_fragment_is_discarded_until_its_newline() {
        let mut lines = Lines {
            skip_partial: true,
            ..Default::default()
        };
        let mut m = Metrics::default();
        lines.feed(&[b'x'; 800], &mut m);
        lines.feed(b"\npqtls1|TLSv1.3|0x11eb\n", &mut m);
        assert_eq!(m.invalid, 0);
        assert_eq!(m.requests, [1, 0, 0, 0]);
    }
}
