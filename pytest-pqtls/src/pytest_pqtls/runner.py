"""Dispatch named TLS checks from individual events, JSON Lines streams or a local durable queue."""
import argparse
from contextlib import nullcontext
import json
import sqlite3
import sys
import time

from . import jobqueue as queue
from . import jobs, retries


def output(record):
    print(json.dumps(record, separators=(",", ":"), ensure_ascii=True), flush=True)


# The process exit over several job exits, in the order of the pqtls-scan-check gate: 2 (incomplete)
# over 3 (refused) over 1 (classical) over 0. Any other value ranks by its number, as with max().
_RANK = {0: 0, 1: 1, 3: 2, 2: 3}


def worst(*codes):
    return max(codes, key=lambda code: _RANK.get(code, code))


def positive(value):
    n = int(value)
    if n < 1:
        raise argparse.ArgumentTypeError("must be a positive integer")
    return n


def nonnegative(value):
    n = int(value)
    if n < 0:
        raise argparse.ArgumentTypeError("must be a nonnegative integer")
    return n


def process_line(item, registry, db, capacity):
    line_no, line = item
    try:
        event = json.loads(line)
        targets = jobs.resolve_event(event, registry)
        if db is not None:
            status = queue.admit(db, event, targets, capacity)
            return [{"id": event["id"], "status": status, "exit_code": 0}]
        return [jobs.execute(event["id"], name, spec) for name, spec in targets]
    except (ValueError, queue.QueueError) as exc:
        return [{"level": "error", "status": "error", "line": line_no, "reason": str(exc), "exit_code": 2}]


def consume(args, registry, db):
    from itertools import islice
    code = 0
    size = getattr(args, "batch_size", 1)
    events = (json.dumps({"id": args.id, "type": args.type}),) if args.cmd == "trigger" else sys.stdin
    source = enumerate(events, 1)
    while chunk := list(islice(source, size)):
        with db if db is not None else nullcontext():
            if db is not None:
                db.execute("BEGIN IMMEDIATE")
            groups = [process_line(item, registry, db, args.capacity) for item in chunk]
        # Publish queue acknowledgements only after the transaction commits.
        code = worst(code, *(r["exit_code"] for group in groups for r in group))
        if args.cmd == "batch":
            output({"events": groups})
        else:
            for group in groups:
                for record in group:
                    output(record)
    return code


def work(args, db):
    processed = code = 0
    with queue.worker_lock(args.queue):
        for record in queue.recover(db, args.crash_retries, jobs.unrepeatable):
            code = worst(code, record.get("exit_code", 0))
            output(record)
        while args.limit is None or processed < args.limit:
            row = queue.take(db)
            if row is None:
                if not args.follow:
                    break
                time.sleep(args.poll)
                continue
            result = jobs.execute(row["event_id"], row["target"], json.loads(row["spec"]))
            queue.finish(db, row, result)
            output(result)
            processed += 1
            code = worst(code, result["exit_code"])
    return code


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__)
    sub = cli.add_subparsers(dest="cmd", required=True)
    for name in ["trigger", "stream", "batch"]:
        parser = sub.add_parser(name)
        parser.add_argument("--config", required=True)
        parser.add_argument("--queue", help="Enqueue in this SQLite file instead of running inline")
        parser.add_argument("--capacity", type=positive, default=10000, help="Maximum outstanding queued jobs")
        if name == "batch":
            parser.add_argument("--batch-size", type=positive, default=50, help="Maximum events per output batch")
        if name == "trigger":
            parser.add_argument("--id", required=True)
            parser.add_argument("--type", required=True)
    worker = sub.add_parser("work")
    worker.add_argument("--queue", required=True)
    worker.add_argument("--follow", action="store_true")
    worker.add_argument("--limit", type=positive, help="Maximum jobs to complete before exiting")
    worker.add_argument("--poll", type=float, default=.25, help="Idle queue poll interval in seconds")
    worker.add_argument("--crash-retries", type=nonnegative, default=1, help="Additional starts after worker interruption")
    get = sub.add_parser("result")
    get.add_argument("--queue", required=True)
    get.add_argument("--id", required=True)
    prune = sub.add_parser("prune")
    prune.add_argument("--queue", required=True)
    prune.add_argument("--older-than", type=positive, required=True, help="Remove completed events older than this many seconds")
    args = cli.parse_args(argv)
    try:
        if args.cmd == "work":
            jobs.bounded_seconds(args.poll)
        registry = jobs.read_config(args.config) if hasattr(args, "config") else None
        # Only a missing option means "run the checks now". An empty value is an error.
        with queue.database(args.queue) if args.queue is not None else nullcontext(None) as db:
            if args.cmd == "work":
                return work(args, db)
            if args.cmd == "result":
                output({"id": args.id, "jobs": queue.lookup(db, args.id)})
                return 0
            if args.cmd == "prune":
                output({"pruned": queue.prune(db, args.older_than)})
                return 0
            return consume(args, registry, db)
    except BrokenPipeError:
        return 2
    except (OSError, sqlite3.Error, ValueError, queue.QueueError) as exc:
        retries.emit("error", "runner_error", detail=str(exc))
        return 2
    except KeyboardInterrupt:
        retries.emit("warning", "interrupted")
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
