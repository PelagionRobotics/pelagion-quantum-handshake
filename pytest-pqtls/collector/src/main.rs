mod follow;
mod metrics;

use metrics::Metrics;
use std::env;
use std::io::{self, Read, Write};
use std::net::{SocketAddr, TcpListener, TcpStream};
use std::path::PathBuf;
use std::sync::{Arc, Mutex};
use std::thread;
use std::time::{Duration, Instant};

const USAGE: &str = "pqtls-collector --log PATH [--listen ADDRESS:PORT] [--from-start] [--poll-ms N] [--retry-ms N] [--retry-max-ms N] [--max-retries N]\nDefaults: listen on 127.0.0.1:9469 and follow new entries only. GET /metrics for Prometheus.";

struct Config {
    log: PathBuf,
    listen: SocketAddr,
    from_start: bool,
    follow: follow::Settings,
}

fn config() -> Result<Option<Config>, String> {
    let mut args = env::args().skip(1);
    let mut log = None;
    let mut listen = "127.0.0.1:9469".parse().unwrap();
    let mut from_start = false;
    let mut poll_ms = 100;
    let mut retry_ms = 100;
    let mut retry_max_ms = None;
    let mut max_retries = None;
    while let Some(arg) = args.next() {
        match arg.as_str() {
            "--help" | "-h" => {
                println!("{USAGE}");
                return Ok(None);
            }
            "--version" => {
                println!("pqtls-collector {}", env!("CARGO_PKG_VERSION"));
                return Ok(None);
            }
            "--log" => log = Some(args.next().ok_or("--log needs a path")?.into()),
            "--listen" => {
                listen = args
                    .next()
                    .ok_or("--listen needs an address")?
                    .parse()
                    .map_err(|_| "invalid socket address")?
            }
            "--from-start" => from_start = true,
            "--poll-ms" | "--retry-ms" | "--retry-max-ms" | "--max-retries" => {
                let value: u64 = args
                    .next()
                    .ok_or_else(|| format!("{arg} needs a number"))?
                    .parse()
                    .map_err(|_| format!("invalid {arg}"))?;
                if arg != "--max-retries" && value == 0 {
                    return Err(format!("{arg} must be positive"));
                }
                match arg.as_str() {
                    "--poll-ms" => poll_ms = value,
                    "--retry-ms" => retry_ms = value,
                    "--retry-max-ms" => retry_max_ms = Some(value),
                    _ => max_retries = Some(value),
                }
            }
            _ => return Err(format!("unknown argument {arg}")),
        }
    }
    let max_ms = retry_max_ms.unwrap_or(retry_ms);
    if max_ms < retry_ms {
        return Err("--retry-max-ms must be at least --retry-ms".into());
    }
    Ok(Some(Config {
        log: log.ok_or("--log is required")?,
        listen,
        from_start,
        follow: follow::Settings {
            poll_ms,
            retry_ms,
            max_ms,
            max_retries,
        },
    }))
}

fn serve(mut stream: TcpStream, metrics: &Mutex<Metrics>) -> io::Result<()> {
    // Limit both total header time and memory, even with fragmented reads.
    let deadline = Instant::now() + Duration::from_secs(2);
    let mut header = [0; 8192];
    let mut len = 0;
    let (status, body) = loop {
        let remaining = deadline.saturating_duration_since(Instant::now());
        if remaining.is_zero() {
            return Ok(());
        }
        stream.set_read_timeout(Some(remaining))?;
        let n = stream.read(&mut header[len..])?;
        if n == 0 {
            return Ok(());
        }
        len += n;
        if header[..len].windows(4).any(|s| s == b"\r\n\r\n") {
            let line = header[..len]
                .split(|&b| b == b'\r')
                .next()
                .unwrap_or_default();
            break match line {
                b"GET /metrics HTTP/1.1" | b"GET /metrics HTTP/1.0" => {
                    let snapshot = metrics.lock().unwrap().clone();
                    ("200 OK", snapshot.render())
                }
                _ => ("404 Not Found", "Not found\n".into()),
            };
        }
        if len == header.len() {
            break ("431 Request Header Fields Too Large", String::new());
        }
    };
    stream.set_write_timeout(Some(Duration::from_secs(2)))?;
    write!(stream, "HTTP/1.1 {status}\r\nContent-Type: text/plain; version=0.0.4; charset=utf-8\r\nContent-Length: {}\r\nConnection: close\r\n\r\n{body}", body.len())
}

fn main() -> Result<(), Box<dyn std::error::Error>> {
    let Some(c) = config().map_err(|e| format!("{e}\n{USAGE}"))? else {
        return Ok(());
    };
    let listener = TcpListener::bind(c.listen)?;
    let metrics = Arc::new(Mutex::new(Metrics::default()));
    let shared = Arc::clone(&metrics);
    thread::spawn(move || follow::follow(&c.log, c.from_start, shared, c.follow));
    eprintln!("Listening on {}", listener.local_addr()?);
    for stream in listener.incoming() {
        match stream {
            Ok(client) => {
                let _ = serve(client, &metrics);
            }
            Err(e)
                if matches!(
                    e.kind(),
                    io::ErrorKind::Interrupted | io::ErrorKind::ConnectionAborted
                ) =>
            {
                continue
            }
            Err(e) => return Err(e.into()),
        }
    }
    Ok(())
}
