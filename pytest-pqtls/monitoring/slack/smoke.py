"""Run real Alertmanager against loopback stand-ins for Slack and an existing receiver."""
import argparse
from collections import Counter
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import socket
import subprocess
import tempfile
from textwrap import indent
from threading import Condition, Thread
import time
from urllib.request import build_opener, ProxyHandler, Request


def local_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


@contextmanager
def http_sink():
    events = []
    changed = Condition()
    class Sink(BaseHTTPRequestHandler):
        def do_POST(self):
            payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            with changed:
                events.append((self.path, payload))
                changed.notify_all()
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"ok")

        def log_message(self, fmt, *args):
            pass

    with ThreadingHTTPServer(("127.0.0.1", 0), Sink) as server:
        thread = Thread(target=server.serve_forever)
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}", events, changed
        finally:
            server.shutdown()
            thread.join()


# Real rule names and label shapes. The API carries synthetic observations.
CASES = [
    ("PQTLSHybridRegression", dict(service="checkout", environment="staging",
                                   check="deployed_endpoint", severity="high")),
    ("PQTLSClassicalObserved", dict(service="worker", environment="ci",
                                    check="client_fixture", severity="warning")),
    ("PQTLSPolicyDrift", dict(service="gateway", environment="prod", check="policy_drift",
                             dimension="runtime", severity="high")),
    ("PqTlsLiveLogUnavailable", dict(job="pqtls-collector", instance="proxy:9469")),
]
CONTROL = "UnrelatedExample"


def notification_check(events, stage):
    expected = Counter(name for name, _ in CASES)
    attachments = [a for path, body in events if path == "/slack"
                   for a in body["attachments"]]
    for a in attachments:
        assert CONTROL not in a["title"]
    actual = Counter()
    for a in attachments:
        for name, labels in CASES:
            if a["title"] != f"{stage.upper()} · {name}":
                continue
            actual[name] += 1
            color = "good" if stage == "resolved" else ("danger" if labels.get("severity") == "high" else "warning")
            assert a["color"] == color
            for key, value in labels.items():
                if key != "severity":
                    assert f"{key.capitalize()}: {value}" in a["text"], a["text"]
            detail = "Alert condition cleared." if stage == "resolved" else f"Test observation for {name}"
            assert detail in a["text"], a["text"]
    assert all(n <= 1 for n in actual.values()), actual
    # The pre-existing sibling receives toolkit alerts and the non-toolkit control.
    original = {a["labels"]["alertname"] for path, body in events if path == "/existing"
                for a in body["alerts"] if a["status"] == stage}
    return actual == expected and original == set(expected) | {CONTROL}


def run(alertmanager, amtool, root, sink, events, changed):
    parts = Path(__file__).resolve().parent
    url_file = root / "webhook-url"
    url_file.write_text(sink + "/slack\n")
    url_file.chmod(0o600)
    receiver = (parts/"receiver.yml").read_text().replace("/run/secrets/pqtls-slack-webhook", str(url_file))
    routes = (parts/"route.yml").read_text().replace("group_wait: 30s", "group_wait: 1s").replace("group_interval: 5m", "group_interval: 1s")
    routes += "- receiver: existing\n"
    config = root/"alertmanager.yml"
    config.write_text(
        "route:\n  receiver: existing\n  group_by: [alertname]\n"
        "  group_wait: 1s\n  group_interval: 1s\n  repeat_interval: 4h\n  routes:\n" +
        indent(routes, "    ") + "receivers:\n" + indent(receiver, "  ") +
        f"  - name: existing\n    webhook_configs:\n      - url: {sink}/existing\n        send_resolved: true\n"
    )
    subprocess.run([amtool, "check-config", str(config)], check=True)
    addr = f"127.0.0.1:{local_port()}"
    opener = build_opener(ProxyHandler({}))
    cmd = [alertmanager, f"--config.file={config}", f"--web.listen-address={addr}",
           f"--storage.path={root/'data'}", "--cluster.listen-address="]
    with (root/"stderr").open("w+") as log, subprocess.Popen(cmd, stderr=log, stdout=log) as proc:
        try:
            deadline = time.monotonic() + 10
            while time.monotonic() < deadline:
                if proc.poll() is not None:
                    log.seek(0)
                    raise RuntimeError(log.read())
                try:
                    with opener.open(f"http://{addr}/-/ready", timeout=1) as response:
                        if response.status == 200:
                            break
                except OSError:
                    pass
                time.sleep(.05)
            else:
                raise TimeoutError("local Alertmanager readiness")
            now = datetime.now(timezone.utc)
            start = (now - timedelta(minutes=1)).isoformat()
            for stage in ("firing", "resolved"):
                end = now + (timedelta(minutes=10) if stage == "firing" else timedelta(0))
                alerts = [
                    dict(labels=dict(alertname=name, **labels), startsAt=start, endsAt=end.isoformat(),
                         annotations={"summary": f"Test observation for {name}"})
                    for name, labels in [*CASES, (CONTROL, {})]
                ]
                post = Request(f"http://{addr}/api/v2/alerts", data=json.dumps(alerts).encode(),
                               headers={"Content-Type": "application/json"}, method="POST")
                with opener.open(post, timeout=3) as response:
                    assert 200 <= response.status < 300
                with changed:
                    assert changed.wait_for(lambda: notification_check(events, stage), timeout=15), stage
                print(f"PASS {stage}: Slack payloads for all four sources; existing route also delivered; unrelated control excluded from Slack", flush=True)
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--alertmanager", default="alertmanager")
    parser.add_argument("--amtool", default="amtool")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as temp, http_sink() as (sink, events, changed):
        run(args.alertmanager, args.amtool, Path(temp), sink, events, changed)
