"""Local, registry-only MCP 2025-11-25 server over stdio."""

from contextlib import ExitStack, contextmanager
import hashlib
import ipaddress
import json
import math
import os
from pathlib import Path
import re
import ssl
import stat
import sys
import tempfile

from .. import client_auth, probe
from . import scan


_VERSION = "2025-11-25"
_REQUEST_LIMIT = 16 * 1024
_REPLY_LIMIT = 512 * 1024
_REGISTRY_LIMIT = _CA_LIMIT = 64 * 1024
_EVIDENCE_LIMIT = 128 * 1024
_FILE_LIMIT = 256 * 1024
_SOURCE_LIMIT = 2 * 1024 * 1024
_FILE_COUNT = 64
_NAME_COUNT = 64
_ID_COUNT = 4096
_ID_LENGTH = 128
_TLS_TIMEOUT = 3.0
_CLIENT_CAPABILITIES = {
    "experimental": dict,
    "roots": {"listChanged": bool},
    "sampling": {"context": dict, "tools": dict},
    "elicitation": {"form": dict, "url": dict},
    "tasks": {"list": dict, "cancel": dict, "requests": {
        "sampling": {"createMessage": dict}, "elicitation": {"create": dict},
    }},
}
_NAME_RULE = r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}"
_NAME = re.compile(_NAME_RULE)
_PART = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.-]{0,127}")
_SHA256 = re.compile(r"[0-9a-f]{64}")
_PEM = re.compile(rb"-----BEGIN CERTIFICATE-----\r?\n[A-Za-z0-9+/=\r\n]+-----END CERTIFICATE-----")
_DIR_FLAGS = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_DIRECTORY", 0)
_FILE_FLAGS = (os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
               | getattr(os, "O_BINARY", 0))
_SAFE_OPEN = (hasattr(os, "O_DIRECTORY") and hasattr(os, "O_NOFOLLOW") and hasattr(os, "O_NONBLOCK")
              and os.open in os.supports_dir_fd and os.stat in os.supports_dir_fd
              and os.stat in os.supports_follow_symlinks)
_TOOLS = {
    "inventory_source": ("source", "Scan the source files pinned in a configured manifest."),
    "read_evidence": ("evidence", "Return a configured, digest-pinned saved inventory as data."),
    "check_https": ("target", "Check TLS 1.3 at a configured owned loopback endpoint."),
}


class _Issue(ValueError):
    """Fixed public reason, never an exception message from an input or OS call."""


def _unique(pairs):
    value = {}
    for key, item in pairs:
        if key in value:
            raise ValueError
        value[key] = item
    return value


def _nonfinite(_):
    raise ValueError


def _float(text):
    value = float(text)
    if not math.isfinite(value):
        raise ValueError
    return value


def _int(text):
    if len(text) > 32:
        raise ValueError
    return int(text)


def _parse(raw):
    return json.loads(raw.decode("utf-8"), object_pairs_hook=_unique, parse_constant=_nonfinite,
                      parse_float=_float, parse_int=_int)


def _shape(value, keys):
    return isinstance(value, dict) and value.keys() == keys


def _matches(pattern, value):
    return isinstance(value, str) and pattern.fullmatch(value) is not None


def _capability_types(value, schema):
    if not isinstance(schema, dict):
        return isinstance(value, schema)
    return isinstance(value, dict) and all(
        _capability_types(value[key], child) for key, child in schema.items() if key in value
    )


def _parts(value):
    if not isinstance(value, str) or len(value) > 512:
        raise _Issue("invalid_registry")
    parts = tuple(value.split("/"))
    if len(parts) > 16 or not all(_PART.fullmatch(part) and not part.endswith(".") for part in parts):
        raise _Issue("invalid_registry")
    return parts


def _mode(info, predicate):
    if not predicate(info.st_mode) or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        raise _Issue("unsafe_local_input")


@contextmanager
def _directory(anchor, parts):
    fd = os.dup(anchor) if anchor is not None else os.open("/", _DIR_FLAGS)
    try:
        _mode(os.fstat(fd), stat.S_ISDIR)
        for part in parts:
            child = os.open(part, _DIR_FLAGS, dir_fd=fd)
            os.close(fd)
            fd = child
            _mode(os.fstat(fd), stat.S_ISDIR)
        yield fd
    finally:
        os.close(fd)


def _read(anchor, parts, limit):
    with _directory(anchor, parts[:-1]) as folder:
        name = parts[-1]
        before = os.stat(name, dir_fd=folder, follow_symlinks=False)
        _mode(before, stat.S_ISREG)
        if before.st_nlink != 1:
            raise _Issue("unsafe_local_input")
        with os.fdopen(os.open(name, _FILE_FLAGS, dir_fd=folder), "rb", buffering=0) as stream:
            opened = os.fstat(stream.fileno())
            _mode(opened, stat.S_ISREG)
            if opened.st_nlink != 1 or not os.path.samestat(before, opened):
                raise _Issue("unsafe_local_input")
            if opened.st_size > limit:
                raise _Issue("input_limit")
            data = bytearray()
            while True:
                allowance = limit - len(data)
                chunk = stream.read(min(allowance, 65536) or 1)
                if not chunk:
                    return data
                if len(chunk) > allowance:
                    raise _Issue("input_limit")
                data.extend(chunk)


def _descriptor_path(fd, opened):
    """A path that opens this descriptor's file, whatever its configured name now points to.

    Linux only. Elsewhere None: the check is then unsupported, never run from a copy or a reopened name."""
    path = f"/proc/self/fd/{fd}"
    try:
        return path if os.path.samestat(os.stat(path), opened) else None
    except (OSError, ValueError):
        return None


@contextmanager
def _held(anchor, parts, limit):
    """Open a configured file under the same rules as _read, but leave reading it to OpenSSL.

    Yield a path to the open descriptor, or None, and close the descriptor on every path."""
    with _directory(anchor, parts[:-1]) as folder:
        name = parts[-1]
        before = os.stat(name, dir_fd=folder, follow_symlinks=False)
        _mode(before, stat.S_ISREG)
        if before.st_nlink != 1:
            raise _Issue("unsafe_local_input")
        fd = os.open(name, _FILE_FLAGS, dir_fd=folder)
    try:
        opened = os.fstat(fd)
        _mode(opened, stat.S_ISREG)
        if opened.st_nlink != 1 or not os.path.samestat(before, opened):
            raise _Issue("unsafe_local_input")
        if opened.st_size > limit:
            raise _Issue("input_limit")
        yield _descriptor_path(fd, opened)
    finally:
        os.close(fd)


def _pinned(raw, expected):
    if hashlib.sha256(raw).hexdigest() != expected:
        raise _Issue("digest_mismatch")
    return raw


def _source(entry):
    if not _shape(entry, {"root", "files"}):
        raise _Issue("invalid_registry")
    # An empty walk duplicates the already-open source descriptor. The "."
    # shorthand is not accepted by the shared child-path validator.
    root = () if entry["root"] == "." else _parts(entry["root"])
    files = entry["files"]
    if not isinstance(files, dict) or not 1 <= len(files) <= _FILE_COUNT:
        raise _Issue("invalid_registry")
    manifest = {}
    for name, digest in files.items():
        parts = _parts(name)
        if (Path(parts[-1]).suffix not in {".py", ".kt", ".java"}
                or set(parts[:-1]) & scan.SKIP or not _matches(_SHA256, digest)):
            raise _Issue("invalid_registry")
        manifest[parts] = digest
    if any(parts[:i] in manifest for parts in manifest for i in range(1, len(parts))):
        raise _Issue("invalid_registry")
    return root, manifest


def _evidence(entry):
    if (not _shape(entry, {"path", "type", "sha256"}) or entry["type"] != "source_inventory"
            or not _matches(_SHA256, entry["sha256"])):
        raise _Issue("invalid_registry")
    return _parts(entry["path"]), entry["sha256"]


def _client(entry):
    """Optional client certificate settings: files under ca_root, a passphrase variable's name."""
    if not any(field in entry for field in client_auth.FIELDS):
        return None
    if any(field in entry and not isinstance(entry[field], str) for field in client_auth.FIELDS):
        raise _Issue("invalid_registry")
    try:
        settings = client_auth.credentials(*(entry.get(field) for field in client_auth.FIELDS))
    except ValueError:
        raise _Issue("invalid_registry") from None
    return _parts(settings.cert), _parts(settings.key), settings.passphrase_env


def _target(entry):
    required = {"host", "port", "ca_file"}
    if not isinstance(entry, dict) or not required <= entry.keys() or entry.keys() - required - set(client_auth.FIELDS):
        raise _Issue("invalid_registry")
    host, port = entry["host"], entry["port"]
    if (not isinstance(host, str) or len(host) > 45 or "%" in host
            or type(port) is not int or not 1 <= port <= 65535):
        raise _Issue("invalid_registry")
    host = ipaddress.ip_address(host)
    if not (host.version == 4 and host.is_loopback or host == ipaddress.IPv6Address("::1")):
        raise _Issue("invalid_registry")
    return str(host), port, _parts(entry["ca_file"]), _client(entry)


def _registry(raw, roots=((), ())):
    """Validate a registry. roots: the absolute parts of --source-root and --fixture-root, the same
    directory by default."""
    document = _parse(raw)
    if (not _shape(document, {"schema_version", "sources", "evidence", "evidence_root", "targets", "ca_root"})
            or type(document["schema_version"]) is not int or document["schema_version"] != 1):
        raise _Issue("invalid_registry")
    tables = {}
    for field, validator in (("sources", _source), ("evidence", _evidence), ("targets", _target)):
        entries = document[field]
        if not isinstance(entries, dict) or len(entries) > _NAME_COUNT or not all(map(_NAME.fullmatch, entries)):
            raise _Issue("invalid_registry")
        tables[field] = {name: validator(entry) for name, entry in entries.items()}
    evidence_root, ca_root = _parts(document["evidence_root"]), _parts(document["ca_root"])
    # CA, evidence and source files are read into Python; a client certificate or key never may be one.
    # Compare case-folded absolute names, since the file system may ignore case. Every directory is
    # opened without following links and every file must have one link, so a file has no second name
    # here, except through a second mount of the same file system, which names cannot reveal.
    source_root, fixture_root = roots

    def folded(*groups):
        return tuple(part.casefold() for parts in groups for part in parts)

    read = {folded(fixture_root, ca_root, target[2]) for target in tables["targets"].values()}
    read |= {folded(fixture_root, evidence_root, path) for path, _ in tables["evidence"].values()}
    read |= {folded(source_root, root, parts) for root, manifest in tables["sources"].values() for parts in manifest}
    for target in tables["targets"].values():
        if target[3] is not None and any(folded(fixture_root, ca_root, parts) in read for parts in target[3][:2]):
            raise _Issue("invalid_registry")
    return tables, evidence_root, ca_root


def _inventory(anchor, entry):
    root, manifest = entry
    remaining = _SOURCE_LIMIT
    with _directory(anchor, root) as source, tempfile.TemporaryDirectory(prefix="pqtls-mcp-") as snapshot:
        for parts, digest in sorted(manifest.items()):
            raw = _pinned(_read(source, parts, min(remaining, _FILE_LIMIT)), digest)
            remaining -= len(raw)
            dest = Path(snapshot).joinpath(*parts)
            dest.parent.mkdir(parents=True, exist_ok=True)
            with dest.open("xb") as staged:
                staged.write(raw)
        report = scan.scan(snapshot)
    return {"status": "incomplete" if report["diagnostics"] else "observed", "report": report}


def _saved_inventory(document):
    if (not _shape(document, {"schema_version", "source_files", "findings", "diagnostics"})
            or type(document["schema_version"]) is not int or document["schema_version"] != 1):
        return False
    counts = document["source_files"]
    if (not isinstance(counts, dict) or counts.keys() - {".py", ".kt", ".java"}
            or any(type(count) is not int or count < 1 for count in counts.values())):
        return False
    findings, diagnostics = document["findings"], document["diagnostics"]
    if not isinstance(findings, list) or not isinstance(diagnostics, list):
        return False
    text = {"file", "kind", "framework", "declaration"}
    optional = {"path_fragment", "origin", "env_key"}
    return (all(_shape(row, text | optional | {"line"}) and type(row["line"]) is int and row["line"] > 0
                and all(isinstance(row[key], str) for key in text) and row["kind"] in ("route", "outbound")
                and all(row[key] is None or isinstance(row[key], str) for key in optional) for row in findings)
            and all(_shape(row, {"file", "reason"}) and all(isinstance(v, str) for v in row.values())
                    for row in diagnostics))


def _saved(anchor, root, entry):
    path, digest = entry
    raw = _pinned(_read(anchor, root + path, _EVIDENCE_LIMIT), digest)
    try:
        report = _parse(raw)
    except (ValueError, RecursionError):
        raise _Issue("invalid_evidence") from None
    if not _saved_inventory(report):
        raise _Issue("invalid_evidence")
    return {"status": "saved", "type": "source_inventory", "sha256": digest, "report": report}


def _verify_ca(raw):
    end = 0
    for block in _PEM.finditer(raw):
        if raw[end:block.start()].strip():
            raise _Issue("invalid_ca")
        end = block.end()
    if not end or raw[end:].strip():
        raise _Issue("invalid_ca")
    try:
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        context.load_verify_locations(cadata=raw.decode("ascii"))
        if not context.cert_store_stats()["x509_ca"]:
            raise _Issue("invalid_ca")
    except (OSError, ValueError):
        raise _Issue("invalid_ca") from None


def _https(anchor, root, entry):
    host, port, path, client = entry
    ca = _read(anchor, root + path, _CA_LIMIT)
    _verify_ca(ca)
    if os.environ.get("SSLKEYLOGFILE"):
        raise _Issue("tls_key_logging_enabled")
    with ExitStack() as held:
        extra = {}
        if client is not None:
            # The certificate and key are never read into Python or copied: OpenSSL opens the
            # descriptors validated here, so a renamed or replaced configured path is never used.
            cert, key, passphrase_env = client
            files = [held.enter_context(_held(anchor, root + parts, _CA_LIMIT)) for parts in (cert, key)]
            if None in files:
                return {"status": "inconclusive", "result": "inconclusive", "reason": "unsupported_runtime",
                        "group": None}
            extra["credentials"] = client_auth.Credentials(*files, passphrase_env)
        # check_endpoint accepts only a filename; never reopen the configured path.
        with tempfile.TemporaryDirectory(prefix="pqtls-mcp-") as directory:
            bundle = Path(directory) / "ca.pem"
            bundle.write_bytes(ca)
            observation = probe.check_endpoint(host, port, str(bundle), _TLS_TIMEOUT, **extra)
    return {"status": "inconclusive" if observation[0] == "inconclusive" else "observed",
            **probe.observed(observation)}


def _tool_list():
    return {"tools": [
        {"name": name, "description": description,
         "inputSchema": {"type": "object", "properties": {
             field: {"type": "string", "pattern": f"^{_NAME_RULE}$", "minLength": 1, "maxLength": 64}},
             "required": [field], "additionalProperties": False}}
        for name, (field, description) in _TOOLS.items()
    ]}


def _encode(message):
    data = bytearray()
    for part in json.JSONEncoder(ensure_ascii=True, allow_nan=False, separators=(",", ":")).iterencode(message):
        if len(part) > _REPLY_LIMIT - len(data):
            raise _Issue("reply_limit")
        data.extend(part.encode("ascii"))
    return data


def _tool_result(outcome, *, error=False):
    return {"isError": error, "structuredContent": outcome,
            "content": [{"type": "text", "text": _encode(outcome).decode("ascii")}]}


def _rpc_error(code, message, identifier=None):
    return {"jsonrpc": "2.0", "id": identifier, "error": {"code": code, "message": message}}


class _Session:
    def __init__(self, source_anchor, fixture_anchor, registry):
        self.source_anchor = source_anchor
        self.fixture_anchor = fixture_anchor
        self.tables, self.evidence_root, self.ca_root = registry
        self.phase = "new"
        self.ids = set()

    def _call(self, params):
        if (params.keys() - {"name", "arguments"} or not isinstance(params.get("name"), str)
                or params["name"] not in _TOOLS
                or ("arguments" in params and not isinstance(params["arguments"], dict))):
            raise _Issue("invalid_params")
        name = params["name"]
        field, _ = _TOOLS[name]
        args = params.get("arguments")
        if not _shape(args, {field}) or not _matches(_NAME, args[field]):
            return _tool_result({"status": "error", "reason": "invalid_arguments"}, error=True)
        table, action = {
            "inventory_source": ("sources", lambda entry: _inventory(self.source_anchor, entry)),
            "read_evidence": ("evidence", lambda entry: _saved(self.fixture_anchor, self.evidence_root, entry)),
            "check_https": ("targets", lambda entry: _https(self.fixture_anchor, self.ca_root, entry)),
        }[name]
        try:
            entry = self.tables[table].get(args[field])
            if entry is None:
                raise _Issue("not_configured")
            return _tool_result(action(entry))
        except _Issue as exc:
            return _tool_result({"status": "error", "reason": str(exc)}, error=True)
        except OSError:
            return _tool_result({"status": "error", "reason": "local_input_unavailable"}, error=True)

    def _dispatch(self, method, params, identifier):
        if method == "ping":
            if params:
                raise _Issue("invalid_params")
            return {}
        if method == "initialize":
            if self.phase != "new":
                return _rpc_error(-32600, "Invalid Request", identifier)
            if (not _shape(params, {"protocolVersion", "capabilities", "clientInfo"})
                    or not isinstance(params["protocolVersion"], str) or not params["protocolVersion"]
                    or not isinstance(params["capabilities"], dict) or not isinstance(params["clientInfo"], dict)
                    or not all(isinstance(params["clientInfo"].get(key), str) for key in ("name", "version"))):
                raise _Issue("invalid_params")
            capabilities = params["capabilities"]
            if (not _capability_types(capabilities, _CLIENT_CAPABILITIES)
                    or not all(isinstance(value, dict) for value in capabilities.get("experimental", {}).values())):
                raise _Issue("invalid_params")
            self.phase = "initializing"
            return {"protocolVersion": _VERSION, "capabilities": {"tools": {}},
                    "serverInfo": {"name": "pytest-pqtls", "version": "1"}}
        if method not in ("tools/list", "tools/call"):
            return _rpc_error(-32601, "Method not found", identifier)
        if self.phase != "ready":
            return _rpc_error(-32002, "Server not initialized", identifier)
        if method == "tools/call":
            return self._call(params)
        if params:
            raise _Issue("invalid_params")
        return _tool_list()

    def handle(self, request):
        if (not isinstance(request, dict) or request.get("jsonrpc") != "2.0"
                or not isinstance(request.get("method"), str)):
            return _rpc_error(-32600, "Invalid Request")
        identifier = request.get("id")
        notice = "id" not in request
        params = request.get("params", {})
        valid = (not (request.keys() - {"jsonrpc", "method", "id", "params"}) and isinstance(params, dict)
                 and isinstance(params.get("_meta", {}), dict))
        if notice:
            if (valid and self.phase == "initializing" and request["method"] == "notifications/initialized"
                    and not (params.keys() - {"_meta"})):
                self.phase = "ready"
            return None
        if not (type(identifier) is int or isinstance(identifier, str) and len(identifier) <= _ID_LENGTH):
            return _rpc_error(-32600, "Invalid Request")
        if identifier in self.ids:
            return _rpc_error(-32600, "Invalid Request")
        if len(self.ids) >= _ID_COUNT:
            return _rpc_error(-32000, "Session request limit", identifier)
        self.ids.add(identifier)
        if not valid:
            return _rpc_error(-32602, "Invalid params", identifier)
        params.pop("_meta", None)
        try:
            result = self._dispatch(request["method"], params, identifier)
            if "jsonrpc" in result:
                return result
            return {"jsonrpc": "2.0", "id": identifier, "result": result}
        except _Issue:
            return _rpc_error(-32602, "Invalid params", identifier)
        except Exception:
            return _rpc_error(-32603, "Internal error", identifier)


def _write(output, reply):
    try:
        wire = _encode(reply)
    except _Issue:
        wire = _encode(_rpc_error(-32001, "Reply limit", reply["id"]))
    wire.append(10)
    output.write(wire)
    output.flush()


def _serve(source, output, session):
    while raw := source.readline(_REQUEST_LIMIT + 2):
        if len(raw) > _REQUEST_LIMIT + 1 or (not raw.endswith(b"\n") and len(raw) > _REQUEST_LIMIT):
            _write(output, _rpc_error(-32001, "Request limit"))
            return 2
        if not raw.endswith(b"\n"):
            _write(output, _rpc_error(-32700, "Parse error"))
            return 2
        try:
            request = _parse(raw)
        except (ValueError, RecursionError):
            reply = _rpc_error(-32700, "Parse error")
        else:
            reply = session.handle(request)
        if reply is not None:
            _write(output, reply)
    return 0


def _startup_path(value):
    if not value:
        raise _Issue("invalid_startup_path")
    path = Path(value)
    if not path.is_absolute():
        path = Path.cwd() / path
    if path.anchor != "/" or ".." in path.parts or len(path.parts) < 2:
        raise _Issue("invalid_startup_path")
    return path


def main(argv=None):
    args = sys.argv[1:] if argv is None else argv
    options = dict(zip(args[::2], args[1::2]))
    if len(args) != 6 or options.keys() != {"--registry", "--source-root", "--fixture-root"}:
        print("usage: python -m pytest_pqtls.discovery.mcp --registry FILE --source-root DIR --fixture-root DIR",
              file=sys.stderr)
        return 2
    if not _SAFE_OPEN:
        print("mcp: unsupported local file runtime", file=sys.stderr)
        return 2
    try:
        path = _startup_path(options["--registry"])
        source = _startup_path(options["--source-root"])
        fixture = _startup_path(options["--fixture-root"])
        with (
            _directory(None, source.parts[1:]) as source_anchor,
            _directory(None, fixture.parts[1:]) as fixture_anchor,
            _directory(None, path.parts[1:-1]) as registry_dir,
        ):
            registry = _registry(_read(registry_dir, (path.name,), _REGISTRY_LIMIT),
                                 (source.parts[1:], fixture.parts[1:]))
            return _serve(sys.stdin.buffer, sys.stdout.buffer, _Session(source_anchor, fixture_anchor, registry))
    except (ValueError, OSError, RecursionError):
        print("mcp: local startup or transport failure", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
