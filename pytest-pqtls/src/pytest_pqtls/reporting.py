"""Generate offline deployment reports from scoped, timestamped toolkit evidence."""
import argparse
from datetime import datetime, timezone
from html import escape
import json
import math
import os
from pathlib import Path
import re
import sys
import tempfile
import time

from .metrics import classify_group, validate_identity
from .retries import write_report

RESULTS = ("hybrid", "classical", "inconclusive", "refused")
CLASSES = ("hybrid", "classical", "missing", "unknown")
STATES = ("match", "drift", "inconclusive")
CHECKS = {"probe": "deployed_endpoint", "fixture": "client_fixture", "drift": "policy_drift"}
TITLES = {"probe": "Deployed endpoint", "fixture": "Application fixture",
          "drift": "Policy drift", "collector": "Live NGINX traffic"}
LINE = re.compile(r'([a-zA-Z_:][a-zA-Z0-9_:]*)(?:\{([^}]*)\})?\s+(\S+)')
LABEL = re.compile(r'([a-zA-Z_][a-zA-Z0-9_]*)="([^"\\]*)"')


def timestamp(value):
    return datetime.fromtimestamp(value, timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")


def read(path):
    with path.open("rb") as stream:
        raw = stream.read(1024 * 1024 + 1)
    if len(raw) > 1024 * 1024:
        raise ValueError(f"{path.name} exceeds 1 MiB")
    return raw.decode("utf-8")


def parse_snapshot(path):
    """Read the fixed subset of exposition emitted by the toolkit."""
    metrics = {}
    for line in read(path).splitlines():
        if not line or line.startswith("#"):
            continue
        match = LINE.fullmatch(line)
        if not match:
            raise ValueError(f"invalid sample in {path.name}")
        name, raw_labels, raw_value = match.groups()
        labels = {}
        for raw in raw_labels.split(",") if raw_labels else ():
            label = LABEL.fullmatch(raw.strip())
            if not label or label[1] in labels:
                raise ValueError(f"invalid labels in {path.name}")
            labels[label[1]] = label[2]
        key = (name, tuple(sorted(labels.items())))
        value = float(raw_value)
        if key in metrics or not math.isfinite(value) or value < 0:
            raise ValueError(f"invalid or duplicate sample in {path.name}")
        metrics[key] = value
    return metrics


def sample(metrics, name, *, optional=False, **labels):
    key = (name, tuple(sorted(labels.items())))
    if key not in metrics:
        if optional:
            return None
        raise ValueError(f"missing scoped sample {name}")
    return metrics[key]


def whole(value):
    if not value.is_integer():
        raise ValueError("count is fractional")
    return int(value)


def check_probe(details, state):
    """Refuse a probe JSON that disagrees with the snapshot or with itself."""
    if details.get("result") != state.lower():
        raise ValueError("probe JSON disagrees with snapshot")
    if state in ("Hybrid", "Classical"):
        # The other results can carry any group, because they do not come from it.
        group = details.get("group")
        if group is not None and (not isinstance(group, str) or classify_group(group) != state.lower()):
            raise ValueError("the group in the probe JSON disagrees with its result")
        if details.get("reason") not in (None, "negotiated"):
            raise ValueError("the reason in the probe JSON disagrees with its result")
    if details.get("hybrid_only") is not None and state != "Classical":
        # The probe offers the hybrid group alone only after a classical result.
        raise ValueError("the hybrid-only offer in the probe JSON disagrees with its result")


def measure(kind, folder, service, environment, now, max_age, since):
    path = folder / f"{kind}.prom"
    panel = dict(key=kind, title=TITLES[kind], state="Missing", rows=[], message="No snapshot supplied.")
    if not path.exists():
        return panel
    try:
        metrics = parse_snapshot(path)
        if kind == "collector":
            completed = float(read(folder / "collector.time").strip())
            counts = {c: whole(sample(metrics, "pqtls_live_requests_total", **{"class": c})) for c in CLASSES}
            invalid = whole(sample(metrics, "pqtls_live_invalid_records_total"))
            health = sample(metrics, "pqtls_live_log_source_up")
            if health not in (0, 1):
                raise ValueError("invalid log source health")
            state = "Observed" if health and sum(counts.values()) else ("Quiet" if health else "Source down")
            panel["rows"] = list(counts.items()) + [("invalid records", invalid), ("source up", int(health))]
            panel["message"] = "Cumulative requests since collector start. Source up is the last file-poll result."
        else:
            labels = dict(service=service, environment=environment, check=CHECKS[kind])
            completed = sample(metrics, "pqtls_last_run_timestamp_seconds", **labels)
            code = int(read(folder / f"{kind}.exit").strip())
            details_path = folder / f"{kind}.json"
            # The JSON is optional. A file that is there has to agree, even when it holds an empty object.
            supplied = details_path.exists()
            details = json.loads(read(details_path)) if supplied else {}
            if not isinstance(details, dict):
                raise ValueError("invalid JSON evidence")
            if kind == "drift":
                dims = {}
                for dim in ("disk", "runtime"):
                    values = {s: sample(metrics, "pqtls_policy_drift_state", **labels, dimension=dim, result=s)
                              for s in STATES}
                    if set(values.values()) - {0, 1} or sum(values.values()) != 1:
                        raise ValueError("ambiguous drift state")
                    dims[dim] = max(values, key=values.get)
                    if supplied and (not isinstance(details.get(dim), dict) or details[dim].get("status") != dims[dim]):
                        raise ValueError("drift JSON disagrees with snapshot")
                panel["rows"] = list(dims.items())
                state = "Drift" if "drift" in dims.values() else ("Inconclusive" if "inconclusive" in dims.values() else "Match")
                if details.get("status", state.lower()) != state.lower():
                    raise ValueError("the overall status in the drift JSON disagrees with its two checks")
                expected = {"Match": 0, "Drift": 1, "Inconclusive": 2}[state]
                if code != expected:
                    state = "Incomplete"
                panel["message"] = "Disk fingerprint and sampled fresh TLS offers against the approved policy."
            else:
                counts = {}
                for s in RESULTS:
                    # Snapshots written before the refused result have no refused series.
                    value = sample(metrics, "pqtls_last_run_observations", optional=s == "refused", **labels, result=s)
                    if value is not None:
                        counts[s] = whole(value)
                panel["rows"] = list(counts.items())
                state = ("Classical" if counts["classical"] else "Refused" if counts.get("refused")
                         else "Inconclusive" if counts["inconclusive"] or not counts["hybrid"] else "Hybrid")
                if kind == "probe":
                    if sum(counts.values()) != 1:
                        raise ValueError("expected one endpoint result")
                    if supplied:
                        check_probe(details, state)
                        for key in ("group", "reason", "alert", "client_certificate"):
                            if details.get(key) is not None:
                                panel["rows"].append((key, str(details[key])[:96]))
                    allowed = {"Hybrid": (0,), "Classical": (0, 1), "Inconclusive": (0, 2), "Refused": (0, 3)}[state]
                    offer = details.get("hybrid_only")
                    if isinstance(offer, dict) and offer.get("outcome") in ("accepted", "rejected", "unknown"):
                        shown = offer["outcome"]
                        if shown == "unknown" and isinstance(offer.get("reason"), str):
                            shown += f" ({offer['reason'][:64]})"
                        panel["rows"].append(("hybrid-only offer", shown))
                    finding = details.get("handshake_drift")
                    if isinstance(finding, dict) and isinstance(finding.get("status"), str):
                        panel["rows"].append(("handshake drift", finding["status"][:96]))
                        # --fail-on-drift exits 4 for a changed server and for nothing else. Its exit 2 for a
                        # comparison that cannot tell is also the exit of a failed write, so it stays unexplained.
                        if finding["status"] == "server_changed":
                            allowed += (4,)
                    if code not in allowed:
                        state = "Incomplete"
                    panel["message"] = "Certificate- and hostname-verified handshake from the probe path when negotiation succeeds."
                else:
                    # A classical or refused client fails the hybrid assertion, so pytest exits 1.
                    if code != 0 and not (state in ("Classical", "Refused") and code == 1):
                        state = "Incomplete"
                    panel["message"] = "Completed test-run observations. Counts accompany the original pytest exit."
            panel["rows"].append(("process exit", code))
        if not math.isfinite(completed) or completed <= 0 or completed > now:
            raise ValueError("invalid or future evidence timestamp")
        panel["rows"].append(("snapshot UTC", timestamp(completed)))
        if now - completed > max_age or (since is not None and completed < since):
            panel["rows"].append(("recorded outcome", state))
            state = "Stale"
        panel["state"] = state
        if _failed_drift_gate(panel):
            panel["message"] = ("The negotiated group is hybrid, and the drift gate failed. The probe exited 4 "
                                "because the server side of the handshake differs from the saved record.")
    except (OSError, ValueError, OverflowError) as exc:
        panel.update(state="Incomplete", message=f"Evidence could not be verified. {exc}")
    return panel


def _failed_drift_gate(panel):
    """The one probe panel whose state reads well while its process exit says that a gate failed."""
    rows = [tuple(row) for row in panel["rows"]]
    return (panel.get("key") == "probe" and panel["state"] == "Hybrid"
            and ("process exit", 4) in rows and ("handshake drift", "server_changed") in rows)


def _tone(state):
    if state in {"Classical", "Refused", "Drift", "Source down"}:
        return "alert"
    if state in {"Missing", "Stale", "Incomplete", "Quiet", "Inconclusive"}:
        return "unknown"
    return "observed"


def html_report(report):
    e = lambda x: escape(str(x), quote=True)
    cards = []
    for panel in report["sections"]:
        # The marker is drawn here and nowhere else: report.json keeps its rows as pairs and its states.
        marked = "handshake drift" if _failed_drift_gate(panel) else None
        rows = "".join(
            f"<tr class='alert'><th scope='row'>{e(k)}</th><td>{e(v)} · drift gate failed</td></tr>" if k == marked
            else f"<tr><th scope='row'>{e(k)}</th><td>{e(v)}</td></tr>" for k, v in panel["rows"])
        cards.append(f"<section><div class='line'><h2>{e(panel['title'])}</h2>"
                     f"<strong class='{_tone(panel['state'])}'>{e(panel['state'])}</strong></div>"
                     f"<p>{e(panel['message'])}</p><table>{rows}</table></section>")
    return f"""<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>TLS evidence / {e(report['deployment'])}</title>
<style>
*{{box-sizing:border-box}}body{{margin:0;background:#f4f4ef;color:#192f34;font:16px/1.5 system-ui,sans-serif}}
main{{margin:auto;max-width:1080px;padding:48px 24px}}header{{padding:0 0 25px;border-bottom:3px solid #30695d}}
h1{{font:normal clamp(2.1rem,5vw,3.8rem)/1.07 Georgia,serif;margin:10px 0 16px}}h2{{font-size:1.15rem;margin:0}}
p{{color:#405963}}.meta,td{{font-variant-numeric:tabular-nums}}.grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(345px,100%),1fr));gap:18px;margin:26px 0}}
section{{background:#fff;border:1px solid #c8d3cd;border-radius:6px;padding:21px}}.line{{display:flex;align-items:center;justify-content:space-between;gap:12px}}
strong{{font-size:.82rem;padding:3px 8px;border-radius:4px}}.observed{{background:#e2eee8;color:#175743}}.alert{{background:#f8e3dc;color:#782b18}}.unknown{{background:#f4ebd0;color:#694912}}
table{{width:100%;border-collapse:collapse;font-size:.88rem}}th,td{{padding:5px 0;border-top:1px solid #e6e9e5;text-align:left;overflow-wrap:anywhere}}
th{{font-weight:500}}td{{text-align:right}}tr.alert th,tr.alert td{{padding:5px 6px}}footer{{font-size:.85rem;color:#48616b}}@media print{{main{{padding:0}}section{{break-inside:avoid}}}}
</style><main><header><div class="meta">{e(report['service'])} / {e(report['environment'])}</div>
<h1>TLS deployment evidence</h1><div>Deployment <b>{e(report['deployment'])}</b> · {e(report['generated'])}</div></header>
<div class="grid">{''.join(cards)}</div><footer>Freshness window: {report['max_age']} seconds. Missing or incomplete evidence requires investigation.
The collector counts logged requests. Endpoint checks sample individual TLS handshakes.</footer></main></html>"""


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--service", required=True)
    cli.add_argument("--environment", required=True)
    cli.add_argument("--deployment", required=True)
    cli.add_argument("--artifacts", required=True, type=Path)
    cli.add_argument("--output", required=True, type=Path, help="New directory for the completed report")
    cli.add_argument("--max-age", type=int, default=1800)
    cli.add_argument("--since", type=float, help="Earliest accepted Unix timestamp for this deployment")
    args = cli.parse_args(argv)
    try:
        validate_identity(args.service, args.environment)
        if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.:@-]{0,127}", args.deployment):
            raise ValueError("invalid deployment identifier")
        now = time.time()
        if args.max_age <= 0 or (args.since is not None and not 0 <= args.since <= now):
            raise ValueError("invalid freshness window")
        if not args.artifacts.is_dir() or args.output.exists():
            raise ValueError("supply an existing evidence directory and a new output directory")
        sections = [measure(k, args.artifacts, args.service, args.environment, now, args.max_age, args.since) for k in TITLES]
        report = dict(service=args.service, environment=args.environment, deployment=args.deployment,
                      generated=timestamp(now), max_age=args.max_age, sections=sections)
        args.output.parent.mkdir(exist_ok=True, parents=True)
        with tempfile.TemporaryDirectory(dir=args.output.parent) as tmp:
            stage = Path(tmp) / "report"
            stage.mkdir()
            (stage / "report.html").write_text(html_report(report), encoding="utf-8")
            (stage / "report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
            os.rename(stage, args.output)
        summary = json.dumps({"written": str(args.output), "states": {p["key"]: p["state"] for p in sections}})
        return 0 if write_report(summary) else 2
    except (OSError, ValueError) as exc:
        print(f"Report generation failed: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
