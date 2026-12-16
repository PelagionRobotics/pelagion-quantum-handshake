"""The public pq_tls_server and pq_mtls_server pytest fixtures."""

from contextlib import contextmanager, ExitStack
from collections import Counter
from dataclasses import dataclass, field
import errno
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time

import pytest
import trustme

from . import retries
from ._server import EXPECTED_GROUP
from .jobs import _MANAGED_FIXTURE_ROOT
from .metrics import classify_group, require_path, validate_identity, write_metrics


_OBSERVATION_EXPECTED = pytest.StashKey[bool]()
_EVIDENCE_TIMEOUT = 5  # Allow the helper's four-second socket timeout to settle first.
# Half a second in all: Windows refuses to open a file in the instant the helper replaces it.
_READ_ATTEMPTS = 50
_READ_PAUSE = 0.01
# Two seconds in all: on Windows a helper behind a virtual environment's launcher ends a moment after the
# launcher, and until then its log file cannot be removed.
_REMOVE_ATTEMPTS = 100
_REMOVE_PAUSE = 0.02


def pytest_addoption(parser):
    parser.addoption(
        "--pqtls-python", help="Path to a helper Python with TLS group support "
        "(default: PQTLS_PYTHON, then the current interpreter)."
    )
    parser.addoption("--pqtls-retry-config", help="Path to a JSON retry policy")
    parser.addoption("--pqtls-helper-retries", type=int, help="Override the helper startup retry budget")
    parser.addoption("--pqtls-metrics-file", help="Write one Prometheus snapshot for the pytest session")
    parser.addoption("--pqtls-service", default=os.environ.get("PQTLS_SERVICE"))
    parser.addoption("--pqtls-environment", default=os.environ.get("PQTLS_ENVIRONMENT"))


def pytest_configure(config):
    try:
        policy = retries.load_policy(config.getoption("--pqtls-retry-config"))
        override = config.getoption("--pqtls-helper-retries")
        if override is not None:
            policy = retries.validate(retries.merge(policy, {"operations": {"helper_start": {"retries": override}}}))
        config._pqtls_retry_policy = policy
    except (ValueError, OSError) as exc:
        raise pytest.UsageError(str(exc)) from exc
    if config.getoption("--pqtls-metrics-file") is not None:
        try:
            require_path("--pqtls-metrics-file", config.getoption("--pqtls-metrics-file"))
            validate_identity(config.getoption("--pqtls-service"), config.getoption("--pqtls-environment"))
        except ValueError as exc:
            raise pytest.UsageError(str(exc)) from exc
        if not hasattr(config, "workerinput"):
            config.pluginmanager.register(SessionMetrics(config), "pqtls-session-metrics")


@pytest.hookimpl(wrapper=True)
def pytest_runtest_makereport(item, call):
    report = yield
    if report.when in ("setup", "call") and item.stash.get(_OBSERVATION_EXPECTED, False):
        # Pytest's report serializer carries extra attributes over xdist.
        report._pqtls_observation_expected = True
    return report


class SessionMetrics:
    def __init__(self, config):
        self.config = config
        self.counts = Counter()
        self.pending_observations = set()
        self.incomplete = False
        self.start = time.monotonic()

    @pytest.hookimpl(optionalhook=True)
    def pytest_testnodedown(self, node, error):
        if error is not None:
            self.incomplete = True

    def pytest_runtest_logreport(self, report):
        # With --dist=each, multiple workers can report the same nodeid.
        execution = (getattr(report, "worker_id", None), report.nodeid)
        if report.when in ("setup", "call"):
            if getattr(report, "_pqtls_observation_expected", False):
                self.pending_observations.add(execution)
        elif report.when == "teardown":
            observed = False
            for key, value in report.user_properties:
                if key == "pqtls_observations":
                    self.counts.update(json.loads(value))
                    observed = True
            if execution in self.pending_observations:
                self.pending_observations.remove(execution)
                if not observed:
                    self.incomplete = True

    def pytest_sessionfinish(self, session, exitstatus):
        if self.incomplete or self.pending_observations or not self.counts or exitstatus not in (0, 1):
            self.counts["inconclusive"] += 1
        try:
            retries.io_call(self.config._pqtls_retry_policy, "metrics", lambda: write_metrics(
                self.config.getoption("--pqtls-metrics-file"), self.config.getoption("--pqtls-service"),
                self.config.getoption("--pqtls-environment"), "client_fixture", self.counts,
                time.monotonic() - self.start))
        except OSError as exc:
            retries.emit("error", "metrics_write_failed", errno=exc.errno)
            if exitstatus == 0:
                session.exitstatus = 2


def _remove_tree(directory):
    for attempt in range(_REMOVE_ATTEMPTS):
        try:
            shutil.rmtree(directory)
            return
        except PermissionError:
            if attempt == _REMOVE_ATTEMPTS - 1:
                raise
            time.sleep(_REMOVE_PAUSE)


def _read_json(path):
    for attempt in range(_READ_ATTEMPTS):
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except PermissionError:
            if attempt == _READ_ATTEMPTS - 1:
                raise
            time.sleep(_READ_PAUSE)


@dataclass(frozen=True)
class TLSFixture:
    url: str
    ca_file: str
    _directory: Path
    _process: subprocess.Popen
    client_cert_file: str | None = None
    client_key_file: str | None = None
    _client_ca: trustme.CA | None = field(default=None, repr=False, compare=False)

    def _read_evidence(self):
        return _read_json(self._directory / "evidence.json")

    def _evidence(self):
        if self._process.poll() is not None:
            raise RuntimeError("TLS helper exited before the evidence could be read")
        return self._read_evidence()

    def _await_evidence(self):
        """Return the latest readable snapshot and an unavailability reason, if any."""
        deadline = time.monotonic() + _EVIDENCE_TIMEOUT
        evidence = boundary = None
        while True:
            try:
                evidence = self._read_evidence()
            except (OSError, ValueError) as exc:
                return evidence, f"cannot read TLS helper evidence: {exc}"
            if self._process.poll() is not None:
                return evidence, "TLS helper exited before evidence was confirmed"
            if boundary is None:
                # Later accepts may appear in the snapshot but cannot extend this wait.
                boundary = evidence["started"]
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return evidence, f"timed out waiting for TLS helper operation {boundary} to settle"
            if evidence["settled"] >= boundary:
                if evidence["incomplete"]:
                    return evidence, "TLS helper ended an incomplete HTTP operation"
                return evidence, None
            time.sleep(min(0.02, remaining))

    @property
    def observed_groups(self):
        """Snapshot of the negotiated groups on completed GET/POST requests."""
        return self._evidence()["groups"]

    def assert_hybrid_key_exchange(self):
        """Return confirmed group counts or raise an explanatory assertion."""
        evidence, unavailable = self._await_evidence()
        if unavailable is not None:
            raise AssertionError(f"TLS fixture evidence unavailable: {unavailable}")
        groups = evidence["groups"]
        if evidence.get("refused"):
            raise AssertionError(f"Refused client handshakes: {evidence['refused']}. "
                                 f"Completed request groups: {groups}")
        if evidence["handshake_errors"]:
            raise AssertionError(f"TLS handshake errors: {evidence['handshake_errors']}. "
                                 f"Completed request groups: {groups}")
        if not groups:
            raise AssertionError("No GET or POST request completed on this fixture")
        if "<unavailable>" in groups:
            raise AssertionError(f"Missing negotiated-group evidence: {groups}")
        if set(groups) != {EXPECTED_GROUP}:
            raise AssertionError(f"Expected {EXPECTED_GROUP} on every connection. "
                                 f"Observed: {groups}")
        return groups


def write_credentials(directory):
    ca = trustme.CA()
    leaf = ca.issue_cert("127.0.0.1")
    ca.cert_pem.write_to_path(directory / "ca.pem")
    leaf.cert_chain_pems[0].write_to_path(directory / "server.pem")
    leaf.private_key_pem.write_to_path(directory / "key.pem")


def write_client_credentials(directory):
    """Write a client CA for the helper and a certificate it issued; return that CA."""
    ca = trustme.CA()
    leaf = ca.issue_cert("client.test")
    ca.cert_pem.write_to_path(directory / "client-ca.pem")
    leaf.cert_chain_pems[0].write_to_path(directory / "client.pem")
    leaf.private_key_pem.write_to_path(directory / "client-key.pem")
    return ca


class HelperTransient(RuntimeError):
    def __init__(self, reason, message):
        super().__init__(message)
        self.reason = reason


@contextmanager
def local_server(interpreter, *, client_auth=False):
    directory = Path(tempfile.mkdtemp(prefix="pytest-pqtls-", dir=os.environ.get(_MANAGED_FIXTURE_ROOT)))
    process = None
    spawn_attempted = False
    try:
        write_credentials(directory)
        client = {}
        if client_auth:
            client = dict(client_cert_file=str(directory / "client.pem"),
                          client_key_file=str(directory / "client-key.pem"),
                          _client_ca=write_client_credentials(directory))
        command = [interpreter, "-I", str(Path(__file__).with_name("_server.py")), str(directory)]
        log_path = directory / "helper.log"
        with log_path.open("wb") as log:
            try:
                spawn_attempted = True
                process = subprocess.Popen(command, stdout=log, stderr=log)
            except OSError as exc:
                spawn_attempted = False
                if exc.errno in {errno.EAGAIN, errno.EBUSY, errno.EINTR}:
                    raise HelperTransient("helper_busy", str(exc)) from exc
                raise RuntimeError(f"Cannot start {interpreter!r}. Check --pqtls-python "
                                   f"or PQTLS_PYTHON: {exc}") from exc
            try:
                ready = directory / "ready.json"
                deadline = time.monotonic() + 10
                while not ready.exists():
                    if process.poll() is not None:
                        reason = log_path.read_text(encoding="utf-8", errors="replace").strip()
                        raise RuntimeError(f"TLS helper startup failed: {reason or 'startup timeout'}. "
                                           "Set --pqtls-python or PQTLS_PYTHON to Python 3.15+ "
                                           "with hybrid-capable OpenSSL 3.5+.")
                    if time.monotonic() >= deadline:
                        raise HelperTransient("helper_timeout", "TLS helper initialization timed out")
                    time.sleep(0.02)
                port = _read_json(ready)["port"]
                yield TLSFixture(f"https://127.0.0.1:{port}", str(directory / "ca.pem"),
                                 directory, process, **client)
            finally:
                if process.poll() is None:
                    process.terminate()
                try:
                    process.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    process.kill()
                    try:
                        process.wait(timeout=3)
                    except subprocess.TimeoutExpired as exc:
                        raise RuntimeError(f"TLS helper did not exit after kill; retained {directory}") from exc
    finally:
        if not spawn_attempted or (process is not None and process.returncode is not None):
            _remove_tree(directory)


@contextmanager
def fixture_server(interpreter, policy, *, client_auth=False):
    options = {"client_auth": True} if client_auth else {}
    with ExitStack() as stack:
        def start():
            try:
                return stack.enter_context(local_server(interpreter, **options)), None
            except HelperTransient as exc:
                return None, exc
        server, error = retries.retry(policy, "helper_start", start,
                                     lambda pair: pair[1].reason if pair[1] else None)
        if error is not None:
            raise error
        yield server


@pytest.fixture
def pq_tls_server(pytestconfig, request):
    yield from _serve(pytestconfig, request, client_auth=False)


@pytest.fixture
def pq_mtls_server(pytestconfig, request):
    """Like pq_tls_server, but the handshake demands a certificate from a separate client CA."""
    yield from _serve(pytestconfig, request, client_auth=True)


def _serve(pytestconfig, request, client_auth):
    interpreter = (pytestconfig.getoption("--pqtls-python")
                   or os.environ.get("PQTLS_PYTHON") or sys.executable)
    policy = pytestconfig._pqtls_retry_policy
    if not pytestconfig.getoption("--pqtls-metrics-file"):
        with fixture_server(interpreter, policy, client_auth=client_auth) as server:
            yield server
        return
    request.node.stash[_OBSERVATION_EXPECTED] = True
    counts = Counter()
    try:
        with fixture_server(interpreter, policy, client_auth=client_auth) as server:
            try:
                yield server
            finally:
                evidence, unavailable = server._await_evidence()
                if evidence is not None:
                    for group, number in evidence["groups"].items():
                        counts[classify_group(group)] += number
                    errors = sum(evidence["handshake_errors"].values())
                    if errors:
                        counts["inconclusive"] += errors
                    refused = sum(evidence.get("refused", {}).values())
                    if refused:
                        counts["refused"] += refused
                if unavailable is not None:
                    counts["inconclusive"] += 1
    finally:
        if not counts:
            counts["inconclusive"] = 1
        request.node.user_properties.append(("pqtls_observations", json.dumps(counts)))
