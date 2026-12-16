"""Local durable work queue. One worker owns a database, producers append concurrently."""
from contextlib import contextmanager
import json
import os
from pathlib import Path
import sqlite3
import time


class QueueError(Exception):
    pass


NO_FILE = "the queue needs the path of a database file"


@contextmanager
def database(path):
    if not str(path).strip():
        raise QueueError(NO_FILE)
    db = sqlite3.connect(path, timeout=10)
    db.row_factory = sqlite3.Row
    try:
        # SQLite names no file for a database in memory. Its jobs would be gone when this process ends.
        if not db.execute("PRAGMA database_list").fetchone()["file"]:
            raise QueueError(NO_FILE)
        db.execute("PRAGMA journal_mode=WAL")
        db.execute("PRAGMA foreign_keys=ON")
        db.executescript("""
            CREATE TABLE IF NOT EXISTS events (
                id TEXT PRIMARY KEY, type TEXT NOT NULL, created REAL NOT NULL
            );
            CREATE TABLE IF NOT EXISTS jobs (
                seq INTEGER PRIMARY KEY, event_id TEXT NOT NULL REFERENCES events(id) ON DELETE CASCADE,
                target TEXT NOT NULL, spec TEXT NOT NULL, state TEXT NOT NULL DEFAULT 'pending',
                starts INTEGER NOT NULL DEFAULT 0, result TEXT, finished REAL,
                UNIQUE(event_id,target)
            );
            CREATE INDEX IF NOT EXISTS jobs_by_state ON jobs(state,seq);
        """)
        yield db
    finally:
        db.close()


@contextmanager
def worker_lock(path):
    lockpath = str(Path(path).resolve()) + ".worker.lock"
    with open(lockpath, "a+b") as lock:
        if os.name == "nt":
            import msvcrt
            if lock.tell() == 0:
                lock.write(b"0")
                lock.flush()
            lock.seek(0)
            try:
                msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
            except OSError as exc:
                raise QueueError("worker already active or lock unavailable") from exc
        else:
            import fcntl
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError as exc:
                raise QueueError("worker already active") from exc
        # Closing the descriptor releases the OS lock, including after process death.
        yield


def enqueue(db, event, jobs, capacity):
    with db:
        db.execute("BEGIN IMMEDIATE")
        return admit(db, event, jobs, capacity)


def admit(db, event, jobs, capacity):
    """Caller owns the write transaction; validate the full fan-out before insertion."""
    row = db.execute("SELECT type FROM events WHERE id=?", (event["id"],)).fetchone()
    if row:
        if row["type"] != event["type"]:
            raise QueueError("id_conflict")
        return "duplicate"
    used = db.execute("SELECT count(*) FROM jobs WHERE state IN ('pending','running')").fetchone()[0]
    if used + len(jobs) > capacity:
        raise QueueError("queue_full")
    db.execute("INSERT INTO events VALUES(?,?,?)", (event["id"], event["type"], time.time()))
    db.executemany("INSERT INTO jobs(event_id,target,spec) VALUES(?,?,?)",
                   [(event["id"], name, json.dumps(job)) for name, job in jobs])
    return "queued"


def take(db):
    with db:
        row = db.execute("SELECT * FROM jobs WHERE state='pending' ORDER BY seq LIMIT 1").fetchone()
        if row:
            db.execute("UPDATE jobs SET state='running',starts=starts+1 WHERE seq=?", (row["seq"],))
    return row


def finish(db, row, result):
    with db:
        db.execute("UPDATE jobs SET state='done',result=?,finished=? WHERE seq=?",
                   (json.dumps(result), time.time(), row["seq"]))


def recover(db, limit, unrepeatable=None):
    """Start interrupted jobs again within the limit. A job that unrepeatable gives a reason for is ended."""
    rows = db.execute("SELECT * FROM jobs WHERE state='running' ORDER BY seq").fetchall()
    for row in rows:
        spec = json.loads(row["spec"])
        reason = unrepeatable(spec) if unrepeatable is not None else None
        if reason is None and row["starts"] <= limit:
            with db:
                db.execute("UPDATE jobs SET state='pending' WHERE seq=?", (row["seq"],))
            yield {"level": "warning", "code": "interrupted_job_requeued", "id": row["event_id"], "target": row["target"]}
        else:
            result = dict(id=row["event_id"], target=row["target"], kind=spec["kind"], status="error",
                          level="error", reason=reason or "interrupted_job_budget_exhausted", exit_code=2)
            finish(db, row, result)
            yield result


def lookup(db, event_id):
    rows = db.execute("SELECT target,state,starts,result FROM jobs WHERE event_id=? ORDER BY seq", (event_id,))
    items = [{"target": r["target"], "state": r["state"], "starts": r["starts"],
              "result": json.loads(r["result"]) if r["result"] else None} for r in rows]
    if not items:
        raise QueueError("unknown_event_id")
    return items


def prune(db, age):
    with db:
        cursor = db.execute("""
            DELETE FROM events WHERE id IN (
              SELECT event_id FROM jobs GROUP BY event_id
              HAVING count(finished)=count(*) AND max(finished) < ?
            )""", (time.time() - age,))
        return cursor.rowcount
