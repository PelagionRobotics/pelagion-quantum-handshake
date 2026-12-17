"""Discover route declarations and outbound HTTP client use in a local source tree."""
import argparse
import ast
import json
import os
from collections import Counter, defaultdict
from dataclasses import asdict
from pathlib import Path
import stat
import tokenize
import traceback

from .. import retries
from . import crypto_inventory, infra_inventory, python_source, sarif, spring
from .source_tree import entry_mode
from .terminal import Terminal

SKIP = {".git", ".hg", ".svn", ".venv", "venv", ".tox", ".gradle", ".idea", ".mypy_cache",
        "__pycache__", "build", "dist", "target", "node_modules", "site-packages", "vendor"}
MAX_INFRA_FILES = 1024
MAX_INFRA_BYTES = 16 * 1024 * 1024


def scan(directory, *, on_file=None):
    root = Path(directory).resolve(strict=True)
    if not root.is_dir():
        raise ValueError("repository must be a directory")
    findings, diagnostics, trees = [], [], {}
    counts = Counter()

    def walk_error(exc):
        path = Path(exc.filename).relative_to(root).as_posix()
        diagnostics.append({"file": path, "reason": type(exc).__name__})

    def mode(path):
        try:
            return entry_mode(path)
        except OSError as exc:
            walk_error(exc)
            return 0

    for folder, dirs, filenames in os.walk(root, onerror=walk_error):
        dirs[:] = [d for d in sorted(dirs) if d not in SKIP and stat.S_ISDIR(mode(Path(folder) / d))]
        for filename in sorted(filenames):
            path = Path(folder) / filename
            ext = path.suffix
            if ext not in {".py", ".kt", ".java"} or not stat.S_ISREG(mode(path)):
                continue
            relative = path.relative_to(root).as_posix()
            counts[ext] += 1
            if on_file is not None:
                on_file()
            try:
                if ext == ".py":
                    with tokenize.open(path) as source:
                        trees[relative] = ast.parse(source.read(), filename=relative)
                else:
                    findings.extend(spring.inventory(relative, path.read_text(encoding="utf-8-sig")))
            except (OSError, UnicodeError, SyntaxError, RecursionError, MemoryError, ValueError) as exc:
                diagnostics.append({"file": relative, "reason": type(exc).__name__})

    candidates = defaultdict(list)
    for path, tree in trees.items():
        try:
            exports = python_source.exported_routers(path, tree)
            parts = path.removesuffix(".py").split("/")
            if parts[-1] == "__init__":
                parts.pop()
            for name, symbol in exports.items():
                for offset in range(len(parts)):
                    candidates[".".join([*parts[offset:], name])].append(symbol)
        except RecursionError:
            diagnostics.append({"file": path, "reason": "RecursionError"})
    modules = {name: values[0] for name, values in candidates.items() if len(values) == 1}
    recognized = python_source.RECOGNIZED | python_source.dotted(modules)
    for path, tree in trees.items():
        visitor = python_source.Visitor(path, modules, recognized)
        try:
            visitor.visit(tree)
        except RecursionError:
            diagnostics.append({"file": path, "reason": "RecursionError"})
        else:
            if not visitor.settled:
                diagnostics.append({"file": path, "reason": "too_complex"})
        findings.extend(visitor.results())
    records = sorted((asdict(f) for f in findings), key=lambda f: (f["file"], f["line"], f["kind"]))
    return {"schema_version": 1, "source_files": dict(sorted(counts.items())),
            "findings": records, "diagnostics": diagnostics}


def scan_infra(directory):
    findings, diagnostics = [], []
    report = {"schema_version": 1, "findings": findings, "diagnostics": diagnostics}
    remaining = MAX_INFRA_BYTES
    files = 0
    try:
        root = Path(directory).resolve(strict=True)
    except OSError as exc:
        diagnostics.append({"file": ".", "reason": type(exc).__name__})
        return report

    def walk_error(exc):
        diagnostics.append({"file": Path(exc.filename).relative_to(root).as_posix(), "reason": type(exc).__name__})

    def mode(path):
        try:
            return entry_mode(path)
        except OSError as exc:
            diagnostics.append({"file": path.relative_to(root).as_posix(), "reason": type(exc).__name__})
            return 0

    for folder, dirs, filenames in os.walk(root, onerror=walk_error):
        dirs[:] = [d for d in sorted(dirs) if d not in SKIP and stat.S_ISDIR(mode(Path(folder) / d))]
        for filename in sorted(filenames):
            if not filename.endswith(infra_inventory.INFRA_SUFFIXES):
                continue
            path = Path(folder) / filename
            if not stat.S_ISREG(mode(path)):
                continue
            relative = path.relative_to(root).as_posix()
            if files >= MAX_INFRA_FILES or remaining <= 0:
                reason = "infra_file_count_limit" if files >= MAX_INFRA_FILES else "infra_total_size_limit"
                diagnostics.append({"file": relative, "reason": reason})
                return report
            files += 1
            limit = min(infra_inventory.MAX_JSON_BYTES, remaining)
            try:
                # Do not let a buffered reader prefetch past the aggregate budget.
                with path.open("rb", buffering=0) as source:
                    raw = bytearray()
                    # A short read is not EOF. Bound each read before appending.
                    while (available := limit + 1 - len(raw)) > 0:
                        chunk = source.read(available)
                        if not chunk:
                            break
                        raw.extend(chunk)
            except OSError as exc:
                # The read may have failed after consuming some of its allowance.
                remaining -= limit + 1
                diagnostics.append({"file": relative, "reason": type(exc).__name__})
                continue
            remaining -= len(raw)
            if remaining < 0:
                diagnostics.append({"file": relative, "reason": "infra_total_size_limit"})
                return report
            if len(raw) > limit:
                diagnostics.append({"file": relative, "reason": "json_size_limit"})
                continue
            try:
                text = raw.decode("utf-8-sig")
            except UnicodeDecodeError:
                diagnostics.append({"file": relative, "reason": "invalid_utf8"})
                continue
            try:
                item = infra_inventory.inventory(relative, text)
            except ValueError:
                diagnostics.append({"file": relative, "reason": "invalid_source_path"})
            else:
                findings.extend(item["findings"])
                diagnostics.extend(item["diagnostics"])
    return report


def scan_for_cli(directory, terminal):
    with terminal.scanning():
        report = scan(directory, on_file=terminal.counted if terminal.enabled else None)
    if terminal.enabled:
        terminal.inventory(report)
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("repository", nargs="?", default=".")
    parser.add_argument("--no-progress", action="store_true", help="Suppress terminal progress")
    parser.add_argument("--format", choices=("json", "sarif"), default="json", help="Report format (default: json)")
    parser.add_argument("--crypto-inventory", action="store_true", help="Include source crypto evidence (JSON only)")
    parser.add_argument("--infra-inventory", action="store_true", help="Include infrastructure declarations (JSON only)")
    args = parser.parse_args(argv)
    if args.crypto_inventory and args.format != "json":
        parser.error("--crypto-inventory requires JSON output")
    if args.infra_inventory and args.format != "json":
        parser.error("--infra-inventory requires JSON output")
    try:
        report = scan_for_cli(args.repository, Terminal(args.no_progress))
        if args.crypto_inventory:
            report["crypto_inventory"] = crypto_inventory.inventory(args.repository, SKIP)
        if args.infra_inventory:
            report["infra_inventory"] = scan_infra(args.repository)
        text = json.dumps(sarif.to_sarif(report) if args.format == "sarif" else report, indent=2)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    except Exception:  # An incomplete scan exits 2, never 0 or 1.
        traceback.print_exc()
        return 2
    if not retries.write_report(text):  # An undelivered report is an incomplete scan.
        return 2
    return 2 if (report["diagnostics"] or report.get("crypto_inventory", {}).get("diagnostics")
                 or report.get("infra_inventory", {}).get("diagnostics")) else 0


if __name__ == "__main__":
    raise SystemExit(main())
