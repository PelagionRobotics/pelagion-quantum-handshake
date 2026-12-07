"""Bounded source clues for a small OpenSSL EVP and RustCrypto SHA-256 subset."""
from collections import Counter
import re

from .crypto_go_java import OPEN, CLOSE, arguments


OPENSSL_DIGEST = "openssl.EVP_DigestInit_ex"
RUST_DIGEST = "sha2::Sha256::digest"
EVP_NAMES = {"EVP_DigestInit_ex", "EVP_sha256"}
RUST_NAMES = {"Sha256", "Digest"}
NAME = r"[A-Za-z_][A-Za-z0-9_]*"
IDENT = re.compile(NAME)
WORD = re.compile(rf"{NAME}|[0-9][A-Za-z0-9_]*|[ \t\n\v\f]+")
C_DECL = re.compile(rf"(?:{NAME} )+(?:\* )*{NAME}")
C_HEADER = re.compile(r"\#[ \t]*include[ \t]*<openssl/evp\.h>[ \t]*(?://.*)?")
C_PREPROCESSING = re.compile(r"\\[ \t\v\f]*\n|\?\?[=/'()!<>-]")
C_RAW = re.compile(r'(?:u8|[uUL])?R"([^\s()\\]{0,16})\(')
C_LITERAL = re.compile(r'''(?:u8|[uUL])?(?:"(?:\\[^\n]|[^"\\\n])*"|'(?:\\[^\n]|[^'\\\n])*')''')
RUST_RAW = re.compile(r'(?:br|cr|r)(#{0,255})"')
RUST_LITERAL = re.compile(r"""(?:[bc]?"(?:\\[\s\S]|[^"\\])*"|b?'(?:\\u\{[0-9A-Fa-f_]+\}|\\x[0-9A-Fa-f]{2}|\\[^\n]|[^'\\\n])')""")
RUST_LIFETIME = re.compile(rf"'{NAME}")
RUST_TYPE = rf"(?:& (?:mut )?)?(?:{NAME}|\[ {NAME}(?: ; [0-9]+)? \]|\( \))"
RUST_PARAM = re.compile(rf"(?:mut )?{NAME} : {RUST_TYPE}")
RUST_RESULT = re.compile(RUST_TYPE)
HEADER = "<openssl/evp.h>"
RUST_PATH = ["<", "Sha256", "as", "Digest", ">", "::", "digest"]


def block_comment(source, start, rust):
    """Rust block comments nest; C and C++ block comments do not."""
    i, depth = start + 2, 1
    while i < len(source):
        if source.startswith("*/", i):
            i += 2
            depth -= 1
            if not depth:
                return i
        elif rust and source.startswith("/*", i):
            i += 2
            depth += 1
        else:
            i += 1
    raise ValueError("unterminated_crypto_comment")


def lex(source, limit, rust):
    """Build opaque literal tokens and checked delimiter pairs before matching."""
    source = source.replace("\r\n", "\n")
    if rust:
        # A bare CR does not end a Rust line comment. Do not normalize it to LF.
        if "\r" in source:
            raise ValueError("unsupported_crypto_token")
    else:
        source = source.replace("\r", "\n")
        if C_PREPROCESSING.search(source):
            raise ValueError("unsupported_c_preprocessing")
    raw_pattern, literal_pattern = (RUST_RAW, RUST_LITERAL) if rust else (C_RAW, C_LITERAL)
    tokens, lines, pairs, stack = [], [], {}, []
    i, line, line_start = 0, 1, 0
    while i < len(source):
        start = i
        char = source[i]
        token = None
        if source.startswith("//", i):
            i = source.find("\n", i)
            if i < 0:
                i = len(source)
        elif source.startswith("/*", i):
            i = block_comment(source, i, rust)
        elif not rust and char == "'" and i and source[i - 1].isalnum():
            # A digit separator must not be mistaken for an opening quote.
            raise ValueError("unsupported_crypto_token")
        elif raw := raw_pattern.match(source, i):
            closing = '"' + raw[1] if rust else ")" + raw[1] + '"'
            end = source.find(closing, raw.end())
            if end < 0:
                raise ValueError("unterminated_crypto_literal")
            i, token = end + len(closing), "<literal>"
        elif literal := literal_pattern.match(source, i):
            i, token = literal.end(), "<literal>"
        elif rust and (lifetime := RUST_LIFETIME.match(source, i)):
            i, token = lifetime.end(), "<lifetime>"
        elif char in "\"'":
            raise ValueError("unterminated_crypto_literal")
        elif not rust and char == "#":
            # Only a plain literal include on its own physical line is evidence.
            end, token = i + 1, "#"
            if (not lines or lines[-1] != line) and not source[line_start:i].strip(" \t"):
                newline = source.find("\n", i)
                directive_end = len(source) if newline < 0 else newline
                if C_HEADER.fullmatch(source, i, directive_end):
                    end, token = directive_end, HEADER
            i = end
        elif not rust and source[i:i + 2] in {"%:", "<:", ":>", "<%", "%>"}:
            raise ValueError("unsupported_c_preprocessing")
        elif word := WORD.match(source, i):
            i = word.end()
            if not char.isspace():
                token = word[0]
        elif source[i:i + 2] in {"::", "->"}:
            i, token = i + 2, source[i:i + 2]
        elif char in "()[]{}<>.,:;=!?*&+-/%|^~#":
            i, token = i + 1, char
        else:
            raise ValueError("unsupported_crypto_token")
        if token is not None:
            if len(tokens) >= limit:
                raise ValueError("token_limit")
            if token in OPEN:
                stack.append((len(tokens), OPEN[token]))
            elif token in CLOSE:
                if not stack or stack[-1][1] != token:
                    raise ValueError("unbalanced_crypto_delimiter")
                pairs[stack.pop()[0]] = len(tokens)
            tokens.append(token)
            lines.append(line)
        newlines = source.count("\n", start, i)
        if newlines:
            line += newlines
            line_start = source.rfind("\n", start, i) + 1
    if stack:
        raise ValueError("unbalanced_crypto_delimiter")
    return tokens, lines, pairs


def functions(tokens, pairs, start, rust):
    """Accept only simple top-level definitions; never guess an enclosing scope."""
    regions = []
    i = start
    while i < len(tokens):
        if rust:
            if tokens[i:i + 1] == ["pub"]:
                i += 1
            if tokens[i:i + 1] != ["fn"] or i + 2 >= len(tokens) or not IDENT.fullmatch(tokens[i + 1]):
                return []
            opening = i + 2
        else:
            opening = i
            while opening < len(tokens) and (IDENT.fullmatch(tokens[opening]) or tokens[opening] == "*"):
                opening += 1
            if not C_DECL.fullmatch(" ".join(tokens[i:opening])):
                return []
        if tokens[opening:opening + 1] != ["("]:
            return []
        params = arguments(tokens, pairs, opening)
        closing = pairs[opening]
        if rust:
            if any(not RUST_PARAM.fullmatch(" ".join(tokens[a:b])) for a, b in params):
                return []
        elif tokens[opening + 1:closing] != ["void"]:
            if tokens[closing - 1] == "," or any(not C_DECL.fullmatch(" ".join(tokens[a:b])) for a, b in params):
                return []
        body = closing + 1
        if rust and tokens[body:body + 1] == ["->"]:
            body += 1
            first = body
            while body < len(tokens) and tokens[body] not in {"{", ";"}:
                body = pairs.get(body, body) + 1
            if not RUST_RESULT.fullmatch(" ".join(tokens[first:body])):
                return []
        if tokens[body:body + 1] != ["{"]:
            return []
        regions.append((body + 1, pairs[body], tokens[opening - 1]))
        i = pairs[body] + 1
    return regions


def statements(tokens, pairs, start, end, rust):
    """Inspect only immediate body statements, plus a Rust tail expression."""
    i = start
    while i < end:
        if tokens[i] == ";":
            yield start, i
            start = i + 1
        i = pairs.get(i, i) + 1
    if rust and start < end:
        yield start, end


def expression_start(tokens, start, end, rust):
    if tokens[start:start + 1] == ["return"]:
        return start + 1
    # Only skip a simple binding/assignment prefix at statement level.
    i = start
    while i < end and (IDENT.fullmatch(tokens[i]) or tokens[i] == "*"):
        i += 1
    if i < end and tokens[i] == "=":
        head = tokens[start:i]
        if (len(head) == 1 and IDENT.fullmatch(head[0]) or
                rust and len(head) == 2 and head[0] == "let" and IDENT.fullmatch(head[1]) or
                not rust and C_DECL.fullmatch(" ".join(head))):
            return i + 1
    return start


def simple_arg(tokens, span):
    a, b = span
    return b == a + 1 and IDENT.fullmatch(tokens[a]) is not None


def calls(source, limit, language):
    rust, cpp = language == "rust", language == "cpp"
    tokens, lines, pairs = lex(source, limit, rust)
    if rust:
        imports = [["use", "::", "sha2", "::", name, ";"] for name in sorted(RUST_NAMES)]
        if sorted([tokens[:6], tokens[6:12]]) != imports or "#" in tokens or "!" in tokens:
            return
        first, owned, names = 12, {4, 10}, RUST_NAMES
        path, api = RUST_PATH, RUST_DIGEST
    else:
        if tokens[:1] != [HEADER] or HEADER in tokens[1:] or "#" in tokens:
            return
        first, owned, names = 1, set(), EVP_NAMES
        path, api = (["::"] if cpp else []) + ["EVP_DigestInit_ex"], OPENSSL_DIGEST
    regions = functions(tokens, pairs, first, rust)
    counts = Counter(name for _, _, name in regions)
    rows = []
    for a, b, scope in regions:
        if rust and "use" in tokens[a:b]:
            # A local import can shadow either crate binding without naming it.
            continue
        for start, end in statements(tokens, pairs, a, b, rust):
            i = expression_start(tokens, start, end, rust)
            opening = i + len(path)
            if (opening >= end or tokens[i:opening] != path or tokens[opening] != "("
                    or pairs[opening] + 1 != end or tokens[end - 2] == ","):
                continue
            parts = arguments(tokens, pairs, opening)
            if rust:
                if len(parts) != 1 or not simple_arg(tokens, parts[0]):
                    continue
                owned.update((i + 1, i + 3))
                digest = "sha256"
            else:
                if len(parts) != 3 or not simple_arg(tokens, parts[0]):
                    continue
                engine_start, engine_end = parts[2]
                if tokens[engine_start:engine_end] != (["nullptr"] if cpp else ["0"]):
                    continue
                x, y = parts[1]
                if tokens[x:y] == (["::"] if cpp else []) + ["EVP_sha256", "(", ")"]:
                    owned.add(x + int(cpp))
                    digest = "sha256"
                elif simple_arg(tokens, parts[1]):
                    digest = None
                else:
                    continue
                owned.add(i + int(cpp))
            if counts[scope] == 1:
                rows.append((lines[i], api, digest, scope))
    # A local declaration, extra reference, or different call form may hide
    # the supported binding. Do not infer its relationship to the source hook.
    if not any(token in names and i not in owned for i, token in enumerate(tokens)):
        yield from rows
