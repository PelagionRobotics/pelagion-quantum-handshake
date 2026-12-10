# Running checks on events

Install the wheel in a Python environment that can run the probe and drift checks. Copy `runner.example.json`, replace the example origin with one you operate, and supply your reviewed baseline and NGINX paths. Paths in a target's argument list resolve relative to the directory containing the registry. The runner uses its own interpreter for the checks. Probe targets are HTTPS only; the runner does not run the opt-in SSH, mail or PostgreSQL protocol checks. The `fixture` target kind runs a trusted pytest suite with the plugin loaded. Point its arguments at your own tests, install their dependencies, and set `PQTLS_PYTHON` if a separate helper interpreter is required. Keep the fixture target's working tree and tests under the same trust boundary as a CI job.

## Choose a delivery mode

| Mode | Input and execution | Output |
| --- | --- | --- |
| Event trigger | Invoke `pqtls-run trigger` from a successful deploy or reload hook. Each event type routes to its configured targets. | One JSON result per target. The exit code can gate the pipeline. |
| Stream | Pipe one JSON object per line into `pqtls-run stream`. Each complete event starts immediately. | Flushes one result per target after processing each event, while stdin stays open. |
| Batch | Pipe the same format into `pqtls-run batch --batch-size 25`. Execution starts when the batch fills or input closes. Targets run sequentially. | One JSON object per batch, with results grouped by input event. EOF flushes the final partial batch. |
| Queued delivery | Add `--queue /path/to/checks.sqlite` to any input mode. Admissions in a batch share a transaction. | Producer acknowledges after commit. A separate local worker executes the checks and saves the results. |

For a deployment pipeline, give each event a stable ID from that pipeline. For a reload hook, submit only after the reload succeeds.

```sh
pqtls-run trigger --config checks.json --type deployment.finished --id "deploy-$CI_PIPELINE_ID"
pqtls-run stream --config checks.json < events.ndjson
pqtls-run batch --batch-size 25 --config checks.json < events.ndjson
```

An example input line is `{"id":"reload-42","type":"nginx.reloaded"}`. For the fixture example, the `ci.test` event selects the packaged upload suite when the registry lives in the original `execution` directory. An event supplies only its ID and registered type. Operators control the endpoints, arguments and routing through the registry. A CI step, service hook or message consumer can invoke the CLI. A web-facing event receiver requires a separate adapter.

## Retry settings

By default, the Python checks run once. Set `retries` to the number of **additional attempts**. For example, 2 permits 3 total attempts. Configure a runner-wide policy under `retry`, a check-type override under `check_types`, and an optional `retry` on each target. Dictionaries merge in that order. The named operation then overrides the effective settings for that operation. A per-reason budget can reduce the total. The target's `deadline` bounds the complete managed check including retries and backoff (default 120 seconds).

| Field | Meaning | Default |
| --- | --- | --- |
| `retries` | Maximum additional attempts per operation in one job | 0 |
| `delay`, `factor`, `cap` | First wait in seconds, multiplier (1 for fixed delay), maximum wait in seconds | 0.25, 2, 10 |
| `jitter` | Fraction from 0 to 1. Sample each wait uniformly between the current capped delay × (1 − jitter) and the current capped delay. | 0 |
| `operations` | Override individual operations. Available names are `probe`, `resolve`, `config`, `hybrid_capable`, `classical_only`, `tls12`, `metrics` and `helper_start`. | Inherit |
| `reason_limits` | Additional attempts allowed for one cause. Use 0 to disable that cause. Supported causes are `timeout`, `dns`, `name_resolution`, `connection_error`, `nginx_timeout`, `io_transient`, `helper_timeout` and `helper_busy`. | Operation budget |

For instance, the sample gives the API probe at most one retry after a timeout, gives all jobs at most one DNS retry for the probe's `dns` reason, and disables retries of the NGINX configuration dump. The drift resolver uses the separate reason `name_resolution`. On a mixed sequence of transient errors, each per-reason cap and the operation-wide total apply.

For standalone tools, put the inner retry policy in its own JSON file and use the public options below. Environment defaults from `PQTLS_RETRY_JSON` are merged with the file. The standalone `--retries` option overrides general and operation retry counts, with per-reason caps still in effect. Managed jobs use the resolved registry policy.

```sh
pqtls-check https://api.example.test --retry-config retry.json --require-hybrid
pqtls-drift check --baseline approved.json --config /etc/nginx/nginx.conf --retries 0
pytest --pqtls-retry-config retry.json --pqtls-helper-retries 2
```

A classical negotiation, a certificate verification failure, an explicit TLS rejection and confirmed drift are terminal observations for their respective operations. Helper retries cover startup only. Normal check retries never rerun a pytest assertion or an application request. Crash recovery can replay a whole queued suite, so choose `--crash-retries 0` for tests with non-repeatable effects. A transient snapshot-write error can repeat publication without repeating the handshake. Standalone commands write retry warnings and exhaustion errors as JSON to stderr. The managed runner includes those diagnostics with the result.

## Managed fixture deadlines on Linux and WSL2

Inline and queued fixture jobs run pytest in a new session and put helper attempts and credentials under a private per-job directory. After the deadline, or if processes remain when pytest exits, the runner gives the owned process group up to one second after TERM and up to one second after KILL, then allows a short direct-child reap. This cleanup grace is separate from the job deadline. Output is captured without waiting for pipe EOF. A deadline still reports `job_deadline` and exit 2, without a raw child exit code.

The runner needs readable Linux `/proc` and must be the sole reaper of its pytest child. It checks for live members before removing its directory; pytest exit alone does not establish cleanup. This covers the trusted fixture and helpers that inherit the job's process group. It is not a sandbox for tests that detach processes or move helper files out of the private directory. If cleanup cannot be verified, the result includes a `fixture_cleanup_unverified` diagnostic with the scratch location and does not report success. The runner retains scratch when it cannot prove the processes have stopped. Other platforms keep the existing subprocess behavior; native Windows is not a release gate for TLS descendant cleanup.

## Queue operations and failure handling

Create the database in a writable directory on persistent local storage, and run a worker on the same host. The producer saves each check's arguments and resolved retry policy. Keep referenced CA, baseline and configuration files available to the worker.

```sh
pqtls-run trigger --config checks.json --type nginx.reloaded --id reload-42 --queue ./checks.sqlite --capacity 500
pqtls-run work --queue ./checks.sqlite --follow --poll 0.5 --crash-retries 1
pqtls-run result --queue ./checks.sqlite --id reload-42
pqtls-run prune --queue ./checks.sqlite --older-than 604800
```

- A database accepts concurrent producers and one worker. All targets for a single event enter the queue together. An event exceeding capacity returns `queue_full` and exit 2. Configure producers with the same capacity and resubmit a rejected event when space is available. The default capacity is 10,000 outstanding jobs.
- Presenting the same ID and type again returns `duplicate` while the event is retained. A conflicting type returns `id_conflict`. Inline runs execute for every input, including repeated IDs.
- The worker saves a completed result before emitting it. If interrupted before committing the result, it can replay the job. The default allows one extra start. `--crash-retries 0` records an explicit interrupted-job error on recovery. A worker crash is not a job deadline: if the worker is killed, its child processes can keep running and fixture scratch can remain. Treat external effects such as metric publication as repeatable. This queue is designed for local, at-least-once processing with bounded crash recovery.
- `work` drains pending jobs and exits. `--limit N` bounds a run, and `--follow` waits for more events. `result` returns the pending, running or completed state, the start count and any saved evidence. Its exit code describes the lookup. Read the stored job exit code for the check outcome. Pruning removes completed records and their deduplication history.
- Invalid events yield an error identifying the line, and later inputs continue. Invalid runner configuration, storage errors, a per-job deadline or a failed check process produce errors. The managed job's `exit_code` is 0 for success, 1 for a policy violation or failed tests, and 2 for an inconclusive check or operational error. A completed classical probe returns 0 in report-only mode and 1 with `--require-hybrid`. For a batch or drain, the greatest exit code wins. A queued producer exit of 0 acknowledges admission only.
- `child_exit_code`, when available, is the raw child return code (negative on Unix if a signal terminated the child). It is absent on timeout or start failure. Fixture results keep the raw code in `pytest_exit_code` as well, alongside the suite verdict and final summary line when available. Pytest configuration or collection errors map to managed exit 2. Failure to write a requested metrics snapshot also maps to managed exit 2 with `reason: metrics_write_failed` and preserves the raw pytest exit and summary.
- A job with `status: "error"` can still carry structured child `diagnostics` and parseable probe or drift `evidence`. For requested metrics writes, the runner uses the producer's exit code and diagnostics such as `metrics_write_failed` to report publication errors. A hard deadline can interrupt a check before it emits complete evidence. Restrict database and log access to the operators handling that evidence.

## Collector and integrations

The separate Rust process continuously follows NGINX logs. Its `--poll-ms`, `--retry-ms`, `--retry-max-ms` and `--max-retries` options control polling and source recovery per collector. It defaults to a 100 ms poll and a fixed 100 ms retry with unlimited attempts. A successful read resets the consecutive failure budget. Set a higher maximum delay for capped exponential backoff. On exhaustion, the follower stops, keeps the metrics endpoint available and reports `pqtls_live_log_source_up 0`. Restart it after correcting the source. Partial and malformed log records continue to use the collector's existing bounded parser and counters.

The GitLab Pushgateway example exposes `PQTLS_PUSH_RETRIES`, `PQTLS_PUSH_RETRY_DELAY` and `PQTLS_PUSH_TIMEOUT` for curl delivery. Alertmanager continues to own Slack notification grouping and delivery. Job retry settings apply to checks. Configure notification timing in the [Slack integration](../monitoring/slack/README.md).
