use crate::metrics::{Lines, Metrics};
use std::fs::{File, Metadata};
use std::io::{self, Read, Seek, SeekFrom};
use std::os::unix::fs::MetadataExt;
use std::path::Path;
use std::sync::{Arc, Mutex};
use std::thread;
use std::time::{Duration, Instant};

struct Source {
    file: File,
    id: (u64, u64),
    offset: u64,
    lines: Lines,
}

fn id(m: &Metadata) -> (u64, u64) {
    (m.dev(), m.ino())
}

impl Source {
    fn open(path: &Path, skip_history: bool) -> io::Result<Self> {
        let mut file = File::open(path)?;
        let m = file.metadata()?;
        if !m.is_file() {
            return Err(io::Error::new(
                io::ErrorKind::InvalidInput,
                "expected a regular log file",
            ));
        }
        let mut lines = Lines::default();
        let mut offset = 0;
        if skip_history && m.len() > 0 {
            file.seek(SeekFrom::Start(m.len() - 1))?;
            let mut last = [0];
            file.read_exact(&mut last)?;
            lines.skip_partial = last[0] != b'\n';
            offset = m.len();
        }
        Ok(Self {
            file,
            id: id(&m),
            offset,
            lines,
        })
    }

    // Limit work per poll so we can publish health even during sustained traffic.
    fn consume(&mut self, metrics: &Mutex<Metrics>) -> io::Result<bool> {
        if self.file.metadata()?.len() < self.offset {
            self.file.rewind()?;
            self.offset = 0;
            self.lines = Lines::default();
        }
        let mut buf = [0; 16384];
        for _ in 0..64 {
            let n = self.file.read(&mut buf)?;
            if n == 0 {
                return Ok(true);
            }
            self.offset += n as u64;
            self.lines.feed(&buf[..n], &mut metrics.lock().unwrap());
        }
        Ok(false)
    }
}

pub struct Settings {
    pub poll_ms: u64,
    pub retry_ms: u64,
    pub max_ms: u64,
    pub max_retries: Option<u64>,
}

pub fn follow(path: &Path, from_start: bool, metrics: Arc<Mutex<Metrics>>, settings: Settings) {
    let mut used: u64 = 0;
    let mut delay = settings.retry_ms;
    let mut source: Option<Source> = None;
    // A file first created after startup should be read from its beginning.
    let mut skip_history = !from_start;
    let mut previous_error = None;
    let mut retired: Option<(Source, Instant)> = None;
    loop {
        let result = (|| -> io::Result<bool> {
            // NGINX workers can finish writes to the previous file after rename.
            if let Some((old, last_active)) = retired.as_mut() {
                let previous_offset = old.offset;
                let caught_up = old.consume(&metrics)?;
                if old.offset != previous_offset {
                    *last_active = Instant::now();
                }
                if caught_up && last_active.elapsed() >= Duration::from_secs(5) {
                    retired = None;
                }
            }
            if source.is_none() {
                match Source::open(path, skip_history) {
                    Ok(file) => {
                        source = Some(file);
                        skip_history = false;
                    }
                    Err(e) => {
                        if e.kind() == io::ErrorKind::NotFound {
                            skip_history = false;
                        }
                        return Err(e);
                    }
                }
            }
            let active = source.as_mut().unwrap();
            let caught_up = active.consume(&metrics)?;
            let named = std::fs::metadata(path)?;
            if caught_up && active.id != id(&named) {
                // A rename/create rotation starts a new record stream.
                let next = Source::open(path, false)?;
                let old = source.replace(next).unwrap();
                retired = Some((old, Instant::now()));
                return Ok(false);
            }
            Ok(caught_up)
        })();
        metrics.lock().unwrap().source_up = result.is_ok();
        let error = result.as_ref().err().map(|e| e.kind());
        if error != previous_error {
            match &result {
                Err(e) => eprintln!("WARN log source {}: {e}", path.display()),
                Ok(_) => eprintln!("Log source {} recovered", path.display()),
            }
            previous_error = error;
        }
        if result.is_err() {
            if settings.max_retries.is_some_and(|limit| used >= limit) {
                eprintln!(
                    "ERROR log source {} stopped after {used} retries",
                    path.display()
                );
                return;
            }
            used = used.saturating_add(1);
            thread::sleep(Duration::from_millis(delay));
            delay = delay.saturating_mul(2).min(settings.max_ms);
        } else {
            used = 0;
            delay = settings.retry_ms;
            if matches!(result, Ok(true)) {
                thread::sleep(Duration::from_millis(settings.poll_ms));
            }
        }
    }
}
