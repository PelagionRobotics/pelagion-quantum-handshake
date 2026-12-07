"""Compare trusted offline scanner output for the PR gate, without uploading it."""
import argparse
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from threading import Timer
import time

from .discovery import sarif

MAX_REPORT_BYTES = 8 * 1024 * 1024
SCAN_SECONDS = 60
PROJECT_KEY = re.compile(r"[a-f0-9]{64}")


def canonical_path(value):
    path = Path(value)
    if not path.is_absolute():
        raise ValueError("expected an absolute path")
    path = path.resolve(strict=True)
    if "\r" in str(path) or "\n" in str(path):
        raise ValueError("line breaks are not supported in runner paths")
    return path


def baseline_boundary(value):
    path = Path(value)
    try:
        return path.resolve(strict=True), True
    except (FileNotFoundError, NotADirectoryError):
        # A missing input cannot be scanned; still check its resolved location
        # against the outputs. Other resolution failures are not safe to ignore.
        return path.resolve(), False


def scan_root(root, workdir):
    try:
        if not root.is_dir():
            return None, None
        command = [sys.executable, "-I", "-m", "pytest_pqtls.discovery.scan",
                   "--no-progress", "--format", "sarif", "--", str(root)]
        with subprocess.Popen(command, cwd=workdir, env={}, stdin=subprocess.DEVNULL,
                              stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) as child:
            deadline = time.monotonic() + SCAN_SECONDS
            timer = Timer(SCAN_SECONDS, child.kill)
            timer.start()
            data = None
            try:
                data = child.stdout.read(MAX_REPORT_BYTES + 1)
                if len(data) > MAX_REPORT_BYTES:
                    child.kill()
                    data = None
                status = child.wait()
                return (None if time.monotonic() >= deadline else status), data
            except KeyboardInterrupt:
                child.kill()
                child.wait()
                return None, data
            finally:
                timer.cancel()
                if child.poll() is None:
                    child.kill()
    except OSError:
        return None, None


def unique_object(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("duplicate JSON member")
    return obj


def reject_constant(_value):
    raise ValueError("non-JSON number")


def read_run(data):
    """Recognize the native SARIF envelope; this is not a general schema validator."""
    if not data or len(data) > MAX_REPORT_BYTES:
        return None
    try:
        report = json.loads(data, object_pairs_hook=unique_object, parse_constant=reject_constant)
        if report["version"] != "2.1.0" or report["$schema"] != sarif.SCHEMA:
            return None
        runs = report["runs"]
        if not isinstance(runs, list) or len(runs) != 1:
            return None
        run = runs[0]
        driver = run["tool"]["driver"]
        if driver["name"] != "PQ-TLS discovery" or not isinstance(driver["rules"], list):
            return None
        rules = {rule["id"] for rule in driver["rules"] if isinstance(rule["id"], str)}
        if len(rules) != len(driver["rules"]) or not isinstance(run["results"], list):
            return None
        if any(result["ruleId"] not in rules or not isinstance(result["message"]["text"], str)
               for result in run["results"]):
            return None
        return run
    except (KeyError, TypeError, ValueError, RecursionError):
        return None


def gated_keys(run):
    metadata = run.get("properties")
    if (not isinstance(metadata, dict) or type(metadata.get("schema_version")) is not int
            or metadata["schema_version"] != 1 or not isinstance(metadata.get("source_files"), dict)
            or "unresolved_findings" in metadata or "unmatched_configured_origins" in metadata
            or run.get("invocations")):
        raise ValueError("not_an_offline_v1_inventory")
    if any(type(count) is not int or count < 1 for count in metadata["source_files"].values()):
        raise ValueError("invalid_source_counts")
    seen, gated = set(), set()
    for entry in run["results"]:
        rule = entry["ruleId"]
        if rule == sarif.DIAGNOSTIC:
            raise ValueError("scan_diagnostic")
        props = entry.get("properties")
        kind = props.get("evidenceKind") if isinstance(props, dict) else None
        if rule not in sarif.SOURCE_RULES.values() or kind not in ("source-only", "unresolved"):
            raise ValueError("unsupported_offline_result")
        fingerprints = entry.get("partialFingerprints", {})
        if not isinstance(fingerprints, dict):
            raise ValueError("invalid_fingerprints")
        project_key = fingerprints.get(sarif.FINGERPRINT)
        if project_key is None and kind == "source-only":
            continue
        if not isinstance(project_key, str) or not PROJECT_KEY.fullmatch(project_key):
            raise ValueError("missing_or_invalid_project_key")
        key = (rule, project_key)
        if key in seen:
            raise ValueError("duplicate_project_key")
        seen.add(key)
        if kind == "unresolved":
            if not isinstance(props.get("reason"), str) or not props["reason"].strip():
                raise ValueError("unresolved_result_without_reason")
            gated.add(key)
    if run["results"] and not metadata["source_files"]:
        raise ValueError("results_without_scanned_sources")
    return gated


def run_gate(baseline, candidate, output_dir, *, baseline_error=None, github_output=None):
    workdir = Path(tempfile.mkdtemp(prefix="pqtls-pr-", dir=output_dir))
    summary = {"verdict": 2, "sarif_path": "", "baseline_status": None, "introduced": None}
    status, data = scan_root(candidate, workdir)
    summary["candidate_status"] = status
    candidate_run = read_run(data)
    if candidate_run is not None:
        artifact = workdir / "candidate.sarif"
        with artifact.open("xb") as output:
            output.write(data)
        summary["sarif_path"] = str(artifact)
        if github_output is not None:
            try:
                with github_output.open("a", encoding="utf-8", newline="\n") as output:
                    output.write(f"sarif_path={artifact}\n")
            except OSError:
                return dict(summary, reason="cannot_publish_step_output")
    if status != 0:
        return dict(summary, reason="candidate_scan_incomplete")
    if candidate_run is None:
        return dict(summary, reason="invalid_candidate_sarif")
    if baseline_error is not None:
        return dict(summary, reason=baseline_error)
    if baseline.is_relative_to(candidate) or candidate.is_relative_to(baseline):
        return dict(summary, reason="overlapping_checkouts")
    status, data = scan_root(baseline, workdir)
    summary["baseline_status"] = status
    if status != 0:
        return dict(summary, reason="baseline_scan_incomplete")
    baseline_run = read_run(data)
    if baseline_run is None:
        return dict(summary, reason="invalid_baseline_sarif")
    keys = {}
    for side, run in (("baseline", baseline_run), ("candidate", candidate_run)):
        try:
            keys[side] = gated_keys(run)
        except ValueError as exc:
            return dict(summary, reason=f"{side}_{exc}")
    introduced = len(keys["candidate"] - keys["baseline"])
    return dict(summary, verdict=int(bool(introduced)), introduced=introduced,
                reason="introduced_findings" if introduced else "no_introduced_findings")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline-root", required=True)
    parser.add_argument("--candidate-root", required=True)
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--github-output", help="Existing runner-owned output file for artifact and completion records")
    args = parser.parse_args(argv)
    github_output = None
    try:
        candidate = canonical_path(args.candidate_root)
        output_dir = canonical_path(args.output_dir)
        github_output = canonical_path(args.github_output) if args.github_output is not None else None
        outputs = [path for path in (output_dir, github_output) if path is not None]
        if (not output_dir.is_dir() or (github_output is not None and not github_output.is_file())
                or any(path.is_relative_to(candidate) for path in outputs)):
            raise ValueError("output must be outside both input roots")
        baseline, baseline_exists = baseline_boundary(args.baseline_root)
        if any(path.is_relative_to(baseline) for path in outputs):
            raise ValueError("output must be outside both input roots")
        baseline_error = None
        if not Path(args.baseline_root).is_absolute() or any(c in str(baseline) for c in "\r\n"):
            baseline_error = "invalid_baseline_path"
        elif not baseline_exists:
            baseline_error = "baseline_scan_incomplete"
        summary = run_gate(baseline, candidate, output_dir,
                           baseline_error=baseline_error, github_output=github_output)
    except (OSError, RuntimeError, ValueError):
        summary = {"verdict": 2, "reason": "invalid_runner_paths_or_io_error", "sarif_path": ""}
    if github_output is not None and summary["verdict"] in (0, 1):
        try:
            with github_output.open("a", encoding="utf-8", newline="\n") as output:
                output.write(f"producer_completed={summary['verdict']}:{summary['sarif_path']}\n")
        except OSError:
            summary.update(verdict=2, reason="cannot_record_completion")
    try:
        print(json.dumps(summary, sort_keys=True), flush=True)
    except OSError:
        return 2
    return summary["verdict"]


if __name__ == "__main__":
    raise SystemExit(main())
