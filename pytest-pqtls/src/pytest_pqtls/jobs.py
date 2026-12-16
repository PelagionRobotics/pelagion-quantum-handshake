"""Resolve trusted check definitions and execute events as isolated CLI invocations."""
import errno
import json
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time

from . import retries

NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}")
MODULES = {"fixture": ("pytest", ["-q"]), "probe": ("pytest_pqtls.probe", []), "drift": ("pytest_pqtls.drift", ["check"])}
# Enforcement exits; a completed report-only probe always exits 0.
CHECK_EXITS = {
    "probe": {"hybrid": 0, "classical": 1, "inconclusive": 2, "refused": 3},
    "drift": {"match": 0, "drift": 1, "inconclusive": 2},
}
_MANAGED_FIXTURE_ROOT = "_PQTLS_MANAGED_FIXTURE_ROOT"
_TERM_GRACE = 1
_KILL_GRACE = 1


def identifier(value, label):
    if not isinstance(value, str) or not NAME.fullmatch(value):
        raise ValueError(f"invalid {label}")
    return value


def bounded_seconds(value):
    if type(value) not in (int, float) or not 0 < value <= 2**31 - 1:
        raise ValueError("timeout must be positive and within the supported timer range")
    return value


def managed_retry_option(name):
    # The probe and drift parsers accept abbreviations: --retri and --retry are the
    # shortest unique prefixes; --retr matches both and argparse rejects it. Pytest
    # disables abbreviations, so its options need their full names.
    return (name.startswith("--retri") and "--retries".startswith(name)
            or name.startswith("--retry") and "--retry-config".startswith(name)
            or name in ("--pqtls-retry-config", "--pqtls-helper-retries"))


def read_config(path):
    path = Path(path).resolve()
    cfg = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(cfg, dict) or set(cfg) - {"retry", "check_types", "targets", "events"}:
        raise ValueError("invalid runner configuration keys")
    default = retries.validate(cfg.get("retry", {}))
    kinds = cfg.get("check_types", {})
    if not isinstance(kinds, dict) or set(kinds) - MODULES.keys():
        raise ValueError("unknown check type")
    for policy in kinds.values():
        retries.validate(policy)
    targets = cfg.get("targets")
    if not isinstance(targets, dict) or not targets:
        raise ValueError("supply at least one named target")
    jobs = {}
    for name, spec in targets.items():
        identifier(name, "target name")
        if not isinstance(spec, dict) or set(spec) - {"kind", "args", "retry", "deadline"}:
            raise ValueError(f"invalid target configuration: {name}")
        kind = spec.get("kind")
        if not isinstance(kind, str) or kind not in MODULES:
            raise ValueError(f"unknown check kind for {name}")
        args = spec.get("args")
        if not isinstance(args, list) or not args or not all(isinstance(a, str) and "\0" not in a for a in args):
            raise ValueError(f"invalid check arguments for {name}")
        if any(a in ("-h", "--help") or managed_retry_option(a.split("=")[0]) for a in args):
            raise ValueError("configure managed retries in the target policy")
        jobs[name] = dict(kind=kind, args=args, cwd=str(path.parent),
                          retry=retries.merge(default, kinds.get(kind, {}), retries.validate(spec.get("retry", {}))),
                          deadline=bounded_seconds(spec.get("deadline", 120)))
    routes = cfg.get("events")
    if not isinstance(routes, dict) or not routes:
        raise ValueError("supply event routes")
    for name, members in routes.items():
        identifier(name, "event type")
        if (not isinstance(members, list) or not members or not all(isinstance(n, str) and n in jobs for n in members)
                or len(members) != len(set(members))):
            raise ValueError(f"invalid target list for {name}")
    return routes, jobs


def resolve_event(event, registry):
    if not isinstance(event, dict) or set(event) != {"id", "type"}:
        raise ValueError("an event requires exactly id and type")
    identifier(event["id"], "event id")
    kind = identifier(event["type"], "event type")
    routes, jobs = registry
    if kind not in routes:
        raise ValueError(f"unconfigured event type: {kind}")
    return [(name, jobs[name]) for name in routes[kind]]


def _probe_flag(args, flag, shortest):
    for arg in args:
        if arg == "--":
            break
        if arg.startswith(shortest) and flag.startswith(arg):
            return True
    return False


def probe_requires_hybrid(args):
    # --req is the shortest unique prefix; --re also matches both retry options.
    return _probe_flag(args, "--require-hybrid", "--req")


def probe_fails_on_drift(args):
    # No other probe option starts with --f.
    return _probe_flag(args, "--fail-on-drift", "--f")


def probe_writes_handshake(args):
    # No other probe option starts with --w. The option takes a value, which may be attached with "=".
    return _probe_flag([arg.split("=", 1)[0] for arg in args], "--write-handshake", "--w")


def unrepeatable(job):
    """Why a job that was interrupted must not be started again, or None when a second start does no harm."""
    # An interrupted probe may already have replaced its handshake file. Started again, it would compare
    # the new handshake with itself and report that nothing changed.
    if job.get("kind") == "probe" and probe_writes_handshake(job.get("args") or []):
        return "interrupted_handshake_write"
    return None


def captured_text(output):
    # TimeoutExpired can expose bytes even when subprocess.run uses text mode.
    return output.decode(errors="replace") if isinstance(output, bytes) else output or ""


def _wait_until(check, timeout):
    deadline = time.monotonic() + timeout
    while not check(deadline):
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return False
        time.sleep(min(.02, remaining))
    return True


def _leader_exited(child):
    # Do not let Popen.poll(), wait() or communicate() reap this PID yet.
    # The unreaped session leader pins the numeric process group we own.
    return os.waitid(os.P_PID, child.pid, os.WEXITED | os.WNOHANG | os.WNOWAIT) is not None


def _wait_for_fixture_exit(child, timeout):
    return _wait_until(lambda _: _leader_exited(child), timeout)


def _fixture_quiet(child, deadline):
    try:
        if not _leader_exited(child):
            return False
        leader_seen = False
        with os.scandir("/proc") as entries:
            for entry in entries:
                if time.monotonic() >= deadline:
                    return False
                if not entry.name.isdecimal():
                    continue
                try:
                    fields = (Path(entry.path) / "stat").read_bytes().rpartition(b") ")[2].split()
                except (FileNotFoundError, ProcessLookupError):
                    continue  # This process exited during enumeration.
                state, group, session, threads = fields[0], int(fields[2]), int(fields[3]), int(fields[17])
                if int(entry.name) == child.pid:
                    if group != child.pid or session != child.pid:
                        return False
                    leader_seen = True
                # Check the whole session, including any moved to a different
                # group. A dead, single-threaded zombie cannot still write.
                if session == child.pid and (state not in (b"Z", b"X", b"x") or threads > 1):
                    return False
        return leader_seen
    except (OSError, IndexError, ValueError):
        return False  # Missing ownership or process-state proof is not an empty session.


def _signal_fixture(child, sig):
    try:
        _leader_exited(child)  # ECHILD means the PID is no longer pinned.
        os.killpg(child.pid, sig)
    except OSError:
        pass  # The independent session check decides whether cleanup was verified.


def _finish_fixture(child, expired):
    if expired or not _fixture_quiet(child, time.monotonic() + .25):
        _signal_fixture(child, signal.SIGTERM)
        _wait_until(lambda deadline: _fixture_quiet(child, deadline), _TERM_GRACE)
    # A procfs traversal is not a snapshot. Send the final signal even if
    # the previous scan saw nobody live, then check for any remaining writers.
    _signal_fixture(child, signal.SIGKILL)
    quiet = _wait_until(lambda deadline: _fixture_quiet(child, deadline), _KILL_GRACE)
    try:
        # Reap only after the final group signal and member check.
        child.wait(timeout=.25)
    except (OSError, subprocess.TimeoutExpired):
        return False
    return quiet


def _read_capture(stream):
    fd = stream.fileno()
    # Snapshot a finite length without moving an inherited file offset.
    return captured_text(os.pread(fd, os.fstat(fd).st_size, 0))


def _run_managed_fixture(command, cwd, env, timeout):
    if signal.getsignal(signal.SIGCHLD) != signal.SIG_DFL:
        # A handler or auto-reaping could remove the PID reservation before signaling.
        raise OSError(errno.ENOTSUP, "managed fixture cleanup requires default SIGCHLD handling")
    root = Path(tempfile.mkdtemp(prefix="pqtls-job-")).absolute()
    # Keep the root identity pinned even if its pathname changes.
    root_fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    cleanup_error = None
    quiet = True
    try:
        # Regular capture files have no pipe EOF to wait for after child exit.
        with tempfile.TemporaryFile(dir=root) as out, tempfile.TemporaryFile(dir=root) as err:
            quiet = False  # An interruption inside Popen is not proof that no child started.
            try:
                child = subprocess.Popen(command, cwd=cwd, env={**env, _MANAGED_FIXTURE_ROOT: str(root)},
                                         stdout=out, stderr=err, start_new_session=True)
            except OSError:
                quiet = True  # Popen cleans up a failed exec before raising.
                raise
            expired = False
            try:
                expired = not _wait_for_fixture_exit(child, timeout)
            except OSError as exc:
                cleanup_error = f"could not observe fixture subprocess exit: {exc}"
            finally:
                quiet = _finish_fixture(child, expired)
            child_code = None if expired or cleanup_error else child.returncode
            stdout, stderr = _read_capture(out), _read_capture(err)
    finally:
        try:
            if quiet:
                if not os.path.samestat(os.fstat(root_fd), root.lstat()):
                    raise OSError("scratch directory identity changed")
                shutil.rmtree(root)
            elif cleanup_error is None:
                cleanup_error = "could not verify that all fixture processes stopped"
        except OSError as exc:
            cleanup_error = str(exc)
        finally:
            os.close(root_fd)
    if cleanup_error:
        cleanup_error = {"level": "error", "code": "fixture_cleanup_unverified",
                         "detail": cleanup_error, "scratch": str(root)}
    return child_code, stdout, stderr, expired, cleanup_error


def execute(event_id, name, job):
    kind = job["kind"]
    module, prefix = MODULES[kind]
    report = {"id": event_id, "target": name, "kind": kind}
    env = dict(os.environ, PQTLS_RETRY_JSON=json.dumps(job["retry"]))
    command = [sys.executable, "-m", module, *prefix, *job["args"]]
    cleanup_error = None
    try:
        # No shell. Only trusted config chooses check arguments and working directory.
        if kind == "fixture" and sys.platform == "linux":
            child_code, stdout, stderr, expired, cleanup_error = _run_managed_fixture(
                command, job["cwd"], env, job["deadline"])
            if expired:
                report.update(status="error", level="error", reason="job_deadline", exit_code=2)
        else:
            run = subprocess.run(command, cwd=job["cwd"], env=env, text=True, errors="replace",
                                 capture_output=True, timeout=job["deadline"])
            child_code, stdout, stderr = run.returncode, run.stdout, run.stderr
        if child_code is not None:
            report["child_exit_code"] = child_code
    except subprocess.TimeoutExpired as exc:
        child_code, stdout, stderr = None, captured_text(exc.stdout), captured_text(exc.stderr)
        report.update(status="error", level="error", reason="job_deadline", exit_code=2)
    except OSError as exc:
        return dict(report, status="error", level="error", reason="cannot_start_check", errno=exc.errno, exit_code=2)
    diagnostics = []
    for line in stderr.splitlines():
        try:
            item = json.loads(line)
        except ValueError:
            continue
        if isinstance(item, dict) and "level" in item and "code" in item:
            diagnostics.append(item)
    if cleanup_error is not None:
        diagnostics.append(cleanup_error)
    report["diagnostics"] = diagnostics
    publication_failed = any(item.get("code") == "metrics_write_failed" for item in diagnostics)
    if kind == "fixture":
        # A suite verdict describes the selected tests, not the group on a deployed endpoint.
        if child_code is not None:
            status = {0: "passed", 1: "failed"}.get(child_code, "error")
            report.update(status=status, level={"passed": "info", "failed": "warning", "error": "error"}[status],
                          pytest_exit_code=child_code, exit_code=child_code if status != "error" else 2)
            if status == "error":
                report["reason"] = "pytest_execution_error"
        if cleanup_error is not None and report.get("reason") != "job_deadline":
            report.update(status="error", level="error", reason="fixture_cleanup_unverified", exit_code=2)
        elif child_code is not None and publication_failed:
            report.update(status="error", level="error", reason="metrics_write_failed", exit_code=2)
        lines = stdout.strip().splitlines()
        if lines:
            report["summary"] = lines[-1][:400]
        return report
    try:
        data = json.loads(stdout)
    except ValueError:
        data = None
    status = None
    if isinstance(data, dict):
        report["evidence"] = data
        status = data.get("result" if kind == "probe" else "status")
    if child_code is None:
        return report
    # Both CLI checks print their observation before any requested metrics write.
    if publication_failed:
        return dict(report, status="error", level="error", reason="metrics_write_failed", exit_code=2)
    if any(item.get("code") == "handshake_write_failed" for item in diagnostics):
        return dict(report, status="error", level="error", reason="handshake_write_failed", exit_code=2)
    expected_exit = CHECK_EXITS[kind].get(status) if isinstance(status, str) else None
    if kind == "probe" and expected_exit is not None and not probe_requires_hybrid(job["args"]):
        expected_exit = 0
    drift_exit = 0
    if kind == "probe" and expected_exit == 0 and probe_fails_on_drift(job["args"]):
        # A probe that passed its own policy exits 4 for a changed server, 2 when its comparison cannot tell.
        finding = data.get("handshake_drift")
        verdict = finding.get("status") if isinstance(finding, dict) else None
        drift_exit = expected_exit = {"none": 0, "server_changed": 4}.get(
            verdict if isinstance(verdict, str) else None, 2)
    if child_code != expected_exit:
        last = stderr.strip().splitlines()[-1:] or ["no diagnostic"]
        return dict(report, status="error", level="error", reason="check_failed", detail=last[0][:400], exit_code=2)
    if drift_exit and status != "inconclusive":
        # The managed exit keeps its meanings. A comparison that cannot tell is incomplete evidence, which
        # outranks a refused client, and a refused client outranks a changed server.
        if drift_exit != 4:
            return dict(report, status=status, level="error", reason="handshake_not_compared", exit_code=2)
        if status != "refused":
            return dict(report, status=status, level="warning", reason="handshake_drift", exit_code=1)
    level = "info" if status in {"hybrid", "match"} else ("error" if status in {"inconclusive", "refused"} else "warning")
    # Like an inconclusive one, a refused probe fails the job even when the check only reports.
    exit_code = {"inconclusive": 2, "refused": 3}.get(status, child_code)
    return dict(report, status=status, level=level, exit_code=exit_code)
