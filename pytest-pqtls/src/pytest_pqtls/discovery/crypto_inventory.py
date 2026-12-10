"""Bounded source-only crypto evidence; never load the scanned modules."""
import ast
from collections import Counter
import hashlib
import io
import json
import os
from pathlib import Path
import stat
import tokenize

from . import crypto_c_rust, crypto_go_java, crypto_js
from .source_tree import entry_mode


MAX_FILE_BYTES = 256 * 1024
MAX_TOTAL_BYTES = 16 * 1024 * 1024
MAX_FILES = 1024
MAX_TOKENS = 20_000
LANGUAGES = {
    ".py": "python", ".js": "javascript", ".ts": "typescript", ".go": "go", ".java": "java",
    ".c": "c", ".cpp": "cpp", ".rs": "rust",
}
PY_MODULES = {"hashlib", "hmac"}
LEGACY = {"MD5", "SHA-1"}
DIGESTS = {
    "md5": "MD5", "sha1": "SHA-1", "sha224": "SHA-224", "sha256": "SHA-256",
    "sha384": "SHA-384", "sha512": "SHA-512",
    **{f"sha3_{size}": f"SHA3-{size}" for size in (224, 256, 384, 512)},
}
NODE_DIGESTS = {name.replace("_", "-"): digest for name, digest in DIGESTS.items()}
PY_CONSTRUCTORS = {f"hashlib.{name}": digest for name, digest in DIGESTS.items()}
PY_APIS = PY_CONSTRUCTORS.keys() | {"hashlib.new", "hmac.new", "hmac.digest"}
HMAC_APIS = {"hmac.new", "hmac.digest", "node:crypto.createHmac", crypto_go_java.GO_HMAC, crypto_go_java.JAVA_MAC}
HASH_APIS = (PY_APIS - HMAC_APIS) | {"node:crypto.createHash", crypto_go_java.GO_SUM, crypto_go_java.JAVA_DIGEST}
DIGEST_RULE = "pqtls.crypto.digest"
HMAC_RULE = "pqtls.crypto.hmac"
# These recognizers emit only the resolved API/algorithm pairs below.
# Selector-bearing APIs can also emit unresolved calls (not CBOM assets).
EXACT_SOURCE_ASSETS = {
    crypto_go_java.GO_SUM: (DIGEST_RULE, "SHA-256"),
    crypto_go_java.JAVA_DIGEST: (DIGEST_RULE, "SHA-256"),
    crypto_go_java.GO_HMAC: (HMAC_RULE, "HMAC-SHA-1"),
    crypto_go_java.JAVA_MAC: (HMAC_RULE, "HMAC-SHA-1"),
    crypto_c_rust.OPENSSL_DIGEST: (DIGEST_RULE, "SHA-256"),
    crypto_c_rust.RUST_DIGEST: (DIGEST_RULE, "SHA-256"),
}
DIGEST_NAMES = set(DIGESTS.values())
HMAC_NAMES = {f"HMAC-{name}" for name in DIGEST_NAMES}
PARSE_DIAGNOSTICS = {
    "token_limit", "invalid_js_token", "unsupported_js_token", "unbalanced_js_delimiter",
    "unsupported_java_unicode_escape", "unterminated_crypto_comment", "unterminated_crypto_literal",
    "unsupported_crypto_token", "unbalanced_crypto_delimiter", "invalid_go_import", "invalid_java_package",
    "crypto_scope_limit", "unsupported_c_preprocessing",
}


def source_asset_supported(rule, api, algorithm):
    if api in EXACT_SOURCE_ASSETS:
        return EXACT_SOURCE_ASSETS[api] == (rule, algorithm)
    if api in HMAC_APIS:
        return rule == HMAC_RULE and algorithm in HMAC_NAMES
    if rule != DIGEST_RULE or api not in HASH_APIS:
        return False
    if api in PY_CONSTRUCTORS:
        return algorithm == PY_CONSTRUCTORS[api]
    return algorithm in DIGEST_NAMES


def name_of_import(alias):
    return alias.asname or alias.name.split(".")[0]


def binding_counts(tree):
    """Over-approximate lexical writes: an ambiguous binding is not evidence."""
    counts = Counter()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            counts.update(name_of_import(alias) for alias in node.names)
        elif isinstance(node, ast.Name) and isinstance(node.ctx, (ast.Store, ast.Del)):
            counts[node.id] += 1
        elif isinstance(node, ast.arg):
            counts[node.arg] += 1
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.ExceptHandler,
                               ast.MatchAs, ast.MatchStar)):
            if node.name is not None:
                counts[node.name] += 1
        elif isinstance(node, ast.MatchMapping) and node.rest:
            counts[node.rest] += 1
        elif isinstance(node, (ast.Global, ast.Nonlocal)):
            counts.update(node.names)
        elif type(node).__name__ in ("TypeVar", "TypeVarTuple", "ParamSpec"):
            counts[node.name] += 1
    return counts


def argument(call, position, keyword):
    if any(isinstance(arg, ast.Starred) for arg in call.args) or any(item.arg is None for item in call.keywords):
        return None
    named = [item.value for item in call.keywords if item.arg == keyword]
    positional = position is not None and len(call.args) > position
    if named:
        return named[0] if len(named) == 1 and not positional else None
    return call.args[position] if positional else None


def literal(node):
    return node.value if isinstance(node, ast.Constant) and isinstance(node.value, str) else None


def call_nodes(tree):
    pending = [(tree, ())]
    while pending:
        node, scope = pending.pop()
        if isinstance(node, ast.Call):
            yield node, scope
        # Skip annotation/type expressions, not just string literals.
        if isinstance(node, ast.AnnAssign):
            if node.value is not None:
                pending.append((node.value, scope))
            continue
        if isinstance(node, (ast.JoinedStr, ast.Subscript)) or type(node).__name__ == "TypeAlias":
            continue
        for field, value in ast.iter_fields(node):
            if field in {"annotation", "returns", "type_params"}:
                continue
            child_scope = scope
            if field == "body" and isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
                child_scope = (*scope, node.name)
            if isinstance(value, ast.AST):
                pending.append((value, child_scope))
            elif isinstance(value, list):
                pending.extend((item, child_scope) for item in value if isinstance(item, ast.AST))


def checksum_constructors(tree):
    """Find a direct digest result assigned to a literal `checksum` mapping key."""
    for node in ast.walk(tree):
        if not isinstance(node, ast.Dict):
            continue
        keys = [literal(key) for key in node.keys]
        if None in keys or keys.count("checksum") != 1:
            continue
        value = node.values[keys.index("checksum")]
        if (isinstance(value, ast.Call) and not value.args and not value.keywords
                and isinstance(value.func, ast.Attribute) and value.func.attr in {"digest", "hexdigest"}
                and isinstance(value.func.value, ast.Call)):
            yield value.func.value


def python_calls(data, path, root):
    reader = io.BytesIO(data).readline
    encoding, _ = tokenize.detect_encoding(reader)
    for index, _ in enumerate(tokenize.tokenize(io.BytesIO(data).readline)):
        if index >= MAX_TOKENS:
            raise ValueError("token_limit")
    tree = ast.parse(data.decode(encoding), filename=path.name)
    counts = binding_counts(tree)
    if counts["*"]:
        return
    shadowed = {name for name in PY_MODULES for base in {root, path.parent}
                if (base / f"{name}.py").exists() or (base / name).is_dir()}
    modules = PY_MODULES - shadowed
    owners = {node.value for node in ast.walk(tree) if isinstance(node, ast.Attribute) and node.attr != "__dict__"}
    # A module passed or assigned as a whole may be mutated through another name.
    escaped = {node.id for node in ast.walk(tree)
               if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load) and node not in owners}
    aliases = {(name_of_import(alias), alias.name) for node in ast.walk(tree) if isinstance(node, ast.Import)
               for alias in node.names if alias.name in modules}
    escaped_modules = {module for name, module in aliases if name in escaped}
    writes = {(node.value.id, node.attr) for node in ast.walk(tree)
              if isinstance(node, ast.Attribute) and isinstance(node.ctx, (ast.Store, ast.Del))
              and isinstance(node.value, ast.Name)}
    # Aliases share the same module object. Suppress the written member
    # throughout the file, including direct from-imports of the member.
    by_alias = {}
    for name, module in aliases:
        by_alias.setdefault(name, set()).add(module)
    mutated = {f"{module}.{member}" for name, member in writes for module in by_alias.get(name, ())}
    imported = {}
    for node in tree.body:
        if isinstance(node, ast.Import):
            names = [(name_of_import(alias), alias.name) for alias in node.names if alias.name in modules]
        elif isinstance(node, ast.ImportFrom) and not node.level and node.module in modules:
            names = [(name_of_import(alias), f"{node.module}.{alias.name}") for alias in node.names]
        else:
            continue
        for name, qualified in names:
            if counts[name] == 1 and qualified.split(".", 1)[0] not in escaped_modules:
                imported[name] = (qualified, node.lineno, node.col_offset)

    def qualified_name(expr, call):
        owner = expr.value if isinstance(expr, ast.Attribute) else expr
        if not isinstance(owner, ast.Name) or owner.id not in imported:
            return None
        name, line, col = imported[owner.id]
        if (line, col) >= (call.lineno, call.col_offset):
            return None
        name = f"{name}.{expr.attr}" if isinstance(expr, ast.Attribute) else name
        return None if name in mutated else name

    checksums = set(checksum_constructors(tree))
    for node, enclosing in sorted(call_nodes(tree), key=lambda item: (item[0].lineno, item[0].col_offset)):
        api = qualified_name(node.func, node)
        if api not in PY_APIS:
            continue
        scope = ".".join(enclosing) or "<module>"
        if api.startswith("hmac."):
            digest = argument(node, 2, "digestmod" if api == "hmac.new" else "digest")
            name = literal(digest)
            factory = qualified_name(digest, node)
            if name is None and factory in PY_CONSTRUCTORS:
                name = factory.rsplit(".", 1)[-1]
            yield node.lineno, api, name, scope, False, False
        else:
            name = literal(argument(node, 0, "name")) if api == "hashlib.new" else api.split(".")[1]
            intent = argument(node, None, "usedforsecurity")
            non_security = isinstance(intent, ast.Constant) and intent.value is False
            yield node.lineno, api, name, scope, non_security, non_security and node in checksums


def finding(file, language, line, api, name, scope, non_security, checksum, seen):
    hmac = api in HMAC_APIS
    use = "authentication_related" if hmac else "non_security_checksum_intent" if checksum else "unknown"
    confidence = "api" if hmac else "declared" if checksum else "unknown"
    rule = HMAC_RULE if hmac else DIGEST_RULE
    names = NODE_DIGESTS if language in {"javascript", "typescript"} else DIGESTS
    digest = names.get(name.lower()) if name and name.isascii() else None
    algorithm = f"HMAC-{digest}" if hmac and digest else digest
    if digest is None:
        reason, severity, readiness = "algorithm_unresolved", "unknown", "unknown"
        explanation = "The qualified call does not name a supported literal algorithm."
        if api == crypto_go_java.GO_HMAC:
            explanation = "The standard HMAC call is proven, but its digest factory is not a proven crypto/sha1.New reference."
        elif api == crypto_c_rust.OPENSSL_DIGEST:
            explanation = "The source matches the OpenSSL initializer, but does not select SHA-256 through EVP_sha256()."
        recommendation = "Resolve algorithm selection before grading this use."
    elif checksum:
        reason, severity, readiness = "declared_checksum_intent", "info", "unknown"
        explanation = "The digest populates a literal checksum field and declares non-security intent; downstream use is unknown."
        recommendation = "Confirm it is only a checksum; use a stronger digest if adversarial integrity matters."
    elif non_security:
        reason, severity, readiness = "declared_non_security", "unknown", "unknown"
        explanation = "usedforsecurity=False declares non-security intent but establishes no downstream purpose."
        recommendation = "Trace the digest consumer before assigning a risk grade."
    elif hmac:
        reason, severity, readiness = "keyed_hmac", "warning" if digest in LEGACY else "info", "review"
        explanation = "The HMAC API indicates keyed, authentication-related use; deployment and keys are unknown."
        recommendation = ("Review replacing the legacy HMAC digest with a supported alternative such as SHA-256."
                          if digest in LEGACY else "Review authentication requirements and key management in context.")
    else:
        reason, severity, readiness = "purpose_unresolved", "unknown", "unknown"
        explanation = "A digest call does not establish a checksum, authentication or other security purpose."
        recommendation = "Trace the digest consumer before assigning a risk grade."
    selector = digest or "unresolved"
    anchor = (rule, file, scope, api, use, non_security, selector)
    seen[anchor] += 1
    stable = json.dumps([*anchor, seen[anchor]], separators=(",", ":"), ensure_ascii=True)
    identity = hashlib.sha256(stable.encode("ascii")).hexdigest()
    return {"rule_id": rule, "finding_id": f"pqtls-crypto/v1:{identity}", "file": file, "line": line,
            "language": language, "api": api, "algorithm": algorithm, "evidence_kind": "source-only",
            "scope": scope, "selector": selector, "non_security_intent": "declared" if non_security else None,
            "use": use, "confidence": confidence, "reason": reason, "explanation": explanation,
            "severity": severity, "readiness": readiness, "recommendation": recommendation}


def inventory(directory, excludes):
    root = Path(directory).resolve(strict=True)
    findings, diagnostics, seen = [], [], Counter()
    java_shadows, java_pending = {}, []
    java_index_complete = True
    files = total = 0
    report = {"schema_version": 1, "findings": findings, "diagnostics": diagnostics}

    def issue(file, reason):
        diagnostics.append({"file": file, "reason": reason})

    def walk_error(exc):
        nonlocal java_index_complete
        java_index_complete = False  # The skipped directory may contain a Java declaration.
        issue(Path(exc.filename).relative_to(root).as_posix(), "walk_error")

    def is_source_dir(path):
        try:
            return stat.S_ISDIR(entry_mode(path))
        except OSError as exc:
            walk_error(exc)
            return False

    for folder, dirs, filenames in os.walk(root, onerror=walk_error):
        dirs[:] = [d for d in sorted(dirs) if d not in excludes and is_source_dir(Path(folder) / d)]
        for filename in sorted(filenames):
            path = Path(folder) / filename
            language = LANGUAGES.get(path.suffix)
            if language is None:
                continue
            relative = path.relative_to(root).as_posix()
            try:
                if not stat.S_ISREG(entry_mode(path)):
                    continue
                if files >= MAX_FILES:
                    issue(relative, "file_count_limit")
                    return report
                files += 1
                remaining = MAX_TOTAL_BYTES - total
                with path.open("rb") as stream:
                    data = stream.read(min(MAX_FILE_BYTES, remaining) + 1)
            except OSError:
                if language == "java":
                    java_index_complete = False
                issue(relative, "read_error")
                continue
            total += len(data)
            if len(data) > remaining:
                issue(relative, "total_bytes_limit")
                return report
            if len(data) > MAX_FILE_BYTES:
                if language == "java":
                    java_index_complete = False
                issue(relative, "file_bytes_limit")
                continue
            namespace_known = language != "java"
            try:
                if language == "python":
                    calls = python_calls(data, path, root)
                elif language == "go":
                    calls = ((*call, False, False)
                             for call in crypto_go_java.go_calls(data.decode("utf-8-sig"), MAX_TOKENS))
                elif language == "java":
                    package, shadows, candidates = crypto_go_java.java_unit(data.decode("utf-8-sig"), MAX_TOKENS)
                    if shadows:
                        java_shadows.setdefault(package, set()).update(shadows)
                    namespace_known = True
                    calls = ((*call, False, False) for call in candidates)
                elif language in {"c", "cpp", "rust"}:
                    calls = ((*call, False, False)
                             for call in crypto_c_rust.calls(data.decode("utf-8-sig"), MAX_TOKENS, language))
                else:
                    calls = ((*call, "<module>", False, False)
                             for call in crypto_js.calls(data.decode("utf-8-sig"), MAX_TOKENS))
                rows = list(calls)  # Do not publish partial positives from a failed parse.
            except UnicodeError:
                issue(relative, "decode_error")
                continue
            except (SyntaxError, tokenize.TokenError, RecursionError, MemoryError, LookupError):
                issue(relative, "parse_error")
                continue
            except ValueError as exc:
                issue(relative, str(exc) if str(exc) in PARSE_DIAGNOSTICS else "parse_error")
                continue
            finally:
                java_index_complete &= namespace_known
            if language == "java":
                if rows:
                    java_pending.append((len(findings), relative, package, rows))
            else:
                findings.extend(finding(relative, language, *call, seen=seen) for call in rows)

    # A peer can declare either root, regardless of filename or scan order.
    # Publish only with a complete scan-local index, preserving traversal order.
    if java_index_complete and java_pending:
        ordered, offset = [], 0
        for index, file, package, rows in java_pending:
            ordered.extend(findings[offset:index])
            offset = index
            shadows = java_shadows.get(package, ())
            ordered.extend(finding(file, "java", *call, seen=seen) for call in rows
                           if crypto_go_java.JAVA_API_ROOTS[call[1]] not in shadows)
        ordered.extend(findings[offset:])
        findings[:] = ordered
    return report
