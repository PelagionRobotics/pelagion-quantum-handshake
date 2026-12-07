"""Narrow lexer and top-level recognizer for named Node crypto imports."""
from collections import Counter
import re


IDENTIFIER = re.compile(r"[A-Za-z_$][A-Za-z0-9_$]*")
NEWLINE = re.compile(r"\r\n|[\n\r\u2028\u2029]")
TOKEN = re.compile(
    r"""(?P<space>\s+)|(?P<comment>//[^\n\r\u2028\u2029]*|/\*[\s\S]*?\*/)"""
    r"""|(?P<quoted>"(?:[^"\\\n\r\u2028\u2029]|\\[\s\S])*"|'(?:[^'\\\n\r\u2028\u2029]|\\[\s\S])*')"""
    r"""|(?P<word>[A-Za-z_$][A-Za-z0-9_$]*|[0-9]+)|(?P<punct>[{}()[\];.,:=?!&|+*%~^>-])"""
)
CRYPTO = {"createHash", "createHmac"}
OPEN = {"(": ")", "[": "]", "{": "}"}


def statements(text, max_tokens):
    """Keep lexical content opaque and never split inside a nested group."""
    statement, stack = [], []
    offset, line, count = 0, 1, 0
    while offset < len(text):
        match = TOKEN.match(text, offset)
        if match is None:
            if text[offset] in "\"'" or text.startswith("/*", offset):
                raise ValueError("invalid_js_token")
            # A slash could start a regex; a backtick or angle bracket could
            # start a template or JSX. Do not scan their contents as code.
            raise ValueError("unsupported_js_token")
        token = match[0]
        start_line = line
        line += sum(1 for _ in NEWLINE.finditer(token))
        offset = match.end()
        if match.lastgroup in {"space", "comment"}:
            continue
        count += 1
        if count > max_tokens:
            raise ValueError("token_limit")
        if token in OPEN:
            stack.append(OPEN[token])
        elif token in OPEN.values():
            if not stack or stack.pop() != token:
                raise ValueError("unbalanced_js_delimiter")
        if token == ";" and not stack:
            if statement:
                yield statement
            statement = []
        else:
            statement.append((token, start_line))
    if stack:
        raise ValueError("unbalanced_js_delimiter")
    if statement:
        yield statement


def named_import(tokens):
    if (tokens[:2] != ["import", "{"] or len(tokens) < 5
            or tokens[-3:-1] != ["}", "from"] or tokens[-1] not in ('"node:crypto"', "'node:crypto'")):
        return None
    specifiers = []
    index, end = 2, len(tokens) - 3
    while index < end:
        name = imported = tokens[index]
        if not IDENTIFIER.fullmatch(name):
            return None
        index += 1
        if index < end and tokens[index] == "as":
            index += 1
            if index == end or not IDENTIFIER.fullmatch(tokens[index]):
                return None
            name = tokens[index]
            index += 1
        if index < end:
            if tokens[index] != ",":
                return None  # Includes TypeScript's type-only specifiers.
            index += 1
        specifiers.append((name, imported))
    return specifiers


def first_argument(tokens, start):
    """Only a standalone unescaped quoted first argument can name an algorithm."""
    end = start
    stack = []
    while end < len(tokens):
        token = tokens[end]
        if not stack and token in (",", ")"):
            break
        if token in OPEN:
            stack.append(OPEN[token])
        elif token in OPEN.values():
            stack.pop()  # statements() already checked nesting.
        end += 1
    if end == start + 1 and tokens[start][0] in "\"'" and "\\" not in tokens[start]:
        return tokens[start][1:-1]
    return None


def calls(text, max_tokens):
    """Yield (line, qualified API, literal algorithm or None) for supported calls."""
    bindings, imports, candidates = {}, Counter(), []
    other_uses = set()
    for statement in statements(text, max_tokens):
        tokens = [value for value, _ in statement]
        names = named_import(tokens)
        if names is not None:
            for name, imported in names:
                imports[name] += 1
                if imported in CRYPTO:
                    bindings[name] = imported
            continue
        start = 0
        if len(tokens) >= 3 and tokens[0] in ("const", "let", "var") and IDENTIFIER.fullmatch(tokens[1]):
            if tokens[2] == "=":
                start = 3
        if len(tokens) > start + 1 and tokens[start] in bindings and tokens[start + 1] == "(":
            name, line = statement[start]
            candidates.append((name, line, first_argument(tokens, start + 2)))
            # Using the alias elsewhere in the statement is not a proven direct call.
            other_uses.update(tokens[:start] + tokens[start + 1:])
        else:
            other_uses.update(tokens)
    for name, line, literal in candidates:
        if imports[name] == 1 and name not in other_uses:
            yield line, f"node:crypto.{bindings[name]}", literal
