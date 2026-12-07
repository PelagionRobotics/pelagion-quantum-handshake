"""Recognize Spring annotation and client declarations in Java and Kotlin source."""
import json
import re
from typing import NamedTuple

from .model import Finding, source_origin


class Token(NamedTuple):
    text: str
    line: int


TOKEN = re.compile(r'''//[^\n]*|/\*[\s\S]*?\*/|"""[\s\S]*?"""|"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|[A-Za-z_$][\w$]*|\s+|.''', re.DOTALL)
ANNOTATIONS = {name + "Mapping" for name in ("Request", "Get", "Post", "Put", "Patch", "Delete")}
BIND = "org.springframework.web.bind.annotation."
CLIENTS = {"org.springframework.web.reactive.function.client.WebClient": "WebClient",
           "org.springframework.web.client.RestClient": "RestClient",
           "org.springframework.web.client.RestTemplate": "RestTemplate"}
TEMPLATE_METHODS = {"getForObject", "getForEntity", "postForObject", "postForEntity", "postForLocation",
                    "patchForObject", "put", "delete", "exchange", "execute", "headForHeaders",
                    "optionsForAllow"}


def tokenize(source):
    line = 1
    for match in TOKEN.finditer(source):
        value = match.group()
        if not (value.isspace() or value.startswith(("//", "/*"))):
            yield Token(value, line)
        line += value.count("\n")


def qualified(tokens, i):
    end = i + 1
    while end + 1 < len(tokens) and tokens[end] == "." and re.fullmatch(r"[\w$]+|\*", tokens[end + 1]):
        end += 2
    return "".join(tokens[i:end]), end


def imports(tokens):
    names = {}
    for i, t in enumerate(tokens[:-1]):
        if t != "import":
            continue
        name, end = qualified(tokens, i + 1)
        if name == BIND + "*":
            names.update({annot: BIND + annot for annot in ANNOTATIONS})
        elif name.endswith(".*"):
            package = name[:-1]
            names.update({short: long for long, short in CLIENTS.items() if long.rpartition(".")[0] + "." == package})
        else:
            alias = tokens[end + 1] if tokens[end:end + 1] == ["as"] and end + 1 < len(tokens) else name.rsplit(".", 1)[-1]
            names[alias] = name
    return names


def delimiters(tokens):
    pairs, stack = {}, []
    opens = {"(": ")", "[": "]", "{": "}"}
    for idx, token in enumerate(tokens):
        if token in opens:
            stack.append(idx)
        elif token in {")", "]", "}"}:
            if not stack or opens[tokens[stack[-1]]] != token:
                raise ValueError("unbalanced JVM source delimiters")
            pairs[stack.pop()] = idx
    if stack:
        raise ValueError("unbalanced JVM source delimiters")
    return pairs


def string(token, kotlin):
    if not token.startswith('"') or token.startswith('"""') or kotlin and "$" in token:
        return None
    try:
        return json.loads(token)
    except ValueError:
        return None


def first_argument(tokens, start, end, pairs):
    i = start
    while i < end and tokens[i] != ",":
        i = pairs.get(i, i) + 1
    return tokens[start:i], i + 1


def fragments(tokens, start, end, pairs, kotlin):
    while start < end:
        arg, start = first_argument(tokens, start, end, pairs)
        if len(arg) > 1 and arg[1] == "=":
            if arg[0] not in {"path", "value"}:
                continue
            arg = arg[2:]
        if len(arg) == 1:
            return [string(arg[0], kotlin)]
        if len(arg) >= 2 and (arg[0], arg[-1]) in {("[", "]"), ("{", "}")}:
            return [string(t, kotlin) for t in arg[1:-1:2]] if all(t == "," for t in arg[2:-1:2]) else [None]
        return [None]
    return [None]


def annot_end(tokens, start, pairs):
    name, end = qualified(tokens, start + 1)
    if tokens[end:end + 1] == ["("]:
        return name, end, pairs.get(end, end) + 1
    return name, end, end


def on_type(tokens, start, pairs):
    while start < len(tokens):
        t = tokens[start]
        if t == "@":
            _, _, start = annot_end(tokens, start, pairs)
        elif t in {"public", "private", "protected", "final", "abstract", "open", "internal",
                   "data", "sealed", "static", "non-sealed"}:
            start += 1
        else:
            return t in {"class", "interface", "object", "record", "enum"}
    return False


def destination(arg, kotlin):
    raw = string(arg[0], kotlin) if len(arg) == 1 else None
    if len(arg) == 6 and arg[:4] == ["System", ".", "getenv", "("] and arg[-1] == ")":
        key = string(arg[4], kotlin)
        if key and re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", key):
            return None, key
    return source_origin(raw), None


def chain(tokens, start, pairs):
    j = start
    while j + 1 in pairs and tokens[j + 1] == "(":
        close = pairs[j + 1]
        arg, _ = first_argument(tokens, j + 2, close, pairs)
        yield j, tokens[j], arg
        if tokens[close + 1:close + 2] != ["."]:
            break
        j = close + 2


def client_bindings(tokens, names, pairs, kotlin):
    receivers, candidates, writes = {}, {}, {}
    for i, t in enumerate(tokens):
        if i >= 1 and t == "=":
            variable = tokens[i - 1]
            # Kotlin may declare an explicit type between the receiver and '='.
            if i >= 3 and tokens[i - 2] == ":":
                variable = tokens[i - 3]
            writes[variable] = writes.get(variable, 0) + 1
        kind = CLIENTS.get(names.get(t))
        if not kind:
            continue
        if i >= 2 and tokens[i - 1] == ":":
            receivers[tokens[i - 2]] = kind
        if i + 1 < len(tokens) and re.fullmatch(r"[a-zA-Z_$][\w$]*", tokens[i + 1]):
            receivers[tokens[i + 1]] = kind
        if i >= 2 and tokens[i - 1] == "=":
            variable = tokens[i - 2]
            if i >= 4 and tokens[i - 3] == ":":
                variable = tokens[i - 4]
            receivers[variable] = kind
            if tokens[i + 1:i + 2] == ["."]:
                for _, op, arg in chain(tokens, i + 2, pairs):
                    if op in {"create", "baseUrl"}:
                        candidates[variable] = destination(arg, kotlin)
    return receivers, {k: v for k, v in candidates.items() if writes.get(k) == 1}


def inventory(path, source):
    lex = list(tokenize(source))
    tokens = [t.text for t in lex]
    names = imports(tokens)
    pairs = delimiters(tokens)
    kotlin = path.endswith(".kt")
    result = []
    # Only associate method names with receivers for which a Spring client type is visible.
    receivers, bases = client_bindings(tokens, names, pairs, kotlin)
    for i, token in enumerate(tokens):
        if token == "@" and i + 1 < len(tokens):
            name, opening, end = annot_end(tokens, i, pairs)
            resolved = names.get(name, name)
            short = resolved.removeprefix(BIND)
            if resolved.startswith(BIND) and short in ANNOTATIONS and not on_type(tokens, end, pairs):
                paths = fragments(tokens, opening + 1, end - 1, pairs, kotlin) if end > opening else [None]
                for fragment in paths:
                    result.append(Finding(path, lex[i].line, "route", "Spring", short, path_fragment=fragment))
        kind = CLIENTS.get(names.get(token)) or receivers.get(token)
        if not kind or tokens[i + 1:i + 2] != ["."]:
            continue
        base = bases.get(token, (None, None))
        for j, op, arg in chain(tokens, i + 2, pairs):
            if ((kind == "RestTemplate" and op in TEMPLATE_METHODS)
                    or (kind in {"WebClient", "RestClient"} and op in {"uri", "baseUrl", "create"} and arg)):
                origin, env = destination(arg, kotlin)
                raw = string(arg[0], kotlin) if len(arg) == 1 else None
                if op in {"create", "baseUrl"}:
                    base = origin, env
                elif op == "uri" and raw is not None and raw.startswith("/") and not raw.startswith("//"):
                    origin, env = base
                result.append(Finding(path, lex[j].line, "outbound", kind, op,
                                      origin=origin, env_key=env))
    return result
