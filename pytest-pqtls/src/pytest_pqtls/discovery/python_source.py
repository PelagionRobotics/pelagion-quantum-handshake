"""Inventory common Python declarations without importing application modules."""
import ast
import re
from typing import NamedTuple

from .model import Finding, source_origin


class Symbol(NamedTuple):
    name: str
    origin: str | None = None
    env: str | None = None


UNKNOWN = Symbol("")
ROUTERS = {"fastapi.FastAPI": "FastAPI", "fastapi.APIRouter": "FastAPI",
           "flask.Flask": "Flask", "flask.Blueprint": "Flask"}
CLIENTS = {"httpx", "httpx.Client", "httpx.AsyncClient", "requests", "requests.Session",
           "requests.sessions.Session"}
VERBS = {"get", "post", "put", "patch", "delete", "head", "options"}


def literal(node):
    return node.value if isinstance(node, ast.Constant) and isinstance(node.value, str) else None


def argument(call, pos, name):
    return next((kw.value for kw in call.keywords if kw.arg == name),
                call.args[pos] if pos is not None and len(call.args) > pos else None)


class Visitor(ast.NodeVisitor):
    def __init__(self, path, modules=None):
        self.path = path
        self.symbols = {}
        self.modules = modules or {}
        self.findings = []

    def symbol(self, node):
        if isinstance(node, ast.Name):
            return self.symbols.get(node.id, UNKNOWN)
        if isinstance(node, ast.Attribute):
            parent = self.symbol(node.value)
            return self.lookup(parent.name + "." + node.attr) if parent.name else UNKNOWN
        if isinstance(node, ast.Call):
            factory = self.symbol(node.func)
            if factory.name in ROUTERS:
                return factory
            if factory.name in CLIENTS - {"httpx", "requests"}:
                base = argument(node, None, "base_url")
                endpoint = self.destination(base)
                return Symbol(factory.name, *endpoint)
        return UNKNOWN

    def lookup(self, name):
        return self.modules.get(name, Symbol(name))

    def destination(self, node):
        raw = literal(node)
        if raw is not None:
            return source_origin(raw), None
        if isinstance(node, ast.Name):
            symbol = self.symbol(node)
            return symbol.origin, symbol.env
        key = None
        if isinstance(node, ast.Subscript) and self.symbol(node.value).name == "os.environ":
            key = literal(node.slice)
        if isinstance(node, ast.Call) and self.symbol(node.func).name in {"os.getenv", "os.environ.get"}:
            key = literal(argument(node, 0, "key"))
        return None, key if key and re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", key) else None

    def visit_Import(self, node):
        for alias in node.names:
            name = alias.name if alias.asname else alias.name.split(".")[0]
            self.symbols[alias.asname or name] = self.lookup(name)

    def visit_ImportFrom(self, node):
        if node.level:
            parts = self.path.split("/")[:-1]
            prefix = ".".join(parts[:max(0, len(parts) - node.level + 1)])
            module = ".".join(part for part in (prefix, node.module) if part)
        else:
            module = node.module or ""
        for alias in node.names:
            self.symbols[alias.asname or alias.name] = self.lookup(
                ".".join(x for x in (module, alias.name) if x))

    def bind(self, target, value):
        if isinstance(target, ast.Name):
            symbol = self.symbol(value)
            if symbol == UNKNOWN:
                symbol = Symbol("", *self.destination(value))
            self.symbols[target.id] = symbol

    def visit_Assign(self, node):
        self.visit(node.value)
        for target in node.targets:
            self.bind(target, node.value)

    def visit_AnnAssign(self, node):
        if node.value:
            self.visit(node.value)
            self.bind(node.target, node.value)

    def visit_With(self, node):
        saved = self.symbols.copy()
        for item in node.items:
            self.visit(item.context_expr)
            if item.optional_vars:
                self.bind(item.optional_vars, item.context_expr)
        for statement in node.body:
            self.visit(statement)
        self.symbols = saved

    visit_AsyncWith = visit_With

    def visit_FunctionDef(self, node):
        for decorator in node.decorator_list:
            self.visit(decorator)
        saved = self.symbols.copy()
        args = node.args
        for param in [*args.posonlyargs, *args.args, *args.kwonlyargs, args.vararg, args.kwarg]:
            if param:
                self.symbols[param.arg] = self.symbol(param.annotation)
        for statement in node.body:
            self.visit(statement)
        self.symbols = saved

    visit_AsyncFunctionDef = visit_FunctionDef

    def visit_ClassDef(self, node):
        saved = self.symbols.copy()
        self.generic_visit(node)
        self.symbols = saved

    def visit_Call(self, node):
        name = self.symbol(node.func).name
        if name in {"django.urls.path", "django.urls.re_path"}:
            view = argument(node, 1, "view")
            if not (isinstance(view, ast.Call) and self.symbol(view.func).name == "django.urls.include"):
                self.route(node, "Django", name.rsplit(".", 1)[-1],
                           argument(node, 0, "regex" if name.endswith("re_path") else "route"))
        if isinstance(node.func, ast.Attribute):
            owner = self.symbol(node.func.value)
            op = node.func.attr
            if owner.name in ROUTERS and op in VERBS | {"route", "api_route", "add_api_route", "add_url_rule"}:
                key = "rule" if ROUTERS[owner.name] == "Flask" else "path"
                self.route(node, ROUTERS[owner.name], op, argument(node, 0, key))
        namespace, _, op = name.rpartition(".")
        if namespace in CLIENTS and op in VERBS | {"request"}:
            owner = self.symbol(node.func.value) if isinstance(node.func, ast.Attribute) else UNKNOWN
            arg = argument(node, 1 if op == "request" else 0, "url")
            origin, env = self.destination(arg)
            raw = literal(arg)
            if raw is not None and (raw == "" or (not raw.startswith("//") and ":" not in raw.split("/")[0])):
                origin, env = owner.origin, owner.env
            self.findings.append(Finding(self.path, node.lineno, "outbound", namespace.split(".")[0],
                                         op, origin=origin, env_key=env))
        self.generic_visit(node)

    def route(self, node, framework, op, path):
        self.findings.append(Finding(self.path, node.lineno, "route", framework, op,
                                     path_fragment=literal(path)))


def exported_routers(path, tree):
    visitor = Visitor(path)
    assigned = set()
    for statement in tree.body:
        if isinstance(statement, (ast.Import, ast.ImportFrom, ast.Assign, ast.AnnAssign)):
            visitor.visit(statement)
        if isinstance(statement, ast.Assign):
            assigned.update(t.id for t in statement.targets if isinstance(t, ast.Name))
        elif isinstance(statement, ast.AnnAssign) and isinstance(statement.target, ast.Name):
            assigned.add(statement.target.id)
    return {key: visitor.symbols[key] for key in assigned
            if key in visitor.symbols and visitor.symbols[key].name in ROUTERS}
