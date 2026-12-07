"""Bounded recognizers for selected Go and Java standard-library crypto calls."""
from collections import Counter
import re


GO_SUM = "crypto/sha256.Sum256"
GO_HMAC = "crypto/hmac.New"
JAVA_DIGEST = "java.security.MessageDigest.getInstance"
JAVA_MAC = "javax.crypto.Mac.getInstance"
JAVA_API_ROOTS = {JAVA_DIGEST: "java", JAVA_MAC: "javax"}
JAVA_ROOTS = frozenset(JAVA_API_ROOTS.values())
GO_PACKAGES = {"crypto/sha256", "crypto/sha1", "crypto/hmac"}
OPEN = {"(": ")", "[": "]", "{": "}"}
CLOSE = set(OPEN.values())
GO_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
GO_KEYWORDS = set(("break case chan const continue default defer else fallthrough for func go goto if "
                   "import interface map package range return select struct switch type var").split())
JAVA_NAME = re.compile(r"[A-Za-z_$][A-Za-z0-9_$]*")
JAVA_TYPE_NAME = re.compile(rf"{JAVA_NAME.pattern}(?: \. {JAVA_NAME.pattern})*")
WORD = re.compile(r"[A-Za-z_$][A-Za-z0-9_$]*|[0-9]+|[ \t\r\n\f]+|\.\.\.")
QUOTED = re.compile(r'''"(?:\\[^\r\n]|[^"\\\r\n])*"|'(?:\\[^\r\n]|[^'\\\r\n])*' ''',
                    re.VERBOSE)
TEXT_BLOCK = re.compile(r'"""(?:\\[\s\S]|"(?!"")|[^"\\])*"""')
JAVA_NEWLINE = re.compile(r"\r\n|[\r\n]")
JAVA_LINE_COMMENT = re.compile(r"[^\r\n]*")
TYPE_WORDS = {"class", "interface", "enum", "record"}
JAVA_EXPRESSION_START = {"=", "(", "return", ";", "{", "}", "[", ",", "?", ":"}
JAVA_CONTROL = {"if", "while", "for", "switch", "synchronized", "catch", "try"}
MAX_SCOPE_DEPTH = 64


def lex(source, limit, java):
    """Keep comments and literals opaque; check the whole file before recognizing."""
    if java and "\\u" in source:
        # These escapes are translated *before* Java tokenization, even in comments.
        raise ValueError("unsupported_java_unicode_escape")
    tokens, lines, pairs, stack = [], [], {}, []
    i, line = 0, 1
    while i < len(source):
        start = i
        char = source[i]
        opaque = True
        skip = False
        if source.startswith("//", i):
            skip = True
            i = JAVA_LINE_COMMENT.match(source, i).end() if java else source.find("\n", i)
            if i == -1:
                i = len(source)
        elif source.startswith("/*", i):
            end = source.find("*/", i + 2)
            if end == -1:
                raise ValueError("unterminated_crypto_comment")
            i = end + 2
            skip = True
        elif not java and char == "`":
            end = source.find("`", i + 1)
            if end == -1:
                raise ValueError("unterminated_crypto_literal")
            i = end + 1
        elif char in "\"'":
            pattern = TEXT_BLOCK if java and source.startswith('"""', i) else QUOTED
            match = pattern.match(source, i)
            if not match:
                raise ValueError("unterminated_crypto_literal")
            i = match.end()
        else:
            match = WORD.match(source, i)
            if not match and (not char.isascii() or not char.isprintable() or char in "\\`"):
                raise ValueError("unsupported_crypto_token")
            i = match.end() if match else i + 1
            skip = char.isspace()
            opaque = False
        value = source[start:i]
        if not skip:
            if len(tokens) >= limit:
                raise ValueError("token_limit")
            if not opaque and value in OPEN:
                stack.append((len(tokens), OPEN[value]))
            elif not opaque and value in CLOSE:
                if not stack or stack[-1][1] != value:
                    raise ValueError("unbalanced_crypto_delimiter")
                pairs[stack.pop()[0]] = len(tokens)
            tokens.append(value)
            lines.append(line)
        line += sum(1 for _ in JAVA_NEWLINE.finditer(value)) if java else value.count("\n")
    if stack:
        raise ValueError("unbalanced_crypto_delimiter")
    return tokens, lines, pairs


def arguments(tokens, pairs, opening):
    """Return top-level argument spans without scanning nested expressions repeatedly."""
    end = pairs[opening]
    i = start = opening + 1
    result = []
    while i < end:
        if tokens[i] == ",":
            result.append((start, i))
            start = i + 1
        i = pairs.get(i, i) + 1
    if start < end:
        result.append((start, end))
    return result


def go_name(token):
    return token not in GO_KEYWORDS and GO_NAME.fullmatch(token) is not None


def go_imports(tokens, lines, pairs):
    aliases, counts = {}, Counter()
    if len(tokens) < 2 or tokens[0] != "package" or not go_name(tokens[1]):
        return aliases, 0
    i = 2
    if tokens[i:i + 1] == [";"]:
        i += 1
    elif i < len(tokens) and lines[i] == lines[1]:
        return aliases, i

    def spec(start, end):
        alias = None
        if tokens[start][0] not in '"`':
            alias = tokens[start]
            start += 1
        if (start >= end or (alias is not None and alias != "." and not go_name(alias))
                or tokens[start][0] not in '"`'):
            raise ValueError("invalid_go_import")
        raw = tokens[start][1:-1]
        if "\\" not in raw:
            alias = alias if alias is not None else raw.rpartition("/")[2]
            if alias not in {".", "_"}:
                counts[alias] += 1
                if raw in GO_PACKAGES:
                    aliases[alias] = raw
        elif alias not in {None, ".", "_"}:
            # Do not let an unmodeled spelling establish a standard binding.
            counts[alias] += 1
        return start + 1

    while tokens[i:i + 1] == ["import"]:
        i += 1
        if i >= len(tokens):
            raise ValueError("invalid_go_import")
        if tokens[i] == "(":
            end = pairs[i]
            i += 1
            while i < end:
                i = spec(i, end)
                if tokens[i:i + 1] == [";"]:
                    i += 1
                elif i < end and lines[i] == lines[i - 1]:
                    raise ValueError("invalid_go_import")
            i = end + 1
        else:
            i = spec(i, len(tokens))
        if tokens[i:i + 1] == [";"]:
            i += 1
        elif i < len(tokens) and lines[i] == lines[i - 1]:
            raise ValueError("invalid_go_import")
    return {name: package for name, package in aliases.items() if counts[name] == 1}, i


def go_type_end(tokens, pairs, start):
    """Skip a simple named type, including common prefixes and map results."""
    i = start
    while i < len(tokens):
        if tokens[i] in ("[", "*"):
            i = pairs.get(i, i) + 1
        elif tokens[i:i + 2] == ["map", "["]:
            i = pairs[i + 1] + 1
        else:
            break
    if i == len(tokens) or not go_name(tokens[i]):
        return start
    i += 1
    if tokens[i:i + 1] == ["."] and i + 1 < len(tokens) and go_name(tokens[i + 1]):
        i += 2
    if tokens[i:i + 1] == ["["]:
        i = pairs[i] + 1
    return i


def go_specs(tokens, lines, pairs, start, end):
    """Split top-level declarations or grouped specs at explicit/implicit semicolons."""
    i = start
    while i < end:
        if tokens[i] == ";":
            if start < i:
                yield start, i
            i += 1
            start = i
            continue
        last = pairs.get(i, i)
        i = last + 1
        token = tokens[last]
        if i >= end or (
            lines[i] > lines[last] + token.count("\n")
            and (go_name(token) or token[0] in "0123456789'\"`" or token in {")", "]", "}"})
        ):
            yield start, i
            start = i


def go_function(tokens, pairs, start, end):
    """Find a named function or method body that ends at this declaration."""
    name_at, receiver = start + 1, ""
    if name_at < end and tokens[name_at] == "(":
        a, b = name_at + 1, pairs[name_at]
        if a + 1 < b and go_name(tokens[a]) and tokens[a + 1] != "[":
            a += 1
        if tokens[a:a + 1] == ["*"]:
            a += 1
        if a >= b or not go_name(tokens[a]) or go_type_end(tokens, pairs, a) != b:
            return None
        receiver, name_at = tokens[a] + ".", b + 1
    if name_at >= end or not go_name(tokens[name_at]):
        return None
    params = name_at + 1
    if tokens[params:params + 1] == ["["]:
        params = pairs[params] + 1
    if params >= end or tokens[params] != "(":
        return None
    body = pairs[params] + 1
    if tokens[body:body + 1] == ["("]:
        body = pairs[body] + 1
    else:
        body = go_type_end(tokens, pairs, body)
    if body < end and tokens[body] == "{" and pairs[body] + 1 == end:
        return body + 1, end - 1, receiver + tokens[name_at]
    return None


def go_regions(tokens, lines, pairs, start):
    """Only proven bodies and package initializers can contribute findings."""
    declarations = list(go_specs(tokens, lines, pairs, start, len(tokens)))
    repeated_init = sum(tokens[a:a + 2] == ["func", "init"] for a, _ in declarations) > 1
    for a, b in declarations:
        if tokens[a] == "func":
            # Even an init with no findings competes for the same scope key.
            if repeated_init and tokens[a + 1:a + 2] == ["init"]:
                continue
            function = go_function(tokens, pairs, a, b)
            if function is not None:
                yield function
        elif tokens[a] in {"var", "const"}:
            if tokens[a + 1:a + 2] == ["("] and pairs[a + 1] == b - 1:
                specs = go_specs(tokens, lines, pairs, a + 2, b - 1)
            else:
                specs = ((a + 1, b),)
            for first, last in specs:
                i = first
                while i < last and tokens[i] != "=":
                    i = pairs.get(i, i) + 1
                # Do not assign a package-scope ID to a function literal.
                if i < last and "func" not in tokens[i + 1:last]:
                    yield i + 1, last, "<module>"


def scopes(tokens, pairs, bodies, opaque=()):
    active = []
    scope = ""
    opaque_end = -1
    for i in range(len(tokens)):
        if i < opaque_end:
            yield None
            continue
        if active and active[-1][0] == i:
            _, scope = active.pop()
        if i in opaque:
            opaque_end = pairs[i]
            yield None
            continue
        if i in bodies:
            if len(active) >= MAX_SCOPE_DEPTH:
                raise ValueError("crypto_scope_limit")
            active.append((pairs[i], scope))
            scope = f"{scope}.{bodies[i]}" if scope else bodies[i]
        yield scope or "<module>"


def go_calls(source, limit):
    tokens, lines, pairs = lex(source, limit, java=False)
    aliases, start = go_imports(tokens, lines, pairs)

    def qualified(i):
        return tokens[i + 1:i + 2] == ["."] and lines[i] == lines[i + 1]

    # A binding used bare might be a parameter, local declaration, or other
    # shadow. Suppress that alias file-wide rather than guess its lexical range.
    unsafe = {token for i, token in enumerate(tokens[start:], start) if token in aliases
              and tokens[i - 1:i] != ["."] and not qualified(i)}
    aliases = {name: path for name, path in aliases.items() if name not in unsafe}
    positions = ((i, b, scope) for a, b, scope in go_regions(tokens, lines, pairs, start) for i in range(a, b))
    for i, end, scope in positions:
        if (tokens[i] not in aliases or tokens[i - 1:i] == ["."] or not qualified(i)
                or i + 3 >= end or lines[i + 2] != lines[i + 3]):
            continue
        package = aliases[tokens[i]]
        if tokens[i + 1:i + 4] == [".", "Sum256", "("] and package == "crypto/sha256":
            parts = arguments(tokens, pairs, i + 3)
            if len(parts) == 1 and parts[0][0] < parts[0][1]:
                yield lines[i], GO_SUM, "sha256", scope
        elif tokens[i + 1:i + 4] == [".", "New", "("] and package == "crypto/hmac":
            parts = arguments(tokens, pairs, i + 3)
            if len(parts) != 2 or any(a == b for a, b in parts):
                continue
            a, b = parts[0]
            digest = ("sha1" if b - a == 3 and aliases.get(tokens[a]) == "crypto/sha1"
                      and qualified(a) and tokens[a + 1:b] == [".", "New"] else None)
            yield lines[i], GO_HMAC, digest, scope


def java_namespace(tokens, pairs):
    """Index types declared at compilation-unit level, independent of file name."""
    package, roots = None, set()
    i = 0
    while i < len(tokens):
        if tokens[i] == "package":
            j = i + 1
            parts = []
            while True:
                if j >= len(tokens) or not JAVA_NAME.fullmatch(tokens[j]):
                    raise ValueError("invalid_java_package")
                parts.append(tokens[j])
                j += 1
                if tokens[j:j + 1] != ["."]:
                    break
                j += 1
            if package is not None or tokens[j:j + 1] != [";"]:
                raise ValueError("invalid_java_package")
            package, i = ".".join(parts), j
        elif (tokens[i] in TYPE_WORDS and tokens[i - 1:i] != ["."]
              and i + 1 < len(tokens) and tokens[i + 1] in JAVA_ROOTS):
            roots.add(tokens[i + 1])
        i = pairs.get(i, i) + 1
    return package or "", roots


def java_unit(source, limit):
    tokens, lines, pairs = lex(source, limit, java=True)
    package, roots = java_namespace(tokens, pairs)
    return package, roots, java_calls(tokens, lines, pairs)


def java_on_demand_import(tokens):
    for i, token in enumerate(tokens):
        if token != "import":
            continue
        i += 1
        if tokens[i:i + 1] == ["module"] and tokens[i + 1:i + 2] != ["."]:
            return True
        while i < len(tokens) and (JAVA_NAME.fullmatch(tokens[i]) or tokens[i] == "."):
            i += 1
        if tokens[i:i + 1] == ["*"]:
            return True
    return False


def java_signature(tokens, pairs, opening):
    """Use textual parameter types only; decline unsupported parameter syntax."""
    params = []
    if tokens[pairs[opening] - 1] == ",":
        return None
    for a, b in arguments(tokens, pairs, opening):
        if a < b and tokens[a] == "final":
            a += 1
        dims = 0
        while b - a >= 2 and tokens[b - 2:b] == ["[", "]"]:
            dims += 1
            b -= 2
        if b - a < 2 or not JAVA_NAME.fullmatch(tokens[b - 1]):
            return None
        b -= 1  # Parameter name is not part of method identity.
        if tokens[b - 1] == "...":
            dims += 1
            b -= 1
        while b - a >= 2 and tokens[b - 2:b] == ["[", "]"]:
            dims += 1
            b -= 2
        base = " ".join(tokens[a:b])
        if not JAVA_TYPE_NAME.fullmatch(base):
            return None
        params.append(base.replace(" ", "") + "[]" * dims)
    return "(" + ",".join(params) + ")"


def java_bodies(tokens, pairs):
    """Name simple types and methods; keep possible anonymous bodies opaque."""
    types = {}
    opaque = set()
    for i, token in enumerate(tokens[:-1]):
        if (token in TYPE_WORDS and tokens[i - 1:i] != ["."] and JAVA_NAME.fullmatch(tokens[i + 1])):
            j = i + 2
            # Bound header lookahead; complex declarations need not name a scope.
            while j < min(i + 64, len(tokens)) and tokens[j] not in ("{", "}", ";", "="):
                j = pairs.get(j, j) + 1
            if tokens[j:j + 1] == ["{"]:
                types[j] = tokens[i + 1]
                if token == "enum":
                    opaque.add(j)  # Constant-specific bodies may have no argument list.

    throws = {}
    for i, token in enumerate(tokens):
        if token == "throws" and tokens[i - 1:i] == [")"]:
            j = i + 1
            while j < min(i + 64, len(tokens)) and (JAVA_NAME.fullmatch(tokens[j]) or tokens[j] in {".", ","}):
                j += 1
            if tokens[j:j + 1] == ["{"]:
                throws[j] = i - 1

    closing = {end: start for start, end in pairs.items()}
    bodies = dict(types)
    members = {}
    braces = []
    for i, token in enumerate(tokens):
        if token == "{":
            direct_member = braces and braces[-1] in types
            if i not in types and (i in throws or tokens[i - 1:i] == [")"]):
                opening = closing[throws.get(i, i - 1)]
                name = tokens[opening - 1] if opening else ""
                if name not in JAVA_CONTROL:
                    j = opening - 2
                    # Check the declaration prefix, skipping annotation arguments.
                    # A field initializer or an allocation is not a method header.
                    while j >= max(0, opening - 64) and tokens[j] not in {";", "{", "}", "=", "new"}:
                        j = closing.get(j, j) - 1
                    if (direct_member and JAVA_NAME.fullmatch(name)
                            and (j < 0 or tokens[j] in {";", "{", "}"})):
                        signature = java_signature(tokens, pairs, opening)
                        if signature is not None:
                            members.setdefault((braces[-1], name + signature), []).append(i)
                        else:
                            opaque.add(i)
                    else:
                        opaque.add(i)
            elif direct_member and i not in types and tokens[i - 1] not in {"{", "}", ";", "static"}:
                # Unknown method headers (for example annotated throws types)
                # must not silently share the containing type's scope.
                opaque.add(i)
            braces.append(i)
        elif token == "}":
            braces.pop()
    # Textual signatures can collide within one type, including a constructor
    # and method of the same name. Decide before looking for crypto calls.
    for (_, signature), openings in members.items():
        if len(openings) == 1:
            bodies[openings[0]] = signature
        else:
            opaque.update(openings)
    return bodies, opaque


def java_calls(tokens, lines, pairs):
    if java_on_demand_import(tokens) or "extends" in tokens or "implements" in tokens:
        # On-demand imports and inherited members/types can introduce a root
        # name even when it is not separately declared in this file.
        return
    # A bare root (for example a local or imported type) makes the apparent
    # package qualification untrustworthy. Suppress that root in this file.
    ambiguous = {token for i, token in enumerate(tokens) if token in JAVA_ROOTS and tokens[i + 1:i + 2] != ["."]}
    paths = {
        "java": (["java", ".", "security", ".", "MessageDigest", ".", "getInstance", "("], JAVA_DIGEST),
        "javax": (["javax", ".", "crypto", ".", "Mac", ".", "getInstance", "("], JAVA_MAC),
    }
    bodies, opaque = java_bodies(tokens, pairs)
    for i, scope in enumerate(scopes(tokens, pairs, bodies, opaque)):
        token = tokens[i]
        if (not scope or scope == "<module>" or token not in paths or token in ambiguous
                or not i or tokens[i - 1] not in JAVA_EXPRESSION_START
                or tokens[i - 2:i] == [":", ":"]):
            continue
        name, api = paths[token]
        if tokens[i:i + len(name)] != name:
            continue
        opening = i + len(name) - 1
        parts = arguments(tokens, pairs, opening)
        if len(parts) != 1 or parts[0][0] == parts[0][1] or tokens[pairs[opening] - 1] == ",":
            continue  # Provider overloads are not covered by this subset.
        a, b = parts[0]
        literal = tokens[a][1:-1] if b - a == 1 and tokens[a].startswith('"') else ""
        if api == JAVA_DIGEST:
            yield lines[i], api, "sha256" if literal.isascii() and literal.upper() == "SHA-256" else None, scope
        elif literal.isascii() and literal.lower() == "hmacsha1":
            yield lines[i], api, "sha1", scope
