"""Measure three TLS 1.3 handshakes on one operator-selected HTTPS origin."""
import argparse
from datetime import datetime, timezone
from html import escape
import ipaddress
import json
import math
from pathlib import Path
import shutil
import socket
import ssl
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
WHEEL = ROOT / "vendor/pytest_pqtls-0.8.0-py3-none-any.whl"
sys.path.insert(0, str(WHEEL))
from pytest_pqtls.drift import CLASSICAL, HYBRID, handshake, target

PROFILES = ("existing", "aws-alb", "gcp-alb", "azure-front-door")
OFFERS = {
    "mixed": HYBRID + ":" + CLASSICAL,
    "hybrid_only": HYBRID,
    "classical_only": CLASSICAL,
}
CLASSICAL_NAMES = {"x25519", "prime256v1", "secp256r1", "p-256", "secp384r1", "p-384"}


def utc():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def verdict(rows, expectation):
    by_name = {row["offer"]: row for row in rows}
    if any(row["outcome"] == "unknown" for row in rows):
        return "inconclusive", 2
    if not any(row["outcome"] == "accepted" for row in rows):
        return "inconclusive", 2
    if expectation == "observe":
        return "observed", 0
    hybrid = by_name["hybrid_only"]
    classical = by_name["classical_only"]
    mixed = by_name["mixed"]
    fits = hybrid["outcome"] == "accepted" and mixed["outcome"] == "accepted"
    if expectation == "compatible":
        fits = fits and classical["outcome"] == "accepted"
    else:
        fits = fits and classical["outcome"] == "rejected" and mixed.get("group", "").lower() == HYBRID.lower()
    return ("match", 0) if fits else ("mismatch", 1)


def measure(origin, profile, expectation, ca_file=None, peer_ip=None, timeout=5.0, local_demo=False):
    host, port = target(origin)
    if not math.isfinite(timeout) or timeout <= 0:
        raise ValueError("timeout must be positive and finite")
    if not hasattr(ssl.SSLContext, "set_groups") or not hasattr(ssl.SSLSocket, "group"):
        raise ValueError("use Python 3.15+ with group inspection and OpenSSL 3.5+")
    started = utc()
    peer = str(ipaddress.ip_address(peer_ip)) if peer_ip else None
    if peer is None:
        try:
            addresses = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
            peer = addresses[0][4][0] if addresses else None
        except socket.gaierror:
            pass
    rows = []
    for name, groups in OFFERS.items():
        when = utc()
        if peer is None:
            result = {"outcome": "unknown", "reason": "name_resolution"}
        else:
            result = handshake(host, peer, port, ca_file, timeout, groups, ssl.TLSVersion.TLSv1_3)
        if result["outcome"] == "accepted":
            group = (result.get("group") or "").lower()
            allowed = {HYBRID.lower()} if name == "hybrid_only" else CLASSICAL_NAMES
            if name == "mixed":
                allowed = CLASSICAL_NAMES | {HYBRID.lower()}
            if group not in allowed or result.get("version") != "TLSv1.3":
                result = {"outcome": "unknown", "reason": "unexpected_negotiation"}
        rows.append({"offer": name, "offered_groups": groups, "started_utc": when,
                     "completed_utc": utc(), **result})
    state, code = verdict(rows, expectation)
    return {
        "schema_version": 1, "profile": profile, "origin": origin, "peer_ip": peer,
        "provenance": "Local loopback demonstration" if local_demo else "Direct endpoint measurement",
        "scope": "Client to the selected TLS termination point",
        "server_identity_on_success": "Certificate chain and hostname verified",
        "started_utc": started, "completed_utc": utc(), "expectation": expectation,
        "verdict": state, "exit_code": code, "offers": rows,
        "provider_log_evidence": "Not collected by this probe",
    }


def html_report(report):
    def safe(value):
        return escape(str(value))
    rows = []
    for row in report["offers"]:
        rows.append("<tr>" + "".join("<td>" + safe(x) + "</td>" for x in
                   (row["offer"], row["outcome"], row.get("group", "—"), row.get("reason", "—"))) + "</tr>")
    return f"""<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>TLS edge evidence</title>
<style>body{{margin:3rem auto;padding:0 1rem;max-width:48rem;color:#203638;font:1rem/1.5 system-ui,sans-serif}}h1{{line-height:1.15}}table{{border-collapse:collapse;width:100%}}td,th{{padding:.5rem;text-align:left;border-bottom:1px solid #bdc9c7;overflow-wrap:anywhere}}th{{background:#e8f2ef}}small{{color:#465d60}}</style>
<h1>TLS edge evidence</h1><p>{safe(report['provenance'])} · {safe(report['profile'])}</p>
<p><strong>{safe(report['origin'])}</strong><br>Peer {safe(report['peer_ip'])} · {safe(report['scope'])}<br>
{safe(report['completed_utc'])}</p><p>Expected behavior: {safe(report['expectation'])}. Verdict: <strong>{safe(report['verdict'])}</strong>.</p>
<table><thead><tr><th>Client offer</th><th>Outcome</th><th>Negotiated group</th><th>Reason</th></tr></thead><tbody>{''.join(rows)}</tbody></table>
<p>{safe(report['server_identity_on_success'])}. Each row used a fresh connection to the same IP.
A rejection records a TLS alert for that offer. A timeout or certificate error is inconclusive.</p>
<small>Provider log evidence: {safe(report['provider_log_evidence'])}. Backend TLS and other edge addresses are outside this sample.</small></html>
"""


def write_report(report, output, pdf_python=None):
    output = Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as tmp:
        stage = Path(tmp)
        payload = stage / "report.json"
        payload.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        (stage / "report.html").write_text(html_report(report), encoding="utf-8")
        if pdf_python:
            subprocess.run([pdf_python, str(ROOT / "shared/render_pdf.py"), str(payload),
                            str(stage / "report.pdf")], check=True)
        output.mkdir()
        try:
            for file in stage.iterdir():
                file.replace(output / file.name)
        except BaseException:
            shutil.rmtree(output)
            raise


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("origin", help="One HTTPS origin you operate, without a path")
    parser.add_argument("--out", type=Path, required=True, help="New report directory")
    parser.add_argument("--profile", default="existing", choices=PROFILES)
    parser.add_argument("--expect", default="observe", choices=("observe", "compatible", "hybrid-only"))
    parser.add_argument("--ca-file", help="Optional trusted private CA bundle")
    parser.add_argument("--peer-ip", help="Pin one edge IP while keeping the hostname for SNI and verification")
    parser.add_argument("--timeout", type=float, default=5.0)
    parser.add_argument("--pdf-python", help="Optional Python executable with ReportLab installed")
    args = parser.parse_args()
    try:
        if args.out.exists():
            raise ValueError("choose a new output directory")
        report = measure(args.origin, args.profile, args.expect, args.ca_file, args.peer_ip, args.timeout)
        write_report(report, args.out, args.pdf_python)
        print(f"{report['verdict']}: {args.out / 'report.html'}")
        return report["exit_code"]
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        print(str(exc), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
