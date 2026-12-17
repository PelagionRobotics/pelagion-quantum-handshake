"""Inventory common Python declarations without importing application modules.

A name can hold different values at different moments, so the visitor keeps every value that a name may hold
at the line it reads. A destination is named only when all of them agree. Otherwise it stays unresolved, because
a check of the wrong server would pass for the right one.
"""
import ast
from collections import Counter
import re
from typing import NamedTuple

from .model import Finding, source_origin


class Symbol(NamedTuple):
    name: str
    origin: str | None = None
    env: str | None = None


UNKNOWN = Symbol("")
UNSET = Symbol("<unset>")
# The possible values of one name. None adds nothing: a call on it, or with it, reaches no server.
OPAQUE, UNBOUND, NOTHING = frozenset({UNKNOWN}), frozenset({UNSET}), frozenset()
# An object of the third class in a file has the name <3>. After a name, () stands for something that returns such
# a value when called, so the class itself is <3>(). And @ stands for something that gives such a value to a with
# statement.
ROUTERS = {"fastapi.FastAPI": "FastAPI", "fastapi.APIRouter": "FastAPI",
           "flask.Flask": "Flask", "flask.Blueprint": "Flask"}
CLIENTS = {"httpx", "httpx.Client", "httpx.AsyncClient", "requests", "requests.Session",
           "requests.sessions.Session"}
VERBS = {"get", "post", "put", "patch", "delete", "head", "options"}
DJANGO = {"django.urls.path", "django.urls.re_path"}
GETENV = {"os.getenv", "os.environ.get"}
BASE_URL = {"base_url", "_base_url"}
# Decorators that leave the returned value as it is.
MANAGERS, PROPERTIES = {"contextmanager", "asynccontextmanager"}, {"property", "cached_property"}
TRANSPARENT = MANAGERS | PROPERTIES | {"staticmethod", "classmethod", "abstractmethod", "cache", "lru_cache",
                                       "final", "override"}
# Real files settle after three or four passes and a small part of these steps. A file that needs more is
# reported as incomplete, so that no file can keep the scan busy.
MAX_PASSES, MAX_STEPS = 20, 50_000_000


def dotted(names):
    """The names with every package and module on the way to them."""
    return {".".join(parts[:n]) for parts in (name.split(".") for name in names) for n in range(1, len(parts) + 1)}


RECOGNIZED = dotted({*ROUTERS, *DJANGO, *GETENV, "django.urls.include",
                     *(f"{client}.{op}" for client in CLIENTS for op in VERBS | {"request"})})


def either(*sets):
    """The values of all sets. Two different destinations for one kind of value count as an unknown one, because
    a request could go to either of them. So a set stays small, however often a name is assigned."""
    merged = frozenset().union(*sets)
    if len(merged) < 2:    # The usual case, which needs no counting.
        return merged
    kinds = Counter(value.name for value in merged)
    if len(kinds) == len(merged):
        return merged
    return frozenset(value if kinds[value.name] == 1 else Symbol(value.name) for value in merged)


def kept(values):
    """What is followed into an attribute or out of a function: clients, and the objects that can have one."""
    return frozenset(value if value.name.rstrip("()@") in CLIENTS or value.name.startswith("<") else UNKNOWN
                     for value in values)


def kinds(values):
    """The kinds of client and object among the values, without their destinations."""
    return frozenset(Symbol(value.name) for value in kept(values) if value.name)


def result(function):
    """What a call of this value returns."""
    return function._replace(name=function.name[:-2]) if function.name.endswith("()") else UNKNOWN


class TooManySteps(Exception):
    pass


def literal(node):
    return node.value if isinstance(node, ast.Constant) and isinstance(node.value, str) else None


def beginning(node):
    """The text that a value certainly begins with, as in f"/users/{number}" or "/users/" + number."""
    while True:
        if isinstance(node, ast.JoinedStr) and node.values:
            node = node.values[0]
        elif isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Add, ast.Mod)):
            node = node.left
        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "format":
            node = node.func.value
        else:
            return literal(node)


def argument(call, pos, name):
    return next((kw.value for kw in call.keywords if kw.arg == name),
                call.args[pos] if pos is not None and len(call.args) > pos else None)


class Scope:
    """The names of one module, class, function or comprehension."""

    def __init__(self, parent=None, kind="module", later=False):
        self.parent, self.kind = parent, kind
        self.name = ""        # Of a class, as in <3>.
        self.later = later    # The body runs at a time of its own and not where it is written.
        self.bound = set()    # The names that belong to this scope.
        self.declared = {}    # The names that a global or nonlocal statement gives to another scope.
        self.loose = set()    # The names that can change at a moment the visitor does not follow.
        self.every = {}       # All values that each name ever holds.
        self.start()

    def start(self):
        self.env, self.live = {}, True
        self.log = []         # Each assignment in order, so that a block knows what it changed.
        self.breaks = []      # For each enclosing loop, the states in which a break leaves it.


class Family:
    """The attributes of a class in this file and of all classes that are related to it, for all their objects.

    It does not follow the order in which methods run, so an attribute has every value that anything gives it.
    """

    def __init__(self):
        self.names = set()      # The attributes that something in this file sets.
        self.start()
        self.bases = NOTHING    # The base classes from outside this file.
        self.fields = False     # A decorator or a base class can turn annotated names into parameters.
        self.joined = None      # The family that took this one in.

    def start(self):
        self.held = {}          # By attribute, the values that this file gives it,
        self.hints = {}         # and the kinds of client that an annotation or a call shows for it.
        self.given = {}         # By function and parameter, the kinds of client that calls hand over.


class Visitor(ast.NodeVisitor):
    def __init__(self, path, modules=None, recognized=RECOGNIZED):
        self.path = path
        self.modules = modules or {}
        self.recognized = recognized
        self.findings = []
        self.settled = self.changed = False
        self.steps = 0
        self.rebased = False  # Something in this file sets the base_url of a client.
        self.touched = False  # Something sets the base_url of an object that is not followed.
        self.shared = False   # A client can also be such an object, because it is more than a followed name.
        self.unfilled = False # An annotation names a client for an attribute that has had no value so far,
        self.hinted = False   # and nothing else in this file gives it one, so the annotation counts.
        self.scope = Scope()
        self.scopes, self.looped = {}, {}
        self.imports = {}     # The original name of everything that an import statement brings in.
        self.families = {}    # By the name of each class, as in <3>.
        # What the file sets on objects that are not followed. The hints are the kinds of client that any object
        # in this file keeps in such an attribute.
        self.strays = Family()

    def visit_Module(self, node):
        # A function can read a name that a later line sets, and a loop starts again with the values of its end.
        # So the file is read until nothing new turns up. The first pass only learns which names belong where.
        module = self.scope
        for turn in range(MAX_PASSES):
            self.findings, self.changed, self.unfilled = [], False, False
            module.start()
            try:
                self.block(node.body)
            except TooManySteps:
                return
            if turn == 0:
                for scope in (module, *self.scopes.values()):
                    scope.every.clear()
                for family in (self.strays, *self.families.values()):
                    family.start()
                self.rebased = self.touched = self.shared = False
            elif not self.changed:
                if self.hinted or not self.unfilled:
                    self.settled = True
                    return
                self.hinted = True

    def spend(self, steps):
        self.steps += steps
        if self.steps > MAX_STEPS:
            raise TooManySteps

    def results(self):
        """The findings. An interrupted reading can have missed a destination, so it names none."""
        return self.findings if self.settled else [
            Finding(f.file, f.line, f.kind, f.framework, f.declaration, f.path_fragment) for f in self.findings]

    # Names

    def lookup(self, name):
        found = self.modules.get(name)
        return found or (Symbol(name) if name in self.recognized else UNKNOWN)

    def read(self, name):
        """Every value that the name may hold where it is read."""
        scope, now, values = self.scope, True, NOTHING
        while scope:
            self.spend(1)
            if name in scope.declared:
                holder = scope.declared[name]
                return either(values, holder.every.get(name, NOTHING) if holder and name in holder.bound else OPAQUE)
            if name in scope.bound:
                # Code that runs later can meet any value that the name ever holds.
                follow = now and name not in scope.loose
                held = scope.env.get(name, UNBOUND) if follow else scope.every.get(name, NOTHING)
                values = either(values, held - UNBOUND)
                # An unset name is an error, except in a class body, which then goes straight to the module.
                if scope.kind != "class" or follow and UNSET not in held:
                    return values
                while scope.parent:
                    now = now and not scope.later
                    scope = scope.parent
                continue
            now = now and not scope.later
            scope = scope.parent
            while scope and scope.kind == "class":
                scope = scope.parent
        return either(values, OPAQUE)

    def outside(self, node):
        """The original name of something from outside this file, as in functools.cache. Otherwise an empty text."""
        if isinstance(node, ast.Attribute):
            return node.attr if self.outside(node.value) else ""
        name, scope = getattr(node, "id", ""), self.scope
        if name in self.imports:
            return self.imports[name]
        while scope and name not in scope.bound:
            scope = scope.parent
        return "" if scope else name    # What is not bound is a builtin.

    def bind(self, name, values, scope=None):
        scope = scope or self.scope
        if name in scope.declared:
            scope = scope.declared[name]
            if scope is None:
                return
            self.loosen(scope, name)
        scope.bound.add(name)
        scope.env[name] = values
        scope.log.append((name, values))
        self.widen(scope.every, name, values - UNBOUND)

    def widen(self, table, name, values):
        before = table.get(name, NOTHING)
        table[name] = either(before, values)
        self.spend(len(table[name]))
        if table[name] != before:
            self.changed = True

    def loosen(self, scope, name):
        if name not in scope.loose:
            scope.loose.add(name)
            self.changed = True

    def visit_Name(self, node):
        # The stores that no other method handles: loop variables, unpacking, augmented assignment.
        if isinstance(node.ctx, ast.Store):
            self.bind(node.id, OPAQUE)
        elif isinstance(node.ctx, ast.Del):
            self.bind(node.id, UNBOUND)
        else:
            self.share(self.read(node.id))

    def visit_Global(self, node):
        module = self.scope
        while module.parent:
            module = module.parent
        if module is not self.scope:
            self.scope.declared.update(dict.fromkeys(node.names, module))

    def visit_Nonlocal(self, node):
        for name in node.names:
            holder = self.scope.parent
            while holder and (holder.kind != "function" or name not in holder.bound):
                holder = holder.parent
            self.scope.declared[name] = holder

    # Values

    def values(self, node):
        """Every value that the expression may have."""
        if isinstance(node, ast.Constant):
            if node.value is None:
                return NOTHING
            raw = literal(node)
            return OPAQUE if raw is None else frozenset({Symbol("", source_origin(raw))})
        if isinstance(node, ast.Name):
            return self.read(node.id)
        if isinstance(node, (ast.NamedExpr, ast.Await)):
            return self.values(node.value)
        if isinstance(node, ast.IfExp):
            return either(self.values(node.body), self.values(node.orelse))
        if isinstance(node, ast.BoolOp):
            return either(*map(self.values, node.values))
        if isinstance(node, ast.Attribute):
            owners = self.values(node.value)
            self.spend(10 * len(owners))
            return either(*(self.attribute(owner, node.attr) for owner in owners))
        if isinstance(node, ast.Subscript):
            return frozenset(self.environment(node.slice) if owner.name == "os.environ" else UNKNOWN
                             for owner in self.values(node.value))
        if isinstance(node, ast.Call):
            return either(*(self.returned(node, factory) for factory in self.values(node.func)))
        if isinstance(node, ast.Lambda) and node in self.scopes:
            return self.made(node)
        return OPAQUE

    def environment(self, node):
        key = literal(node)
        return Symbol("", None, key) if key and re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", key) else UNKNOWN

    def returned(self, call, function):
        factory = function.name
        if factory.endswith("()"):
            made = {result(function)}
            # A class with a method __new__ can return any object.
            return made | OPAQUE if factory[:-2] in self.families and "__new__" in self.family(factory[:-2]).names \
                else made
        if not factory and isinstance(call.func, ast.Name):
            if call.func.id == "super" and not call.args:
                return self.parents()
            name = literal(call.args[1]) if call.func.id == "getattr" and len(call.args) > 1 else None
            if name:
                found = [self.attribute(owner, name) for owner in self.values(call.args[0])]
                return either(*found, *map(self.values, call.args[2:]))
        if factory in GETENV:
            return {self.environment(argument(call, 0, "key"))}
        if factory in ROUTERS:
            return {Symbol(factory)}
        if factory in CLIENTS - {"httpx", "requests"}:
            moved = self.rebased or self.touched and self.shared
            bases = OPAQUE if moved else self.values(argument(call, None, "base_url")) or OPAQUE
            return {Symbol(factory, *self.address(base)) for base in bases}
        return OPAQUE

    @staticmethod
    def address(symbol):
        return (None, None) if symbol.name else (symbol.origin, symbol.env)

    # Attributes

    def family(self, name):
        family = self.families[name]
        while family.joined:
            family = family.joined
        return family

    def attribute(self, owner, name):
        """Every value that this attribute of the owner may have."""
        followed = owner.name.removesuffix("()")
        if followed not in self.families:
            known = self.lookup(f"{owner.name}.{name}") if owner.name else UNKNOWN
            return {known} if known != UNKNOWN else OPAQUE | self.strays.hints.get(name, NOTHING)
        family = self.family(followed)
        # None stands for an attribute whose name is not written in the source.
        found = [part.held.get(key, NOTHING) for part in (family, self.strays) for key in (name, None)]
        if name not in family.names:
            found.extend([OPAQUE, *(self.attribute(base, name) for base in family.bases if base.name)])
        return self.hint(either(*found), family.hints.get(name, NOTHING))

    def hint(self, values, hints):
        """Add what an annotation or a call says, where the source does not show the value."""
        if hints and not values:
            self.unfilled = True
        return either(values, hints) if UNKNOWN in values or self.hinted and not values else values

    def annotated(self, node):
        """The kinds of client or object that an annotation names, without a destination."""
        if isinstance(node, ast.BinOp):
            return either(self.annotated(node.left), self.annotated(node.right))
        if isinstance(node, ast.Subscript):
            if getattr(node.value, "attr", getattr(node.value, "id", "")) not in {
                    "Annotated", "ClassVar", "Final", "Optional", "Union"}:
                return NOTHING
            return either(*map(self.annotated, getattr(node.slice, "elts", [node.slice])))
        if literal(node):
            try:
                return self.annotated(ast.parse(node.value.strip(), mode="eval").body)
            except (SyntaxError, ValueError, MemoryError):
                return NOTHING
        return frozenset(Symbol(value.name.removesuffix("()")) for value in self.values(node) if value.name)

    def keep(self, owners, name, values):
        """An attribute of these objects gets a value. Other code can then reach a client there."""
        values = kept(values)
        self.share(values)
        for owner in owners:
            followed = owner.name.removesuffix("()")
            family = self.family(followed) if followed in self.families else self.strays
            if name not in family.names:
                family.names.add(name)
                self.changed = True
            self.widen(family.held, name, values)
        self.widen(self.strays.hints, name, kinds(values))

    def declare(self, owners, name, values):
        for owner in owners:
            followed = owner.name.removesuffix("()")
            if followed in self.families:
                self.widen(self.family(followed).hints, name, kinds(values))
        self.widen(self.strays.hints, name, kinds(values))

    def store(self, target, values):
        if isinstance(target, ast.Name):
            self.bind(target.id, values)
            return
        if target.attr in BASE_URL:
            self.rebase(target.value)
        # A new __dict__ or __class__ changes all attributes.
        self.keep(self.values(target.value), None if target.attr in {"__dict__", "__class__"} else target.attr, values)
        if not isinstance(target.value, ast.Name):
            self.visit(target.value)

    def parents(self):
        """What super() stands for: an object of the same class, or of a base class from outside this file."""
        scope = self.scope
        while scope and scope.kind != "class":
            scope = scope.parent
        return {Symbol(scope.name), *self.family(scope.name).bases} if scope else OPAQUE

    # Control flow

    def block(self, statements):
        for statement in statements:
            self.visit(statement)

    def state(self):
        self.spend(1 + len(self.scope.env) // 8)    # Copying is faster than the steps counted elsewhere.
        return self.scope.env.copy(), self.scope.live

    def resume(self, state):
        self.scope.env, self.scope.live = state[0].copy(), state[1]

    def merge(self, states, mark):
        """Go on with everything that the live states allow. Only names assigned since the mark can differ."""
        scope = self.scope
        live = [env for env, alive in states if alive]
        scope.live = bool(live)
        if live:
            scope.env = live[0].copy()
            names = {name for name, _ in scope.log[mark:]}
            self.spend(len(scope.log) - mark + len(names) * len(live))
            for name in names:
                scope.env[name] = either(*(env.get(name, UNBOUND) for env in live))

    def since(self, before, mark):
        """The state of a block that stopped at any point after the mark."""
        env = before[0].copy()
        self.spend(len(self.scope.log) - mark)
        for name, values in self.scope.log[mark:]:
            env[name] = either(env.get(name, UNBOUND), values)
        return env, before[1]

    def visit_If(self, node):
        mark, ends = len(self.scope.log), []
        while True:
            self.visit(node.test)
            before = self.state()
            self.block(node.body)
            ends.append(self.state())
            self.resume(before)
            if len(node.orelse) != 1 or not isinstance(node.orelse[0], ast.If):
                break
            node = node.orelse[0]
        self.block(node.orelse)
        self.merge([*ends, self.state()], mark)

    def visit_For(self, node):
        self.visit(node.iter)
        self.loop(node)

    visit_AsyncFor = visit_For

    def visit_While(self, node):
        self.loop(node, endless=isinstance(node.test, ast.Constant) and bool(node.test.value))

    def loop(self, node, endless=False):
        scope, mark = self.scope, len(self.scope.log)
        # The last turn may also have deleted a name. That only matters in a class body, see read().
        gone = UNBOUND if scope.kind == "class" else NOTHING
        for name in self.looped.get(node, ()):
            scope.env[name] = either(scope.env.get(name, UNBOUND), scope.every.get(name, NOTHING), gone)
        if isinstance(node, ast.While):
            self.visit(node.test)
        before = self.state()
        if not isinstance(node, ast.While):
            self.visit(node.target)
        scope.breaks.append([])
        self.block(node.body)
        self.looped[node] = {name for name, _ in scope.log[mark:]}
        left = scope.breaks.pop()
        self.resume(before)
        self.block(node.orelse)
        self.merge(left if endless else [self.state(), *left], mark)

    def visit_Break(self, node):
        if self.scope.breaks:
            self.scope.breaks[-1].append(self.state())
        self.scope.live = False

    def visit_Continue(self, node):
        self.scope.live = False

    def visit_Return(self, node):
        self.generic_visit(node)
        if node.value:
            self.give("return", self.values(node.value))
        self.scope.live = False

    def visit_Yield(self, node):
        self.generic_visit(node)
        self.give("yield", self.values(node.value) if node.value else NOTHING)

    def visit_Raise(self, node):
        self.generic_visit(node)
        self.scope.live = False

    def give(self, how, values):
        # No variable has the name of a keyword, so these values have their own place among the others.
        self.share(kept(values))
        self.widen(self.scope.every, how, values)

    def visit_Try(self, node, several=False):
        scope, before, mark = self.scope, self.state(), len(self.scope.log)
        left = scope.breaks[-1] if scope.breaks else []
        first = len(left)
        self.block(node.body)
        stopped = self.since(before, mark)
        self.block(node.orelse)
        ends = [self.state()]
        for handler in node.handlers:
            self.resume(stopped)
            self.visit(handler)
            ends.append(self.state())
            if several:
                stopped = self.since(before, mark)
        self.merge(ends, mark)
        if node.finalbody:
            # This block also runs after an exception or a break. What follows it only sees the regular ways out.
            regular, leaving = self.state(), left[first:]
            self.resume(self.since(before, mark))
            late = len(scope.log)
            self.block(node.finalbody)
            last, alive = self.state()
            self.resume((regular[0], regular[1] and alive))
            for name in {name for name, _ in scope.log[late:]}:
                for env in (scope.env, *(env for env, _ in leaving)):
                    env[name] = last.get(name, UNBOUND)

    def visit_TryStar(self, node):
        self.visit_Try(node, several=True)    # More than one except* block can run.

    def visit_ExceptHandler(self, node):
        if node.type:
            self.visit(node.type)
        if node.name:
            self.bind(node.name, OPAQUE)
        self.block(node.body)
        if node.name:
            self.bind(node.name, UNBOUND)

    def visit_With(self, node):
        started = None
        strict = True
        for item in node.items:
            self.visit(item.context_expr)
            manager = self.values(item.context_expr)
            strict = strict and bool(manager) and {symbol.name for symbol in manager} <= CLIENTS
            if isinstance(item.optional_vars, (ast.Name, ast.Attribute)):
                self.store(item.optional_vars, either(*map(self.entered, manager)))
            elif item.optional_vars:
                self.visit(item.optional_vars)
            started = started or (self.state(), len(self.scope.log))
        self.block(node.body)
        if not strict:
            # The manager may swallow an exception, as contextlib.suppress does. Then part of the block did not run.
            self.merge([self.state(), self.since(*started)], started[1])

    visit_AsyncWith = visit_With

    def entered(self, manager):
        """What a with statement gets from this value."""
        if manager.name.endswith("@"):
            return {manager._replace(name=manager.name[:-1])}
        if manager.name in self.families:
            names = {"__enter__", "__aenter__"} & self.family(manager.name).names
            if names:
                return either(*({result(function)} for name in names for function in self.attribute(manager, name)))
        return {manager}

    def visit_Match(self, node):
        self.visit(node.subject)
        mark, ends = len(self.scope.log), []
        for case in node.cases:
            before = self.state()
            self.visit(case.pattern)
            if case.guard:
                self.visit(case.guard)
            tried = self.state()
            self.block(case.body)
            ends.append(self.state())
            # A pattern that does not fit may already have assigned some of its names.
            self.merge([before, tried], mark)
            if isinstance(case.pattern, ast.MatchAs) and case.pattern.pattern is None and case.guard is None:
                self.scope.live = False
        self.merge([*ends, self.state()], mark)

    def visit_MatchAs(self, node):
        self.generic_visit(node)
        if node.name:
            self.bind(node.name, OPAQUE)

    visit_MatchStar = visit_MatchAs

    def visit_MatchMapping(self, node):
        self.generic_visit(node)
        if node.rest:
            self.bind(node.rest, OPAQUE)

    # Assignments

    def visit_Import(self, node):
        for alias in node.names:
            name = alias.name if alias.asname else alias.name.split(".")[0]
            self.imports[alias.asname or name] = name.rpartition(".")[2]
            self.bind(alias.asname or name, frozenset({self.lookup(name)}))

    def visit_ImportFrom(self, node):
        if node.level:
            parts = self.path.split("/")[:-1]
            prefix = ".".join(parts[:max(0, len(parts) - node.level + 1)])
            module = ".".join(part for part in (prefix, node.module) if part)
        else:
            module = node.module or ""
        for alias in node.names:
            if alias.name == "*":
                # It may replace any name that is already there.
                self.spend(len(self.scope.env))
                for name, values in list(self.scope.env.items()):
                    if UNKNOWN not in values:
                        self.bind(name, either(values, OPAQUE))
            else:
                self.imports[alias.asname or alias.name] = alias.name
                self.bind(alias.asname or alias.name, frozenset({
                    self.lookup(".".join(x for x in (module, alias.name) if x))}))

    def pairs(self, target, value):
        """Each target with the values it receives, or with None where they are not followed."""
        if isinstance(target, (ast.Name, ast.Attribute)):
            yield target, self.values(value)
        elif (isinstance(target, (ast.Tuple, ast.List)) and isinstance(value, (ast.Tuple, ast.List))
                and len(target.elts) == len(value.elts)
                and not any(isinstance(item, ast.Starred) for item in (*target.elts, *value.elts))):
            for part, item in zip(target.elts, value.elts):
                yield from self.pairs(part, item)
        else:
            yield target, None

    def visit_Assign(self, node):
        self.visit(node.value)
        if len(node.targets) > 1:
            self.share(self.values(node.value))
        # Python reads the whole right side before it assigns anything.
        for target, values in [pair for target in node.targets for pair in self.pairs(target, node.value)]:
            if values is None:
                self.visit(target)
            else:
                self.store(target, values)

    def visit_AnnAssign(self, node):
        hints = self.annotated(node.annotation)
        values = self.values(node.value) if node.value else NOTHING
        if isinstance(node.target, ast.Attribute):
            self.declare(self.values(node.target.value), node.target.attr, hints)
        elif isinstance(node.target, ast.Name) and self.scope.kind == "class":
            owner = {Symbol(self.scope.name)}
            self.declare(owner, node.target.id, hints)
            if self.family(self.scope.name).fields:
                # The caller can give another value, as for a field of a data class.
                values = either(OPAQUE, kinds(values))
                self.keep(owner, node.target.id, values)
        elif UNKNOWN in values:
            values = either(values, hints)
        if node.value:
            self.visit(node.value)
            if isinstance(node.target, (ast.Name, ast.Attribute)):
                self.store(node.target, values)
            else:
                self.visit(node.target)

    def visit_AugAssign(self, node):
        self.visit(node.value)
        self.visit(node.target)

    def visit_NamedExpr(self, node):
        self.visit(node.value)
        self.share(self.values(node.value))
        scope = self.scope
        while scope.kind == "comprehension":
            scope = scope.parent
        self.bind(node.target.id, self.values(node.value), scope)
        # It may sit in a part of the expression that does not run, or runs more than once.
        self.loosen(scope.declared.get(node.target.id) or scope, node.target.id)

    def visit_Attribute(self, node):
        if not isinstance(node.ctx, ast.Load):
            self.store(node, NOTHING if isinstance(node.ctx, ast.Del) else OPAQUE)
            return
        if node.attr == "__dict__":
            self.keep(self.values(node.value), None, OPAQUE)
        # client.get does not hand the client to anything else.
        if not isinstance(node.value, ast.Name):
            self.visit(node.value)

    def share(self, values):
        if any(value.name in CLIENTS and value[1:] != (None, None) for value in values):
            self.note("shared")

    def rebase(self, node):
        """Something sets the base_url of this object. A client can have more than one name, so this counts for all."""
        for value in self.values(node):
            if value.name in CLIENTS:
                self.note("rebased")
            elif value.name not in self.families:    # An object of a class in this file is no followed client.
                self.note("touched")

    def note(self, what):
        if not getattr(self, what):
            setattr(self, what, True)
            self.changed = True

    # Scopes

    def enter(self, node, kind, later=False):
        if node not in self.scopes:
            self.scopes[node] = Scope(self.scope, kind, later)
        outer, self.scope = self.scope, self.scopes[node]
        self.scope.start()
        return outer

    def function(self, node, body, owner=NOTHING):
        args, name = node.args, getattr(node, "name", "")
        given = self.family(self.scope.name).given if self.scope.kind == "class" else self.strays.given
        ordered, params = [*args.posonlyargs, *args.args], {}
        defaults = [None] * (len(ordered) - len(args.defaults)) + args.defaults + args.kw_defaults
        # The place of each parameter in a call. The object itself is not part of the call.
        places = [*range(-bool(owner), len(ordered) - bool(owner)), *[None] * len(args.kwonlyargs)]
        for place, param, default in zip(places, [*ordered, *args.kwonlyargs], defaults):
            # An annotation, a call or a default tells what kind of client arrives, but not which server it asks.
            shown = [given.get((name, key), NOTHING) for key in (place, param.arg)]
            if default:
                self.visit(default)
                shown.append(kinds(self.values(default)))
            params[param.arg] = owner if place == -1 else self.annotated(param.annotation) or either(OPAQUE, *shown)
        outer = self.enter(node, "function", later=True)
        for param in (args.vararg, args.kwarg):
            if param:
                self.bind(param.arg, OPAQUE)
        for param, values in params.items():
            self.bind(param, values)
        self.block(body)
        if isinstance(node, ast.Lambda):
            self.give("return", self.values(node.body))
        self.scope = outer

    def visit_FunctionDef(self, node):
        marks = set()
        for decorator in node.decorator_list:
            self.visit(decorator)
            marks.add(self.outside(decorator.func if isinstance(decorator, ast.Call) else decorator))
        owner = NOTHING
        if self.scope.kind == "class" and "staticmethod" not in marks:
            owner = {Symbol(self.scope.name + ("()" if "classmethod" in marks else ""))}
        self.function(node, node.body, owner)
        self.bind(node.name, self.made(node, marks))

    visit_AsyncFunctionDef = visit_FunctionDef

    def made(self, node, marks=frozenset()):
        """The function as a value, which shows the clients that it returns."""
        every, manager = self.scopes[node].every, bool(marks & MANAGERS)
        values = every.get("yield" if manager else "return", OPAQUE)
        if getattr(node, "returns", None):
            values = self.hint(values, self.annotated(node.returns))
        values = kept(values)
        if marks - TRANSPARENT:
            values = either(OPAQUE, kinds(values))
        if marks & PROPERTIES:
            return values
        # A function that returns another function is not followed any further.
        return frozenset(value._replace(name=value.name + ("@()" if manager else "()"))
                         if value.name and not value.name.endswith(")") else UNKNOWN for value in values)

    def visit_Lambda(self, node):
        self.function(node, [node.body])

    def visit_ClassDef(self, node):
        for part in (*node.decorator_list, *node.bases, *node.keywords):
            self.visit(part)
        bases = [base.value if isinstance(base, ast.Subscript) else base for base in node.bases]
        related = [value for base in bases for value in self.values(base)]
        # A base that this file finds in its own way can be any class of the file.
        hidden = any(UNKNOWN in self.values(base) and not self.outside(base) for base in bases)
        outer = self.enter(node, "class")
        scope = self.scope
        if not scope.name:
            scope.name = f"<{len(self.families) + 1}>"
            self.families[scope.name] = Family()
        self.join(scope.name, related, bool(node.decorator_list or node.keywords), hidden)
        self.block(node.body)
        for name, values in scope.every.items():
            self.keep({Symbol(scope.name)}, name, values)
        if {"__getattribute__", "__getattr__"} & scope.every.keys():
            self.keep({Symbol(scope.name)}, None, OPAQUE)
        self.scope = outer
        own = Symbol(scope.name + "()")
        # A decorator can put something else in place of the class, and a metaclass in place of its objects.
        self.bind(node.name, frozenset({own, UNKNOWN} if node.decorator_list or node.keywords else {own}))

    def join(self, name, bases, fields, hidden):
        """Related classes in this file share their attributes, because any method can meet an object of each."""
        family, others = self.family(name), [self.strays] if hidden else []
        for base in bases:
            followed = base.name.removesuffix("()")
            if followed in self.families:
                others.append(self.family(followed))
                continue
            if base.name not in CLIENTS:
                fields = True
            if Symbol(base.name) not in family.bases:
                family.bases |= {Symbol(base.name)}
                self.changed = True
        for other in others:
            if family is self.strays:
                family, other = other, family
            if other is not family:
                family.joined = other
                other.names |= family.names
                family, self.changed = other, True
        if fields and not family.fields:
            family.fields = self.changed = True

    def visit_ListComp(self, node):
        self.visit(node.generators[0].iter)
        outer = self.enter(node, "comprehension", later=isinstance(node, ast.GeneratorExp))
        for number, part in enumerate(node.generators):
            if number:
                self.visit(part.iter)
            self.visit(part.target)
            self.block(part.ifs)
        self.block([node.key, node.value] if isinstance(node, ast.DictComp) else [node.elt])
        self.scope = outer

    visit_SetComp = visit_DictComp = visit_GeneratorExp = visit_ListComp

    # Declarations

    def visit_Call(self, node):
        names = {symbol.name for symbol in self.values(node.func)}
        for name in sorted(names & DJANGO):
            view = argument(node, 1, "view")
            if not (isinstance(view, ast.Call)
                    and "django.urls.include" in {symbol.name for symbol in self.values(view.func)}):
                self.route(node, "Django", name.rsplit(".", 1)[-1],
                           argument(node, 0, "regex" if name.endswith("re_path") else "route"))
        owners = self.values(node.func.value) if isinstance(node.func, ast.Attribute) else OPAQUE
        if isinstance(node.func, ast.Attribute):
            op = node.func.attr
            for framework in sorted({ROUTERS[owner.name] for owner in owners if owner.name in ROUTERS}):
                if op in VERBS | {"route", "api_route", "add_api_route", "add_url_rule"}:
                    self.route(node, framework, op, argument(node, 0, "rule" if framework == "Flask" else "path"))
        calls = {(namespace.split(".")[0], op) for namespace, _, op in (name.rpartition(".") for name in names)
                 if namespace in CLIENTS and op in VERBS | {"request"}}
        for framework, op in sorted(calls):
            origin, env = self.destination(argument(node, 1 if op == "request" else 0, "url"), owners)
            self.findings.append(Finding(self.path, node.lineno, "outbound", framework, op,
                                         origin=origin, env_key=env))
        self.hand_over(node)
        self.attributes_by_name(node)
        self.generic_visit(node)

    def hand_over(self, call):
        """A client that goes into a call turns up again as a parameter, or as an attribute of the new object.
        Code elsewhere can call the same function with another client, so this only tells the kind."""
        places = [(keyword.arg, keyword.value) for keyword in call.keywords if keyword.arg]
        for place, value in enumerate(call.args):
            if isinstance(value, ast.Starred):
                break
            places.append((place, value))
        handed = [(place, kinds(self.values(value))) for place, value in places]
        handed = [(place, values) for place, values in handed if values]
        if not handed:
            return
        made = [self.family(value.name[:-2]) for value in self.values(call.func) if value.name[:-2] in self.families]
        functions = [(family, "__init__", 0) for family in made]
        if isinstance(call.func, ast.Name):
            functions.append((self.strays, call.func.id, 0))
        elif isinstance(call.func, ast.Attribute):
            for owner in self.values(call.func.value):
                followed = owner.name.removesuffix("()")
                if followed in self.families:
                    # In Api.send(api, client) the first value is the object itself, but not if send is a class method.
                    shifts = {0} if followed == owner.name else {0, 1}
                    functions.extend((self.family(followed), call.func.attr, shift) for shift in shifts)
        for place, values in handed:
            if isinstance(place, str):
                for family in made or [self.strays]:
                    self.widen(family.hints, place, values)
            for family, name, shift in functions:
                self.widen(family.given, (name, place if isinstance(place, str) else place - shift), values)

    def attributes_by_name(self, node):
        called, args = getattr(node.func, "id", getattr(node.func, "attr", "")), node.args
        if called == "__setattr__" and len(args) == 2 and isinstance(node.func, ast.Attribute):
            args = [node.func.value, *args]    # thing.__setattr__(name, value)
        if called not in {"setattr", "__setattr__", "vars"} or not args:
            return
        name = literal(args[1]) if len(args) == 3 else None
        if called != "vars" and (name is None or name in BASE_URL):
            self.rebase(args[0])
        self.keep(self.values(args[0]), name, self.values(args[2]) if len(args) == 3 else OPAQUE)

    def destination(self, node, owners):
        """Where a request goes, if every possible value agrees."""
        raw, path = literal(node), (beginning(node) or "").startswith("/")
        if not (beginning(node) or "").startswith("//") and (path or raw is not None and ":" not in raw.split("/")[0]):
            found = {(owner.origin, owner.env) for owner in owners}
        else:
            found = {self.address(value) for value in self.values(node)}
        return found.pop() if len(found) == 1 else (None, None)

    def route(self, node, framework, op, path):
        self.findings.append(Finding(self.path, node.lineno, "route", framework, op,
                                     path_fragment=literal(path)))


def exported_routers(path, tree):
    visitor = Visitor(path)
    assigned = set()
    for statement in tree.body:
        if isinstance(statement, (ast.Import, ast.ImportFrom, ast.Assign, ast.AnnAssign)):
            try:
                visitor.visit(statement)
            except TooManySteps:
                return {}    # The reading of the whole file stops as well, and the scan reports that.
        if isinstance(statement, ast.Assign):
            assigned.update(t.id for t in statement.targets if isinstance(t, ast.Name))
        elif isinstance(statement, ast.AnnAssign) and isinstance(statement.target, ast.Name):
            assigned.add(statement.target.id)
    routers = {name: [s for s in visitor.scope.env.get(name, ()) if s.name in ROUTERS] for name in assigned}
    return {name: found[0] for name, found in routers.items() if len(found) == 1}
