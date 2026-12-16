"""Recognize Spring annotation and client declarations in Java and Kotlin source."""
import functools
import json
import re
from typing import NamedTuple

from .model import Finding, source_origin


class Token(NamedTuple):
    text: str
    line: int


PARTS = (r'//[^\n]*', r'/\*[\s\S]*?\*/', r'"""[\s\S]*?"""', r'"(?:\\.|[^"\\])*"', r"'(?:\\.|[^'\\])*'",
         r'[A-Za-z_$][\w$]*', r'\s+', r'.')
TOKEN = re.compile("|".join(PARTS), re.DOTALL)
# A comment or literal that has no terminator at one opener has none after any later opener
# either, because the failed match already searched to the end of the input. The second item is
# what TOKEN matches at the opener when that part fails.
UNTERMINATED = {1: ("/*", ("/",)), 2: ('"""', ('""', '"')), 3: ('"', ('"',)), 4: ("'", ("'",))}
ANNOTATIONS = {name + "Mapping" for name in ("Request", "Get", "Post", "Put", "Patch", "Delete")}
BIND = "org.springframework.web.bind.annotation."
CLIENTS = {"org.springframework.web.reactive.function.client.WebClient": "WebClient",
           "org.springframework.web.client.RestClient": "RestClient",
           "org.springframework.web.client.RestTemplate": "RestTemplate"}
TEMPLATE_METHODS = {"getForObject", "getForEntity", "postForObject", "postForEntity", "postForLocation",
                    "patchForObject", "put", "delete", "exchange", "execute", "headForHeaders",
                    "optionsForAllow"}
IDENTIFIER = re.compile(r"[A-Za-z_$][\w$]*")
# Java words that can stand directly before a name that they do not declare.
NOT_A_TYPE = {"return", "new", "else", "throw", "case", "assert", "do", "yield", "import", "package"}
TYPES = {"class", "interface", "object", "record", "enum"}
# Where a Kotlin function without braces ends at the latest.
NEXT_DECLARATION = {"fun", "val", "var", "class", "interface", "private", "public", "internal", "protected",
                    "override", "@", "}", ")"}


@functools.lru_cache(maxsize=None)
def without(failed):
    return re.compile("|".join(part for i, part in enumerate(PARTS) if i not in failed), re.DOTALL)


FALLBACKS = frozenset(value for _, fallback in UNTERMINATED.values() for value in fallback)


def _lexemes(source):
    """Yield the matches of TOKEN.finditer, but stop retrying a part after it finds no terminator.

    Every position matches (the last part is "." with DOTALL), so finditer yields contiguous
    matches, and restarting it at the end of the last match with fewer parts continues the scan.
    """
    failed, pattern, pos = frozenset(), TOKEN, 0
    while True:
        for match in pattern.finditer(source, pos):
            value = match.group()
            yield value
            if value in FALLBACKS:
                start = match.start()
                new = {i for i, (opener, fallback) in UNTERMINATED.items()
                       if i not in failed and value in fallback and source.startswith(opener, start)}
                if new:
                    failed |= new
                    pattern, pos = without(failed), match.end()
                    break
        else:
            return


def tokenize(source):
    line = 1
    for value in _lexemes(source):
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
            return t in TYPES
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


def elsewhere(tokens, i):
    """Whether the name at i belongs to another object, as in holder.client."""
    return i >= 1 and tokens[i - 1] == "." and tokens[i - 2:i - 1] != ["this"]


def type_header(tokens, opening, kotlin):
    """The (name, whether it is a companion object) of the class whose body the brace opens, or None."""
    i = opening
    while i and tokens[i - 1] not in {";", "{", "}", "fun"}:
        i -= 1
        named = IDENTIFIER.fullmatch(tokens[i + 1]) and tokens[i + 1] != "instanceof"    # record is also a plain name.
        if (tokens[i] in {"class", "interface"} | ({"object"} if kotlin else {"record", "enum"})
                and (named or tokens[i] == "object")
                and tokens[i - 1:i] != [":"]):    # Not App::class.
            return tokens[i + 1], tokens[i - 1:i] == ["companion"]
    return None


def extension_body(tokens, start, pairs):
    """Where the body of the Kotlin function at start lies, if the function extends another class."""
    i = start + 1
    while i < len(tokens) and tokens[i] not in {"(", "{", "}", ";", "fun"}:
        i += 1
    if tokens[i:i + 1] != ["("] or "." not in tokens[i - 2:i]:
        return None
    i = pairs[i] + 1
    while i < len(tokens) and tokens[i] not in {"{", "=", "}", "fun"}:
        i = pairs.get(i, i) + 1
    if tokens[i:i + 1] == ["{"]:
        return i, pairs[i]
    if tokens[i:i + 1] != ["="]:
        return None
    body = i
    while i < len(tokens) and tokens[i] not in NEXT_DECLARATION:
        i = pairs.get(i, i) + 1
    return body, i


class Places:
    """What surrounds each token: the innermost bracket, class body and Kotlin block with a receiver.

    In such a block, as in with(holder) { client.get() }, a plain name can mean a property of the other object.
    """

    def __init__(self, tokens, pairs, kotlin):
        self.tokens, self.pairs = tokens, pairs
        self.bracket, self.body, self.receiver = [], [], []
        self.types = {}
        stack, closes = [(-1, len(tokens), -1, -1, -1)], {end: start for start, end in pairs.items()}
        for i, t in enumerate(tokens):
            while stack[-1][1] <= i:
                stack.pop()
            _, _, bracket, body, receiver = stack[-1]
            self.bracket.append(bracket)
            self.body.append(body)
            self.receiver.append(receiver)
            if t == "{":
                header = type_header(tokens, i, kotlin)
                if header:
                    self.types[i] = header
                    body = i
                before = tokens[i - 1] if i else ""
                if kotlin and (before == ")" and tokens[closes[i - 1] - 1] == "with"
                               or before in {"run", "apply"} and tokens[i - 2] == "."):
                    receiver = i
            if i in pairs:
                stack.append((i, pairs[i], i, body, receiver))
            elif kotlin and t == "fun":
                extended = extension_body(tokens, i, pairs)
                if extended:
                    stack.append((i, extended[1], bracket, body, i))

    def within(self, i, opening):
        return opening < i < self.pairs.get(opening, len(self.tokens))

    def declare(self, block):
        """Where a name is valid that this block declares."""
        if block in self.types:
            name, companion = self.types[block]
            outer = self.bracket[block]
            if companion and outer in self.types:
                return Place(outer, None, False, self.types[outer][0], self.bracket[outer])
            return Place(block, block, False, name, outer)
        return Place(block, None, block != -1, None, -1)

    def means(self, i, place):
        """Whether the name at i can only be the one that was declared in this place."""
        before, owner, further = ([""] * 3 + self.tokens[max(0, i - 3):i])[:-4:-1]
        if before != ".":
            return self.within(i, place.start) and (place.local or self.receiver[i] <= place.start)
        if owner == "this":
            if further == ".":
                return self.tokens[i - 4] == place.owner and self.within(i, place.start)
            return place.body is not None and self.body[i] == place.body and self.receiver[i] <= place.start
        return further != "." and owner == place.owner and self.within(i, place.known)


class Place(NamedTuple):
    start: int            # The bracket that opens the block in which the plain name is valid, or -1 for the file.
    body: int | None      # The class body, if this.name is valid.
    local: bool
    owner: str | None     # The class, as in Owner.name.
    known: int            # The block in which the class is known by its name.


def declared_places(tokens, wanted, pairs, kotlin, places):
    """Where each wanted name has the one value that its declaration gives it.

    A name with a second declaration has no such place. Neither has a parameter or a loop variable, because its
    value comes from somewhere else.
    """
    found = {name: [] for name in wanted}
    def given(names):
        for name in names:
            if name in found:
                found[name].append(None)

    for i, t in enumerate(tokens):
        before, after = tokens[i - 1] if i else "", tokens[i + 1] if i + 1 < len(tokens) else ""
        if t in found:
            block = places.bracket[i]
            if kotlin:
                value = before in {"val", "var"}
                # name: Type is a parameter, and name::member is not a declaration.
                declared = value or after == ":" and tokens[i + 2:i + 3] != [":"]
                # A constructor or function parameter can have a default, and the caller can still pass another value.
                outside = not value or block != -1 and tokens[block] == "("
            else:
                declared = after != "(" and (
                    before in {">", "]"} or IDENTIFIER.fullmatch(before) and before not in NOT_A_TYPE)
                outside = after not in {"=", ";"}
            if declared and outside:
                given([t])
            elif declared:
                found[t].append(block)
        if kotlin and t == "(" and before in {"val", "var", "for"}:
            # for (name in all) and val (first, second) = pair
            j = i + 1
            while j < pairs[i] and tokens[j] not in {"in", "for", "val", "var", "{"}:
                given([tokens[j]])
                j += 1
        if t == "-" and after == ">":
            # The parameters of a lambda expression: name -> and (first, second) ->, or { first, second -> in Kotlin.
            j = i - 2 if before == ")" else i - 1
            between = {",", ":", "?", "(", ")"} if kotlin else {","} if before == ")" else set()
            while j >= 0 and (IDENTIFIER.fullmatch(tokens[j]) or tokens[j] in between):
                given([tokens[j]])
                j -= 1
    return {name: places.declare(blocks[0]) for name, blocks in found.items()
            if len(blocks) == 1 and blocks[0] is not None}


def client_bindings(tokens, names, pairs, kotlin, places):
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
            at = i - 4 if i >= 4 and tokens[i - 3] == ":" else i - 2
            variable = tokens[at]
            receivers[variable] = kind
            if tokens[i + 1:i + 2] == ["."] and not elsewhere(tokens, at):
                for _, op, arg in chain(tokens, i + 2, pairs):
                    if op in {"create", "baseUrl"}:
                        candidates[variable] = destination(arg, kotlin)
    declared = declared_places(tokens, [k for k in candidates if writes.get(k) == 1], pairs, kotlin, places)
    return receivers, {k: (candidates[k], place) for k, place in declared.items()}


def inventory(path, source):
    lex = list(tokenize(source))
    tokens = [t.text for t in lex]
    names = imports(tokens)
    pairs = delimiters(tokens)
    kotlin = path.endswith(".kt")
    result = []
    # Only associate method names with receivers for which a Spring client type is visible.
    places = Places(tokens, pairs, kotlin)
    receivers, bases = client_bindings(tokens, names, pairs, kotlin, places)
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
        base, place = bases.get(token, ((None, None), None))
        if place and not places.means(i, place):
            base = None, None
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
