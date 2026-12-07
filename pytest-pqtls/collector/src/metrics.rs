use std::fmt::Write as _;

const CLASSES: [&str; 4] = ["hybrid", "classical", "missing", "unknown"];

#[derive(Default, Clone)]
pub struct Metrics {
    requests: [u64; 4],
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
        let line = line.strip_suffix(b"\r").unwrap_or(line);
        if let Ok(text) = std::str::from_utf8(line) {
            let mut fields = text.split('|');
            if let (
                Some("pqtls1"),
                Some("TLSv1" | "TLSv1.1" | "TLSv1.2" | "TLSv1.3"),
                Some(group),
                None,
            ) = (fields.next(), fields.next(), fields.next(), fields.next())
            {
                self.requests[class(group)] += 1;
                return;
            }
        }
        self.invalid += 1;
    }

    pub fn render(&self) -> String {
        let mut out = String::from("# HELP pqtls_live_requests_total HTTPS access-log requests by negotiated key exchange class.\n# TYPE pqtls_live_requests_total counter\n");
        for (name, count) in CLASSES.iter().zip(self.requests) {
            writeln!(out, "pqtls_live_requests_total{{class=\"{name}\"}} {count}").unwrap();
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
