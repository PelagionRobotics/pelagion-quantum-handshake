"""Opt-in source-only crypto evidence and conservative recognition limits."""
import json
from pathlib import Path
import textwrap

import pytest

from pytest_pqtls.discovery import cbom, crypto_inventory, scan


def put(root, name, text):
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(textwrap.dedent(text).lstrip("\n"), encoding="utf-8")
    return path


def cli(root, capsys, *, extra=(), code=0):
    assert scan.main([str(root), "--no-progress", *extra]) == code
    captured = capsys.readouterr()
    assert captured.err == ""
    return captured.out


def inventory(root, capsys, *, code=0):
    return json.loads(cli(root, capsys, extra=("--crypto-inventory",), code=code))["crypto_inventory"]


def test_python_context_and_default_http_parity(tmp_path, capsys):
    put(tmp_path, "service/app.py", """
        from flask import Flask
        import hashlib as hashes
        from hashlib import sha256 as digest
        import hmac
        app = Flask(__name__)
        @app.get('/health')
        def health():
            return {}
        metadata = {'checksum': hashes.md5(b'checksum-payload', usedforsecurity=False).hexdigest()}
        checksum_only_in_name = hashes.md5(b'bare-flag-payload', usedforsecurity=False)
        mac = hmac.new(b'key-secret', b'data-secret', digestmod='md5')
        generic = digest(b'generic-payload')
        unknown = hashes.new(selected_algorithm)
        auth_unknown = hmac.digest(key, message, chosen_digest)
        def sha256(value):
            return value
        sha256(b'ordinary-local-function')
        # hashes.sha1(b'comment')
        string = "hashes.sha1(b'string')"
        def annotated(value: hashes.sha1(b'annotation')):
            return value
        Alias = Literal[hashes.sha1(b'type expression')]
        raise RuntimeError("scanner must not import this module")
    """)
    baseline = cli(tmp_path, capsys)
    assert "crypto_inventory" not in json.loads(baseline)
    augmented = json.loads(cli(tmp_path, capsys, extra=("--crypto-inventory",)))
    crypto = augmented.pop("crypto_inventory")
    assert json.dumps(augmented, indent=2) + "\n" == baseline
    assert crypto["schema_version"] == 1 and crypto["diagnostics"] == []
    checksum, bare, mac, generic, dynamic, dynamic_mac = crypto["findings"]
    assert (checksum["api"], checksum["algorithm"], checksum["use"], checksum["confidence"],
            checksum["severity"], checksum["readiness"]) == (
        "hashlib.md5", "MD5", "non_security_checksum_intent", "declared", "info", "unknown")
    assert checksum["reason"] == "declared_checksum_intent"
    assert bare["algorithm"] == "MD5" and bare["reason"] == "declared_non_security"
    assert {bare[key] for key in ("use", "confidence", "severity", "readiness")} == {"unknown"}
    assert checksum["non_security_intent"] == bare["non_security_intent"] == "declared"
    assert mac["non_security_intent"] is None
    assert (mac["api"], mac["algorithm"], mac["use"], mac["confidence"], mac["severity"]) == (
        "hmac.new", "HMAC-MD5", "authentication_related", "api", "warning")
    assert (generic["api"], generic["algorithm"], generic["use"], generic["severity"]) == (
        "hashlib.sha256", "SHA-256", "unknown", "unknown")
    assert dynamic["reason"] == dynamic_mac["reason"] == "algorithm_unresolved"
    assert dynamic["algorithm"] is None and dynamic_mac["algorithm"] is None
    assert dynamic["selector"] == dynamic_mac["selector"] == "unresolved"
    assert dynamic_mac["use"] == "authentication_related" and dynamic_mac["readiness"] == "unknown"
    assert [row["line"] for row in crypto["findings"]] == [9, 10, 11, 12, 13, 14]
    assert all(row["evidence_kind"] == "source-only" and row["file"] == "service/app.py"
               and row["explanation"] and row["recommendation"] for row in crypto["findings"])
    assert all(text not in json.dumps(crypto) for text in
               ("checksum-payload", "bare-flag-payload", "key-secret", "data-secret", "generic-payload"))


def test_python_shadowing_and_data_flow_are_not_proven(tmp_path, capsys):
    put(tmp_path, "shadows.py", """
        import hashlib as by_parameter
        import hashlib as by_assignment
        import hashlib as by_attribute
        import hashlib as proven
        from hmac import new as by_reimport
        from other import new as by_reimport
        def f(by_parameter):
            by_parameter.sha256(b'x')
        by_assignment = local_object
        by_assignment.sha256(b'x')
        by_attribute.md5 = local_factory
        by_attribute.md5(b'x')
        by_reimport(k, m, 'md5')
        alias = proven.sha256
        alias(b'x')
        from .hashlib import sha256 as local
        local(b'x')
        proven.sha256(b'x')
    """)
    put(tmp_path, "module_alias.py", """
        import hashlib
        module_alias = hashlib
        module_alias.sha256 = local_factory
        hashlib.sha256(b'x')
    """)
    put(tmp_path, "local/hmac.py", "def new(*args): pass")
    put(tmp_path, "local/app.py", "import hmac\nhmac.new(k, m, 'md5')")
    crypto = inventory(tmp_path, capsys)
    row, = crypto["findings"]
    assert row["file"] == "shadows.py" and row["line"] == 18
    assert row["api"] == "hashlib.sha256"


def test_python_module_member_writes_taint_all_import_aliases(tmp_path, capsys):
    put(tmp_path, "shared.py", """
        import hashlib as first
        import hashlib as second
        from hashlib import sha256 as direct
        first.sha256 = unrelated
        first.sha256(payload)
        second.sha256(payload)
        direct(payload)
        second.sha1(payload)
    """)
    row, = inventory(tmp_path, capsys)["findings"]
    assert (row["api"], row["line"]) == ("hashlib.sha1", 8)


@pytest.mark.parametrize(("suffix", "language", "extra"), [
    (".js", "javascript", "const other = local.createHash('md5');"),
    (".ts", "typescript", "import type { createHash } from 'node:crypto';\ncreateHash('md5');\n"
                           "type It = { createHash: (algorithm: string) => unknown };"),
])
def test_node_named_import_positive_unrelated_and_dynamic(tmp_path, capsys, suffix, language, extra):
    put(tmp_path, "src/app" + suffix, """
        import {createHash as digest, createHmac as mac} from 'node:crypto';
        const plain = digest('sha256');
        const dynamic = digest(algorithm + suffix);
        const auth = mac('sha1', key);
        // digest('md5');
        const example = "digest('md5');";
    """ + extra)
    crypto = inventory(tmp_path, capsys)
    assert crypto["diagnostics"] == []
    plain, unknown, auth = crypto["findings"]
    assert [(row["language"], row["line"]) for row in (plain, unknown, auth)] == [
        (language, 2), (language, 3), (language, 4)]
    assert (plain["api"], plain["algorithm"], plain["use"], plain["severity"]) == (
        "node:crypto.createHash", "SHA-256", "unknown", "unknown")
    assert unknown["algorithm"] is None and unknown["reason"] == "algorithm_unresolved"
    assert (auth["api"], auth["algorithm"], auth["use"], auth["severity"]) == (
        "node:crypto.createHmac", "HMAC-SHA-1", "authentication_related", "warning")


def test_node_unsupported_bindings_and_nested_shadows(tmp_path, capsys):
    put(tmp_path, "shadow.js", """
        import {createHash as digest} from 'node:crypto';
        function f(digest) { return digest('md5'); };
        { const digest = local; digest('sha1'); };
    """)
    put(tmp_path, "unsupported.ts", """
        import {type createHash as typeOnly} from 'node:crypto';
        typeOnly('sha256');
        import {createHash as local} from './crypto';
        local('sha256');
        const indirect = require('node:crypto').createHash;
        indirect('sha256');
    """)
    assert inventory(tmp_path, capsys)["findings"] == []


def test_occurrence_ids_repeat_and_exclude_lines_and_payloads(tmp_path, capsys):
    text = "import hashlib\nhashlib.sha256(b'first')\nhashlib.sha256(b'second')\n"
    path = put(tmp_path, "hashes.py", text)
    first = inventory(tmp_path, capsys)
    assert inventory(tmp_path, capsys) == first
    path.write_text("\n\n" + text.replace("first", "new-payload"), encoding="utf-8")
    shifted = inventory(tmp_path, capsys)["findings"]
    keys = [row["finding_id"] for row in first["findings"]]
    assert len(set(keys)) == 2 and [row["finding_id"] for row in shifted] == keys
    assert [row["rule_id"] for row in shifted] == ["pqtls.crypto.digest"] * 2
    assert [row["line"] for row in shifted] == [4, 5]


@pytest.mark.parametrize(("second_digest", "second_selector"), [("SHA512", "SHA-512"), ("sha256", "SHA-256")])
def test_python_keys_follow_named_scopes_and_scan_annotated_values(tmp_path, capsys, second_digest, second_selector):
    first = ("    def first(self):\n"
             "        tag: hmac.new(key, payload, 'md5') = hmac.new(key, payload, 'sha256')\n")
    second = f"    def second(self):\n        return hmac.new(key, payload, {second_digest!r})\n"
    preamble = "import hmac\nclass Tags:\n"
    path = put(tmp_path, "macs.py", preamble + first + second)

    def keys():
        return [(row["scope"], row["selector"], row["finding_id"]) for row in inventory(tmp_path, capsys)["findings"]]

    before = keys()
    assert [(scope, selector) for scope, selector, _ in before] == [
        ("Tags.first", "SHA-256"), ("Tags.second", second_selector)]
    path.write_text(preamble + second + first, encoding="utf-8")
    assert keys() == before[::-1]


def test_node_top_level_keys_follow_normalized_selectors(tmp_path, capsys):
    imports = "import {createHash} from 'node:crypto';\n"
    path = put(tmp_path, "hashes.ts", imports + "createHash('sha256');\ncreateHash('sha512');")

    def keys():
        return [(row["scope"], row["selector"], row["finding_id"]) for row in inventory(tmp_path, capsys)["findings"]]

    before = keys()
    assert [(scope, selector) for scope, selector, _ in before] == [
        ("<module>", "SHA-256"), ("<module>", "SHA-512")]
    path.write_text(imports + "createHash('SHA512');\ncreateHash('sha256');", encoding="utf-8")
    assert keys() == before[::-1]


def test_excludes_and_symlinks(tmp_path, capsys):
    js = "import {createHash} from 'node:crypto';\ncreateHash('sha256');"
    path = put(tmp_path, "real.js", js)
    excluded = put(tmp_path, "node_modules/inner.js", js)
    put(tmp_path, "vendor/ignored.py", "import hashlib\nhashlib.sha256()")
    (tmp_path / "linked.js").symlink_to(path)
    (tmp_path / "linked-dir").symlink_to(excluded.parent, target_is_directory=True)
    assert [row["file"] for row in inventory(tmp_path, capsys)["findings"]] == ["real.js"]


def test_parse_read_and_lexical_diagnostics_exit_two(tmp_path, capsys, monkeypatch):
    put(tmp_path, "bad.py", "import hashlib\nhashlib.new(")
    put(tmp_path, "bad.ts", "import {createHash} from 'node:crypto';\ncreateHash('sha256';")
    put(tmp_path, "opaque.js", "import {createHash} from 'node:crypto';\nconst x = /createHash('md5')/;")
    locked = put(tmp_path, "locked.js", "unused")
    open_file = Path.open

    def open_checked(path, *args, **kwargs):
        if path == locked:
            raise PermissionError("test-only unreadable source")
        return open_file(path, *args, **kwargs)

    monkeypatch.setattr(Path, "open", open_checked)
    crypto = inventory(tmp_path, capsys, code=2)
    assert crypto["findings"] == []
    assert {row["file"]: row["reason"] for row in crypto["diagnostics"]} == {
        "bad.py": "parse_error", "bad.ts": "unbalanced_js_delimiter",
        "opaque.js": "unsupported_js_token", "locked.js": "read_error",
    }


@pytest.mark.parametrize(("limit", "reason"), [
    ("MAX_FILE_BYTES", "file_bytes_limit"), ("MAX_TOTAL_BYTES", "total_bytes_limit"),
    ("MAX_FILES", "file_count_limit"), ("MAX_TOKENS", "token_limit"),
])
def test_explicit_bounds_exit_two(tmp_path, capsys, monkeypatch, limit, reason):
    for filename in ("one.js", "two.js"):
        put(tmp_path, filename, "import {createHash} from 'node:crypto';\ncreateHash('sha256');")
    monkeypatch.setattr(crypto_inventory, limit, 1)
    crypto = inventory(tmp_path, capsys, code=2)
    assert reason in {row["reason"] for row in crypto["diagnostics"]}
    assert len(crypto["findings"]) == (1 if limit == "MAX_FILES" else 0)


def test_template_payload_does_not_emit_calls_or_partial_results(tmp_path, capsys):
    put(tmp_path, "template.js", """
        import {createHash} from 'node:crypto';
        createHash('sha256');
        const text = `; createHash("md5");`;
    """)
    crypto = inventory(tmp_path, capsys, code=2)
    assert crypto["findings"] == []
    assert crypto["diagnostics"] == [{"file": "template.js", "reason": "unsupported_js_token"}]


def test_nested_delimiters_over_token_budget_do_not_emit_partial_results(tmp_path, capsys, monkeypatch):
    put(tmp_path, "nested.ts", """
        import {createHash} from 'node:crypto';
        createHash('sha256');
        const nested = [[[[[]]]]];
    """)
    assert len(inventory(tmp_path, capsys)["findings"]) == 1
    monkeypatch.setattr(crypto_inventory, "MAX_TOKENS", 16)
    crypto = inventory(tmp_path, capsys, code=2)
    assert crypto["findings"] == []
    assert crypto["diagnostics"] == [{"file": "nested.ts", "reason": "token_limit"}]


def test_crypto_inventory_rejects_sarif_instead_of_dropping_evidence(tmp_path, capsys):
    with pytest.raises(SystemExit) as exc:
        scan.main([str(tmp_path), "--crypto-inventory", "--format", "sarif"])
    assert exc.value.code == 2
    captured = capsys.readouterr()
    assert captured.out == "" and "--crypto-inventory requires JSON" in captured.err


def test_go_stdlib_bindings_and_unknown_factory(tmp_path, capsys):
    put(tmp_path, "uses.go", """
        package uses
        import (
            sha "crypto/sha256"
            "crypto/hmac"
            legacy "crypto/sha1"
            other "example.test/sha256"
        )
        func sum(payload []byte) [32]byte {
            // sha.Sum256(payload)
            _ = `sha.Sum256(fake); hmac.New(legacy.New, fake)`
            _ = holder.sha.Sum256(payload)
            _ = other.Sum256(payload)
            return sha.Sum256([]byte("private-payload"))
        }
        func tag() {
            hmac.New(legacy.New, []byte("secret-key"))
            hmac.New(configuredFactory, key)
            hmac.New(other.New, key)
            /* hmac.New(legacy.New, fake) */
        }
    """)
    crypto = inventory(tmp_path, capsys)
    assert crypto["diagnostics"] == []
    digest, mac, configured, other = crypto["findings"]
    assert [(row["language"], row["file"], row["line"], row["scope"]) for row in crypto["findings"]] == [
        ("go", "uses.go", 13, "sum"), ("go", "uses.go", 16, "tag"),
        ("go", "uses.go", 17, "tag"), ("go", "uses.go", 18, "tag"),
    ]
    assert (digest["api"], digest["algorithm"], digest["selector"], digest["reason"]) == (
        "crypto/sha256.Sum256", "SHA-256", "SHA-256", "purpose_unresolved")
    assert {digest[key] for key in ("use", "severity", "readiness", "confidence")} == {"unknown"}
    assert (mac["api"], mac["algorithm"], mac["selector"], mac["use"], mac["severity"], mac["reason"]) == (
        "crypto/hmac.New", "HMAC-SHA-1", "SHA-1", "authentication_related", "warning", "keyed_hmac")
    assert (mac["confidence"], mac["readiness"], mac["non_security_intent"]) == ("api", "review", None)
    assert "deployment and keys are unknown" in mac["explanation"]
    for row in (configured, other):
        assert row["algorithm"] is None and row["reason"] == "algorithm_unresolved"
        assert (row["api"], row["selector"], row["severity"], row["readiness"]) == (
            "crypto/hmac.New", "unresolved", "unknown", "unknown")
        assert "digest factory is not a proven" in row["explanation"]
    assert all(row["evidence_kind"] == "source-only" and row["explanation"] and row["recommendation"]
               for row in crypto["findings"])
    assert all(text not in json.dumps(crypto) for text in ("secret-key", "private-payload"))


def test_go_does_not_use_shadowed_dot_or_blank_imports(tmp_path, capsys):
    put(tmp_path, "shadows.go", """
        package uses
        import sha "crypto/sha256"
        import legacy "crypto/sha1"
        import "crypto/hmac"
        func sample(sha Local, legacy Local) {
            sha.Sum256(payload)
            hmac.New(legacy.New, key)
        }
        func missedByFileWideSuppression() [32]byte { return sha.Sum256(payload) }
    """)
    put(tmp_path, "locals.go", """
        package uses
        import mac "crypto/hmac"
        import "crypto/sha1"
        var standard = mac.New(sha1.New, key)
        func sample() {
            mac := localPackageLikeObject
            mac.New(sha1.New, key)
        }
    """)
    put(tmp_path, "other.go", """
        package uses
        import (
            . "crypto/sha256"
            _ "crypto/hmac"
        )
        func sample() {
            Sum256(payload)
            hmac.New(factory, key)
        }
    """)
    crypto = inventory(tmp_path, capsys)
    assert crypto["diagnostics"] == []
    mac, = crypto["findings"]
    assert (mac["file"], mac["api"], mac["selector"], mac["line"]) == (
        "shadows.go", "crypto/hmac.New", "unresolved", 7)


def test_java_factories_and_mixed_spring_default_parity(tmp_path, capsys):
    put(tmp_path, "Checks.java", r'''
        import org.springframework.web.bind.annotation.GetMapping;
        class Checks {
            @GetMapping("/java")
            Object inspect() throws java.security.NoSuchAlgorithmException {
                // java.security.MessageDigest.getInstance("SHA-256");
                String text = "java.security.MessageDigest.getInstance(\"SHA-256\")";
                char quote = '"';
                String block = """
                    javax.crypto.Mac.getInstance("HmacSHA1");
                    """;
                holder.java.security.MessageDigest.getInstance("SHA-256");
                MessageDigest.getInstance("SHA-256");
                java.security.MessageDigest.getInstance("SHA-256", provider);
                javax.crypto.Mac.getInstance("AESCMAC");
                javax.crypto.Mac.getInstance(configured);
                java.security.MessageDigest.getInstance("SHA-256");
                java.security.MessageDigest.getInstance(configured);
                return javax.crypto.Mac.getInstance("HmacSHA1");
                /* javax.crypto.Mac.getInstance("HmacSHA1"); */
            }
        }
    ''')
    put(tmp_path, "Other.kt", """
        import org.springframework.web.bind.annotation.GetMapping
        class Other {
            @GetMapping("/kotlin")
            fun route() = "ok"
        }
    """)
    baseline = cli(tmp_path, capsys)
    report = json.loads(cli(tmp_path, capsys, extra=("--crypto-inventory",)))
    crypto = report.pop("crypto_inventory")
    assert json.dumps(report, indent=2) + "\n" == baseline
    assert {(item["file"], item["path_fragment"]) for item in report["findings"]} == {
        ("Checks.java", "/java"), ("Other.kt", "/kotlin")}
    assert crypto["diagnostics"] == []
    digest, dynamic, mac = crypto["findings"]
    assert [(row["language"], row["line"], row["scope"]) for row in crypto["findings"]] == [
        ("java", 16, "Checks.inspect()"), ("java", 17, "Checks.inspect()"), ("java", 18, "Checks.inspect()")]
    assert (digest["api"], digest["algorithm"], digest["use"], digest["severity"]) == (
        "java.security.MessageDigest.getInstance", "SHA-256", "unknown", "unknown")
    assert digest["reason"] == "purpose_unresolved"
    assert "does not establish a checksum" in digest["explanation"]
    assert dynamic["api"] == digest["api"] and dynamic["reason"] == "algorithm_unresolved"
    assert dynamic["selector"] == "unresolved" and dynamic["algorithm"] is None
    assert (mac["api"], mac["algorithm"], mac["use"], mac["severity"]) == (
        "javax.crypto.Mac.getInstance", "HMAC-SHA-1", "authentication_related", "warning")
    assert "deployment and keys are unknown" in mac["explanation"]


def test_java_shadowed_root_and_unicode_escape_are_not_proven(tmp_path, capsys):
    put(tmp_path, "Shadow.java", """
        class Shadow {
            Object java;
            Object test() { return java.security.MessageDigest.getInstance("SHA-256"); }
        }
    """)
    put(tmp_path, "Escaped.java", r'''
        class Escaped {
            Object real = java.security.MessageDigest.getInstance("SHA-256");
            // \u000a Object hidden = javax.crypto.Mac.getInstance("HmacSHA1");
        }
    ''')
    crypto = inventory(tmp_path, capsys, code=2)
    assert crypto == {"schema_version": 1, "findings": [],
                      "diagnostics": [{"file": "Escaped.java", "reason": "unsupported_java_unicode_escape"}]}


def test_java_unknown_inherited_and_imported_roots_are_not_proven(tmp_path, capsys):
    put(tmp_path, "Derived.java", """
        class Derived extends Parent {
            Object digest() { return java.security.MessageDigest.getInstance("SHA-256"); }
        }
    """)
    put(tmp_path, "Imported.java", """
        import static demo.Parent.*;
        class Imported {
            Object mac() { return javax.crypto.Mac.getInstance("HmacSHA1"); }
        }
    """)
    put(tmp_path, "ModuleImported.java", """
        import module demo.parent;
        class ModuleImported {
            Object mac() { return javax.crypto.Mac.getInstance("HmacSHA1"); }
        }
    """)
    put(tmp_path, "Enclosing.java", """
        class Enclosing {
            Object opaque = new Parent() {
                Object digest() { return java.security.MessageDigest.getInstance("SHA-256"); }
            };
            Object digest() { return java.security.MessageDigest.getInstance("SHA-256"); }
        }
    """)
    crypto = inventory(tmp_path, capsys)
    assert crypto["diagnostics"] == []
    row, = crypto["findings"]
    assert (row["file"], row["line"], row["scope"]) == ("Enclosing.java", 5, "Enclosing.digest()")


def test_java_package_peer_shadows_both_roots_without_exporting_assets(tmp_path, capsys):
    source = """
        package %s;
        class Use {
            Object digest = java.security.MessageDigest.getInstance("SHA-256");
            Object mac = javax.crypto.Mac.getInstance("HmacSHA1");
        }
    """
    put(tmp_path, "before/Use.java", source % "sample.shadowed")
    put(tmp_path, "later/Helpers.java", """
        package sample.shadowed;
        class Helpers {}
        class java {
            static class security {
                static class MessageDigest {
                    static Object getInstance(String ignored) { return null; }
                }
            }
        }
        class javax {
            static class crypto {
                static class Mac {
                    static Object getInstance(String ignored) { return null; }
                }
            }
        }
    """)
    put(tmp_path, "clean/Use.java", source % "sample.clean")
    put(tmp_path, "clean/Decoys.java", '''
        package sample.clean;
        /* class javax {} */
        class Decoys {
            static class java {}
            String text = "class javax {}";
        }
    ''')
    raw = cli(tmp_path, capsys, extra=("--crypto-inventory",))
    crypto = json.loads(raw)["crypto_inventory"]
    assert crypto["diagnostics"] == []
    assert [(row["file"], row["line"], row["algorithm"]) for row in crypto["findings"]] == [
        ("clean/Use.java", 3, "SHA-256"), ("clean/Use.java", 4, "HMAC-SHA-1"),
    ]
    saved = tmp_path / "report.json"
    saved.write_text(raw, encoding="utf-8")
    assert cbom.main([str(saved)]) == 0
    assets = json.loads(capsys.readouterr().out)["components"]
    assert [asset["name"] for asset in assets] == ["SHA-256", "HMAC-SHA-1"]
    for i, asset in enumerate(assets):
        props = {prop["name"]: prop["value"] for prop in asset["properties"]}
        assert props["pqtls:source:file"] == "clean/Use.java"
        assert props["pqtls:evidence:report-pointer"] == f"/crypto_inventory/findings/{i}"


@pytest.mark.parametrize(("limit", "reason"), [
    ("MAX_TOKENS", "token_limit"),
    ("MAX_FILE_BYTES", "file_bytes_limit"),
    ("MAX_TOTAL_BYTES", "total_bytes_limit"),
    ("MAX_FILES", "file_count_limit"),
])
def test_java_incomplete_package_index_keeps_other_languages(tmp_path, capsys, monkeypatch, limit, reason):
    go = put(tmp_path, "A.go", 'package sample\nimport "crypto/sha256"\nvar sum = sha256.Sum256(data)\n')
    java = put(tmp_path, "Use.java", 'package sample; class Use { Object x = java.security.MessageDigest.getInstance("SHA-256"); }\n')
    put(tmp_path, "Z.java", "package sample; " + ";" * 200 + " class java {}")
    monkeypatch.setattr(crypto_inventory, limit, {
        "MAX_TOKENS": 40, "MAX_FILE_BYTES": 128, "MAX_TOTAL_BYTES": go.stat().st_size + java.stat().st_size,
        "MAX_FILES": 2,
    }[limit])
    crypto = inventory(tmp_path, capsys, code=2)
    assert crypto["diagnostics"] == [{"file": "Z.java", "reason": reason}]
    assert [(row["file"], row["algorithm"]) for row in crypto["findings"]] == [("A.go", "SHA-256")]


@pytest.mark.parametrize(("filename", "before", "after", "scopes"), [
    ("use.go",
     'package uses\nimport a "crypto/sha256"\nfunc first() { a.Sum256(payload) }\n'
     'func second() { a.Sum256(payload) }\n',
     '\npackage uses\nimport renamed "crypto/sha256"\nfunc second() { renamed.Sum256(payload) }\n'
     'func first() { renamed.Sum256(payload) }\n', ["first", "second"]),
    ("Use.java",
     'class Use {\nObject first() { return java.security.MessageDigest.getInstance("SHA-256"); }\n'
     'Object second() { return java.security.MessageDigest.getInstance("SHA-256"); }\n}',
     '\nclass Use {\nObject second() { return java.security.MessageDigest.getInstance("SHA-256"); }\n'
     'Object first() { return java.security.MessageDigest.getInstance("SHA-256"); }\n}', ["Use.first()", "Use.second()"]),
])
def test_go_and_java_ids_follow_named_scopes(tmp_path, capsys, filename, before, after, scopes):
    path = put(tmp_path, filename, before)
    original = inventory(tmp_path, capsys)["findings"]
    path.write_text(after, encoding="utf-8")
    shifted = inventory(tmp_path, capsys)["findings"]
    assert [row["scope"] for row in original] == scopes
    assert [row["scope"] for row in shifted] == scopes[::-1]
    assert [row["finding_id"] for row in shifted] == [row["finding_id"] for row in original][::-1]
    assert len({row["finding_id"] for row in shifted}) == 2
    assert {row["line"] for row in original} != {row["line"] for row in shifted}


@pytest.mark.parametrize(("filename", "unit", "call", "scopes"), [
    ("methods.go",
     'package uses\nimport "crypto/sha256"\ntype First struct{}\ntype Second struct{}\n'
     'func (r *First) digest() { %s }\nfunc (Second) digest() { %s }\n',
     "_ = sha256.Sum256(payload)", ("First.digest", "Second.digest")),
    ("maps.go",
     'package uses\nimport "crypto/sha256"\n'
     'func first() map[string][]byte { %s; return nil }\nfunc second() map[string][]byte { %s; return nil }\n',
     "_ = sha256.Sum256(payload)", ("first", "second")),
    ("Methods.java",
     "class Methods {\nvoid first() throws Exception { %s }\nvoid second() throws Exception { %s }\n}",
     'java.security.MessageDigest.getInstance("SHA-256");', ("Methods.first()", "Methods.second()")),
    pytest.param(
        "Use.java",
        "class Use {\nvoid Helper() { %s }\nstatic class Helper { { %s } }\n}",
        'try { java.security.MessageDigest.getInstance("SHA-256"); } '
        'catch (java.security.NoSuchAlgorithmException e) { throw new AssertionError(e); }',
        ("Use.Helper()", "Use.Helper"),
        id="java-no-arg-method-vs-nested-type",
    ),
])
def test_go_and_java_ids_change_when_call_moves_to_another_scope(tmp_path, capsys, filename, unit, call, scopes):
    path = put(tmp_path, filename, unit % (call, ""))
    before, = inventory(tmp_path, capsys)["findings"]
    path.write_text(unit % ("", call), encoding="utf-8")
    after, = inventory(tmp_path, capsys)["findings"]
    assert (before["scope"], after["scope"]) == scopes
    assert before["finding_id"] != after["finding_id"]


def test_go_only_proven_package_initializers_get_module_ids(tmp_path, capsys):
    put(tmp_path, "uses.go", """
        package uses
        import "crypto/sha256"
        var (
            global = sha256.Sum256(payload)
            closure = func() [32]byte { return sha256.Sum256(payload) }
        )
        func unsupported() chan [32]byte {
            _ = sha256.Sum256(payload)
            return nil
        }
    """)
    row, = inventory(tmp_path, capsys)["findings"]
    assert (row["line"], row["scope"], row["algorithm"]) == (4, "<module>", "SHA-256")


def test_go_sole_call_in_repeated_init_is_not_identity_evidence(tmp_path, capsys):
    preamble = 'package uses\nimport "crypto/sha256"\n'
    init = "func init() { %s }\n"
    call = "_ = sha256.Sum256(nil)"
    path = put(tmp_path, "uses.go", preamble + init % call + init % "")
    assert inventory(tmp_path, capsys)["findings"] == []
    path.write_text(preamble + init % "" + init % call, encoding="utf-8")
    assert inventory(tmp_path, capsys)["findings"] == []
    path.write_text(preamble + init % call, encoding="utf-8")
    row, = inventory(tmp_path, capsys)["findings"]
    assert (row["scope"], row["algorithm"]) == ("init", "SHA-256")


def test_java_same_arity_overload_ids_follow_parameter_types(tmp_path, capsys):
    call = 'java.security.MessageDigest.getInstance("SHA-256");'
    integer = "void tag(final int number) throws Exception { %s }\n"
    string = "void tag(String text) throws Exception { %s }\n"
    unsupported = "void tag(java.util.List<String> values) throws Exception { %s }\n" % call
    path = put(tmp_path, "Use.java", "class Use {\n" + integer % call + string % call + unsupported + "}")

    def keys():
        return [(row["scope"], row["finding_id"]) for row in inventory(tmp_path, capsys)["findings"]]

    original = keys()
    assert [scope for scope, _ in original] == ["Use.tag(int)", "Use.tag(String)"]
    assert original[0][1] != original[1][1]
    path.write_text("\nclass Use {\n" + string.replace("text", "renamed") % call
                    + integer.replace("number", "value") % call + unsupported + "}", encoding="utf-8")
    assert keys() == original[::-1]
    path.write_text("class Use {\n" + integer % call + string % "" + "}", encoding="utf-8")
    assert keys() == original[:1]
    path.write_text("class Use {\n" + integer % "" + string % call + "}", encoding="utf-8")
    assert keys() == original[1:]


@pytest.mark.parametrize(("first", "second", "scope"), [
    ("Use(int value)", "void Use(int number)", "Use.Use(int)"),
    # The first T names a nested class; the second is a method type parameter.
    ("void tag(T value)", "<T> void tag(T item)", "Use.tag(T)"),
])
def test_java_sole_call_in_colliding_member_is_not_identity_evidence(tmp_path, capsys, first, second, scope):
    preamble = "class Use {\nstatic class T {}\n"
    first_body = first + " throws Exception { %s }\n"
    second_body = second + " throws Exception { %s }\n"
    call = 'java.security.MessageDigest.getInstance("SHA-256");'
    path = put(tmp_path, "Use.java", preamble + first_body % call + second_body % "" + "}")
    assert inventory(tmp_path, capsys)["findings"] == []
    path.write_text(preamble + first_body % "" + second_body % call + "}", encoding="utf-8")
    assert inventory(tmp_path, capsys)["findings"] == []
    path.write_text(preamble + first_body % call + "}", encoding="utf-8")
    row, = inventory(tmp_path, capsys)["findings"]
    assert (row["scope"], row["algorithm"]) == (scope, "SHA-256")


@pytest.mark.parametrize(("filename", "prefix", "suffix"), [
    ("use.go", 'package uses\nimport "crypto/sha256"\nvar digest = sha256.Sum256(payload)\nvar depth = ', ""),
    ("Use.java", 'class Use { Object digest = java.security.MessageDigest.getInstance("SHA-256");\nObject depth = ', ";}"),
])
def test_go_and_java_limits_do_not_publish_partial_evidence(tmp_path, capsys, monkeypatch, filename, prefix, suffix):
    put(tmp_path, filename, prefix + "(" * 60 + "value" + ")" * 60 + suffix)
    assert len(inventory(tmp_path, capsys)["findings"]) == 1
    monkeypatch.setattr(crypto_inventory, "MAX_TOKENS", 40)
    crypto = inventory(tmp_path, capsys, code=2)
    assert crypto["findings"] == []
    assert crypto["diagnostics"] == [{"file": filename, "reason": "token_limit"}]


def test_java_scope_limit_discards_earlier_evidence(tmp_path, capsys, monkeypatch):
    put(tmp_path, "Nested.java", """
        class Outer {
            Object early = java.security.MessageDigest.getInstance("SHA-256");
            class Inner { class Deep {} }
        }
    """)
    assert len(inventory(tmp_path, capsys)["findings"]) == 1
    monkeypatch.setattr(crypto_inventory.crypto_go_java, "MAX_SCOPE_DEPTH", 2)
    assert inventory(tmp_path, capsys, code=2) == {
        "schema_version": 1, "findings": [],
        "diagnostics": [{"file": "Nested.java", "reason": "crypto_scope_limit"}],
    }


def test_go_and_java_saved_cbom_links_and_fixed_go_algorithm(tmp_path, capsys):
    put(tmp_path, "use.go", """
        package uses
        import ("crypto/sha256"; "crypto/sha1"; "crypto/hmac")
        var digest = sha256.Sum256(payload)
        var mac = hmac.New(sha1.New, key)
        var dynamic = hmac.New(factory, key)
    """)
    put(tmp_path, "Use.java", """
        class Use {
            Object digest = java.security.MessageDigest.getInstance("SHA-256");
            Object mac = javax.crypto.Mac.getInstance("HmacSHA1");
            Object dynamic = java.security.MessageDigest.getInstance(configured);
        }
    """)
    raw = cli(tmp_path, capsys, extra=("--crypto-inventory",))
    report = json.loads(raw)
    saved = tmp_path / "report.json"
    saved.write_text(raw, encoding="utf-8")
    assert cbom.main([str(saved)]) == 0
    bom = json.loads(capsys.readouterr().out)
    findings = report["crypto_inventory"]["findings"]
    assets = {}
    for asset in bom["components"]:
        props = {item["name"]: item["value"] for item in asset["properties"]}
        assert props["pqtls:evidence:kind"] == "source-only"
        index = int(props["pqtls:evidence:report-pointer"].removeprefix("/crypto_inventory/findings/"))
        row = findings[index]
        api = props["pqtls:source:api"]
        assert (api, asset["name"], props["pqtls:source:file"],
                props["pqtls:source:finding-id"], props["pqtls:source:line"]) == (
            row["api"], row["algorithm"], row["file"], row["finding_id"], str(row["line"]))
        assets[api] = asset
    assert len(bom["components"]) == 4
    assert {api: asset["name"] for api, asset in assets.items()} == {
        "crypto/sha256.Sum256": "SHA-256", "crypto/hmac.New": "HMAC-SHA-1",
        "java.security.MessageDigest.getInstance": "SHA-256", "javax.crypto.Mac.getInstance": "HMAC-SHA-1",
    }
    assert cbom.to_cbom(report) == bom

    def unresolved_pointers(bom):
        return {json.loads(prop["value"])["reportPointer"] for prop in bom["metadata"]["properties"]
                if prop["name"] == "pqtls:evidence:unresolved"}

    dynamic = {f"/crypto_inventory/findings/{i}" for i, row in enumerate(findings)
               if row["reason"] == "algorithm_unresolved"}
    assert len(dynamic) == 2 and unresolved_pointers(bom) == dynamic
    index = next(i for i, row in enumerate(findings) if row["api"] == "crypto/sha256.Sum256")
    # The selector and algorithm agree with each other, but not with the fixed API.
    findings[index].update(selector="SHA-512", algorithm="SHA-512")
    saved.write_text(json.dumps(report), encoding="utf-8")
    assert cbom.main([str(saved)]) == 0
    forged = json.loads(capsys.readouterr().out)
    assert forged["components"] == [asset for api, asset in assets.items() if api != "crypto/sha256.Sum256"]
    assert unresolved_pointers(forged) == dynamic | {f"/crypto_inventory/findings/{index}"}


C_EVP = 'EVP_DigestInit_ex(ctx, EVP_sha256(), 0)'
CPP_EVP = '::EVP_DigestInit_ex(ctx, ::EVP_sha256(), nullptr)'
RUST_SHA = '<Sha256 as Digest>::digest(data)'
EVP_HEADER = '#include <openssl/evp.h>\n'
RUST_IMPORTS = 'use ::sha2::Digest;\nuse ::sha2::Sha256;\n\n'
T12_FIXTURES = [
    ("managed.c", EVP_HEADER + 'int init_digest(EVP_MD_CTX *ctx) {\n    return ' + C_EVP + ';\n}\n',
     "c", 3, "init_digest", "openssl.EVP_DigestInit_ex"),
    ("managed.cpp", EVP_HEADER + 'int init_digest(EVP_MD_CTX *ctx) {\n    return ' + CPP_EVP + ';\n}\n',
     "cpp", 3, "init_digest", "openssl.EVP_DigestInit_ex"),
    ("managed.rs", RUST_IMPORTS + 'fn sum_payload(data: &[u8]) {\n    let _ = ' + RUST_SHA + ';\n}\n',
     "rust", 5, "sum_payload", "sha2::Sha256::digest"),
]


def test_t12_sha256_matches_shared_grading_and_preserves_spring(tmp_path, capsys):
    for file, text, *_ in T12_FIXTURES:
        put(tmp_path, file, text)
    put(tmp_path, "managed.go", """
        package main
        import "crypto/sha256"

        func sumPayload(data []byte) [32]byte {
            return sha256.Sum256(data)
        }
    """)
    put(tmp_path, "managed.py", """
        import hashlib

        def sum_payload(data):
            return hashlib.sha256(data).digest()
    """)
    put(tmp_path, "Checks.java", """
        import org.springframework.web.bind.annotation.GetMapping;
        class Checks {
            @GetMapping("/java")
            Object route() { return null; }
        }
    """)
    put(tmp_path, "Other.kt", """
        import org.springframework.web.bind.annotation.GetMapping
        class Other {
            @GetMapping("/kotlin")
            fun route() = "ok"
        }
    """)
    baseline = cli(tmp_path, capsys)
    report = json.loads(cli(tmp_path, capsys, extra=("--crypto-inventory",)))
    crypto = report.pop("crypto_inventory")
    assert json.dumps(report, indent=2) + "\n" == baseline
    assert {(row["file"], row["path_fragment"]) for row in report["findings"]} == {
        ("Checks.java", "/java"), ("Other.kt", "/kotlin"),
    }
    assert crypto["diagnostics"] == []
    assert len(crypto["findings"]) == 5
    assert {row["file"]: (row["language"], row["line"], row["scope"], row["api"]) for row in crypto["findings"]} == {
        **{file: (language, line, scope, api) for file, _, language, line, scope, api in T12_FIXTURES},
        "managed.go": ("go", 5, "sumPayload", "crypto/sha256.Sum256"),
        "managed.py": ("python", 4, "sum_payload", "hashlib.sha256"),
    }
    for row in crypto["findings"]:
        assert (row["rule_id"], row["evidence_kind"], row["algorithm"], row["selector"], row["reason"]) == (
            "pqtls.crypto.digest", "source-only", "SHA-256", "SHA-256", "purpose_unresolved")
        assert {row[key] for key in ("use", "severity", "readiness", "confidence")} == {"unknown"}
        assert row["non_security_intent"] is None
        assert "does not establish a checksum" in row["explanation"]
        assert "Trace the digest consumer" in row["recommendation"]


@pytest.mark.parametrize(("file", "text"), [
    ("fake_header.c", T12_FIXTURES[0][1].replace(EVP_HEADER, "/* #include <openssl/evp.h> */\n")),
    ("local.c", EVP_HEADER + """
        int init_digest(EVP_MD_CTX *ctx) {
            int (*EVP_DigestInit_ex)(EVP_MD_CTX *, const EVP_MD *, ENGINE *) = 0;
            return EVP_DigestInit_ex(ctx, EVP_sha256(), 0);
        }
    """),
    ("indirect.c", EVP_HEADER + """
        int init_digest(EVP_MD_CTX *ctx) {
            int (*init)(EVP_MD_CTX *, const EVP_MD *, ENGINE *) = EVP_DigestInit_ex;
            return init(ctx, EVP_sha256(), 0);
        }
    """),
    ("local.cpp", T12_FIXTURES[1][1].replace("::EVP_DigestInit_ex", "local::EVP_DigestInit_ex")),
    ("conditional.cpp", "#if FEATURE\n" + T12_FIXTURES[1][1] + "#endif\n"),
    ("local.rs", T12_FIXTURES[2][1].replace("::sha2::", "crate::sha2::")),
    ("generic.rs", RUST_IMPORTS + 'fn sum_payload<D: Digest>(data: &[u8]) { let _ = D::digest(data); }\n'),
    ("shadow.rs", T12_FIXTURES[2][1].replace("    let _", "    use local::Sha256;\n    let _")),
    ("macro.rs", T12_FIXTURES[2][1].replace(RUST_SHA, f"wrap!({RUST_SHA})")),
])
def test_t12_lookalikes_and_blind_spots(tmp_path, capsys, file, text):
    put(tmp_path, file, text)
    crypto = inventory(tmp_path, capsys)
    assert crypto["findings"] == crypto["diagnostics"] == []


@pytest.mark.parametrize(("slot", "decoy"), [
    (0, '/* EVP_DigestInit_ex(fake, EVP_sha256(), 0); */\n'
        'const char *s = "EVP_DigestInit_ex(fake, EVP_sha256(), 0);";\n'),
    (1, 'const char *s = R"tag(EVP_DigestInit_ex(fake, EVP_sha256(), 0); " and #define)tag";\n'),
    (2, '/* outer /* inner */ <Sha256 as Digest>::digest(fake); */\n'
        'let _s = r##"<Sha256 as Digest>::digest(fake); #!"##;\n'),
])
def test_t12_comments_and_literals_do_not_supply_bindings(tmp_path, capsys, slot, decoy):
    file, text, _, line, scope, _ = T12_FIXTURES[slot]
    lines = text.splitlines(keepends=True)
    lines.insert(line - 1, decoy)
    put(tmp_path, file, "".join(lines))
    crypto = inventory(tmp_path, capsys)
    assert crypto["diagnostics"] == []
    row, = crypto["findings"]
    assert (row["scope"], row["line"], row["algorithm"]) == (scope, line + decoy.count("\n"), "SHA-256")


def test_t12_rust_local_glob_import_does_not_export_a_sha256_asset(tmp_path, capsys):
    put(tmp_path, "lib.rs", """
        mod candidate;
        mod lookalikes {
            pub struct Sha256;
            pub trait Digest { fn digest(data: &[u8]) -> u8; }
            impl Digest for Sha256 {
                fn digest(_data: &[u8]) -> u8 { 7 }
            }
        }
    """)
    source = T12_FIXTURES[2][1].replace("    let _ =", "    use crate::lookalikes::*;\n    let _ =")
    put(tmp_path, "candidate.rs", source)
    report = json.loads(cli(tmp_path, capsys, extra=("--crypto-inventory",)))
    assert report["crypto_inventory"] == {"schema_version": 1, "findings": [], "diagnostics": []}
    assert cbom.to_cbom(report)["components"] == []


def test_t12_rust_bare_cr_in_line_comment_does_not_export_a_sha256_asset(tmp_path, capsys):
    source = T12_FIXTURES[2][1].replace("    let _ =", "    // still a comment\r    let _ =")
    (tmp_path / "comment.rs").write_bytes(source.encode("utf-8"))
    report = json.loads(cli(tmp_path, capsys, extra=("--crypto-inventory",), code=2))
    assert report["crypto_inventory"] == {
        "schema_version": 1, "findings": [],
        "diagnostics": [{"file": "comment.rs", "reason": "unsupported_crypto_token"}],
    }
    assert cbom.to_cbom(report)["components"] == []


def test_t12_rust_lf_and_crlf_end_line_comments_equivalently(tmp_path, capsys):
    file, text, _, line, scope, _ = T12_FIXTURES[2]
    source = text.replace("    let _ =", "    // preceding comment\n    let _ =").encode("utf-8")
    path = tmp_path / file
    path.write_bytes(source)
    lf = inventory(tmp_path, capsys)
    row, = lf["findings"]
    assert (row["scope"], row["line"], row["algorithm"]) == (scope, line + 1, "SHA-256")
    path.write_bytes(source.replace(b"\n", b"\r\n"))
    assert inventory(tmp_path, capsys) == lf


@pytest.mark.parametrize(("file", "text", "language", "line", "scope", "api"), T12_FIXTURES)
def test_t12_ids_follow_named_functions_and_limits_are_atomic(
    tmp_path, capsys, monkeypatch, file, text, language, line, scope, api,
):
    path = put(tmp_path, file, text)
    original, = inventory(tmp_path, capsys)["findings"]
    path.write_text("\n" + text, encoding="utf-8")
    shifted, = inventory(tmp_path, capsys)["findings"]
    assert (shifted["line"], shifted["finding_id"]) == (line + 1, original["finding_id"])
    lines = text.splitlines(keepends=True)
    prefix, active = "".join(lines[:line - 2]), "".join(lines[line - 2:])
    no_call = [] if language == "rust" else ["    return 0;\n"]
    inactive = "".join(lines[line - 2:line - 1] + no_call + lines[line:])
    neighbor = "other_function"
    path.write_text(prefix + active + inactive.replace(scope, neighbor), encoding="utf-8")
    before, = inventory(tmp_path, capsys)["findings"]
    path.write_text(prefix + inactive + active.replace(scope, neighbor), encoding="utf-8")
    after, = inventory(tmp_path, capsys)["findings"]
    assert (before["finding_id"], after["scope"], after["api"]) == (original["finding_id"], neighbor, api)
    assert after["finding_id"] != before["finding_id"]

    noise = "fn noise() { let _ = " if language == "rust" else "int noise(void) { return "
    path.write_text(text + noise + "(" * 100 + "0" + ")" * 100 + "; }\n", encoding="utf-8")
    assert len(inventory(tmp_path, capsys)["findings"]) == 1
    monkeypatch.setattr(crypto_inventory, "MAX_TOKENS", 80)
    crypto = inventory(tmp_path, capsys, code=2)
    assert crypto["findings"] == []
    assert crypto["diagnostics"] == [{"file": file, "reason": "token_limit"}]


def test_t12_cpp_overload_ambiguity_follows_declarations_not_calls(tmp_path, capsys):
    first = 'int digest(EVP_MD_CTX *ctx) { %s }\n'
    second = 'int digest(EVP_MD_CTX *ctx, int mode) { %s }\n'
    call = "return " + CPP_EVP + ";"
    path = put(tmp_path, "overload.cpp", EVP_HEADER + first % call + second % "return 0;")
    assert inventory(tmp_path, capsys)["findings"] == []
    path.write_text(EVP_HEADER + first % "return 0;" + second % call, encoding="utf-8")
    assert inventory(tmp_path, capsys)["findings"] == []


def test_t12_spliced_c_source_cannot_produce_partial_evidence(tmp_path, capsys):
    source = T12_FIXTURES[0][1] + "// continued comment \\" + "\n"
    put(tmp_path, "spliced.c", source)
    crypto = inventory(tmp_path, capsys, code=2)
    assert crypto["findings"] == []
    assert crypto["diagnostics"] == [{"file": "spliced.c", "reason": "unsupported_c_preprocessing"}]


def test_t12_saved_cbom_keeps_exact_sha256_provenance(tmp_path, capsys):
    for file, text, *_ in T12_FIXTURES:
        put(tmp_path, file, text)
    put(tmp_path, "unknown.c", EVP_HEADER + """
        int init_digest(EVP_MD_CTX *ctx, const EVP_MD *configured) {
            return EVP_DigestInit_ex(ctx, configured, 0);
        }
    """)
    raw = cli(tmp_path, capsys, extra=("--crypto-inventory",))
    report = json.loads(raw)
    rows = report["crypto_inventory"]["findings"]
    index = next(i for i, row in enumerate(rows) if row["file"] == "unknown.c")
    unknown = rows[index]
    assert (unknown["algorithm"], unknown["selector"], unknown["reason"]) == (None, "unresolved", "algorithm_unresolved")
    saved = tmp_path / "report.json"
    saved.write_text(raw, encoding="utf-8")
    assert cbom.main([str(saved)]) == 0
    bom = json.loads(capsys.readouterr().out)
    assert bom == cbom.to_cbom(report)
    assert len(bom["components"]) == 3
    linked_files = set()
    for asset in bom["components"]:
        props = {prop["name"]: prop["value"] for prop in asset["properties"]}
        assert (asset["name"], props["pqtls:evidence:kind"]) == ("SHA-256", "source-only")
        row = rows[int(props["pqtls:evidence:report-pointer"].removeprefix("/crypto_inventory/findings/"))]
        assert (props["pqtls:source:file"], props["pqtls:source:line"], props["pqtls:source:finding-id"],
                props["pqtls:source:api"]) == (row["file"], str(row["line"]), row["finding_id"], row["api"])
        linked_files.add(row["file"])
    assert linked_files == {file for file, *_ in T12_FIXTURES}

    def unresolved_pointers(result):
        return {json.loads(prop["value"])["reportPointer"] for prop in result["metadata"]["properties"]
                if prop["name"] == "pqtls:evidence:unresolved"}

    assert unresolved_pointers(bom) == {f"/crypto_inventory/findings/{index}"}
    fixed_index = next(i for i, row in enumerate(rows) if row["file"] == "managed.rs")
    rows[fixed_index]["selector"] = "SHA-512"
    mismatch = cbom.to_cbom(report)
    assert len(mismatch["components"]) == 2
    assert unresolved_pointers(mismatch) == {
        f"/crypto_inventory/findings/{index}", f"/crypto_inventory/findings/{fixed_index}",
    }

    for row in rows:
        if row["algorithm"]:
            row.update(selector="SHA-512", algorithm="SHA-512")
    forged = cbom.to_cbom(report)
    assert forged["components"] == []
    assert unresolved_pointers(forged) == {f"/crypto_inventory/findings/{i}" for i in range(len(rows))}
