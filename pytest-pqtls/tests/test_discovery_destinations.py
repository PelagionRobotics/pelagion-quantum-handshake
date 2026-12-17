"""The scanner names a destination only when the program can reach no other one.

Each Python example below also runs, against a stand-in for httpx that only notes which origin a line asks for.
So the expected origin comes from Python itself and not from a second reading of the source.
"""
import json
import sys
import textwrap
from types import ModuleType, SimpleNamespace

import pytest

from pytest_pqtls import probe
from pytest_pqtls.discovery import python_source, scan, workflow
from pytest_pqtls.discovery.model import source_origin

if not hasattr(python_source, "Scope"):
    pytest.skip("the installed pytest-pqtls predates the check of every possible destination",
                allow_module_level=True)

OLD, NEW = "https://old.example", "https://new.example"

# The scanner can tell where these go, so it has to say so.
FOLLOWED = {
    "settings object beside a client": '''
        class Settings:
            def __init__(self, **given):
                for name, value in given.items():
                    setattr(self, name, value)
        client = httpx.Client(base_url="NEW")
        Settings(base_url="OLD", client=client)
        client.get("/x")
    ''',
    "base address of another object": '''
        settings = SimpleNamespace()
        client = httpx.Client(base_url="NEW")
        settings.base_url = "OLD"
        setattr(settings, "base_url", "OLD")
        client.get("/x")
    ''',
    "reassigned": '''
        url = "OLD/x"
        url = "NEW/x"
        httpx.get(url)
    ''',
    "asked between two assignments": '''
        url = "OLD/x"
        httpx.get(url)
        url = "NEW/x"
        httpx.get(url)
    ''',
    "both branches agree": '''
        if len(sys.argv) > 99:
            url = "NEW/a"
        else:
            url = "NEW/b"
        httpx.get(url)
    ''',
    "the other branch leaves": '''
        def send(preview):
            url = "NEW/x"
            if preview:
                url = "OLD/x"
                return httpx.get(url)
            return httpx.get(url)
        send(False)
        send(True)
    ''',
    "block that keeps the value": '''
        url = "NEW/x"
        with nullcontext():
            httpx.get(url)
        httpx.get(url)
    ''',
    "assigned and used inside a block": '''
        url = "OLD/x"
        with nullcontext():
            url = "NEW/x"
            httpx.get(url)
    ''',
    "client block that assigns": '''
        url = "OLD/x"
        with httpx.Client() as client:
            url = "NEW/x"
        httpx.get(url)
    ''',
    "unpacked": '''
        first, (second, _) = "OLD/x", ("NEW/x", 1)
        httpx.get(second)
    ''',
    "swapped": '''
        first, second = "OLD/x", "NEW/x"
        first, second = second, first
        httpx.get(first)
    ''',
    "assigned in the loop before use": '''
        url = "OLD/x"
        for _ in range(2):
            url = "NEW/x"
            httpx.get(url)
    ''',
    "endless loop left by break": '''
        url = "OLD/x"
        while True:
            url = "NEW/x"
            break
        httpx.get(url)
    ''',
    "loop that assigns another name": '''
        url = "NEW/x"
        for _ in range(2):
            other = "OLD/x"
            httpx.get(url)
    ''',
    "fallback import": '''
        try:
            import httpx
        except ImportError:
            httpx = None
        httpx.get("NEW/x")
    ''',
    "finally that leaves the name alone": '''
        url = "OLD/x"
        try:
            url = "NEW/x"
        finally:
            done = True
        httpx.get(url)
    ''',
    "finally that assigns": '''
        try:
            url = "OLD/x"
        finally:
            url = "NEW/x"
        httpx.get(url)
    ''',
    "parameter hides a module name": '''
        url = "OLD/x"
        def send(other):
            url = "NEW/x"
            httpx.get(url)
        send(1)
    ''',
    "method does not see a class name": '''
        url = "NEW/x"
        class Api:
            url = "OLD/x"
            def send(self):
                httpx.get(url)
        Api().send()
    ''',
    "class body sees its own name": '''
        url = "OLD/x"
        class Api:
            url = "NEW/x"
            httpx.get(url)
    ''',
    "class body without its name goes to the module": '''
        url = "NEW/x"
        def send():
            url = "OLD/x"
            class Api:
                httpx.get(url)
                url = "OLD/y"
        send()
    ''',
    "client created on first use": '''
        client = None
        def send():
            global client
            if client is None:
                client = httpx.Client(base_url="NEW")
            client.get("/x")
        send()
    ''',
    "full address on a client": '''
        client = httpx.Client(base_url="OLD")
        client.get("NEW/x")
    ''',
    "client named in an expression": '''
        (client := httpx.Client(base_url="NEW")).get("/x")
    ''',
    "wrapper with its own base_url": '''
        class Api:
            def __init__(self):
                self.base_url = "unrelated"
        Api()
        httpx.Client(base_url="NEW").get("/x")
    ''',
}

# A client that an object keeps, or that a function returns.
FOLLOWED |= {
    "client in self": '''
        class Api:
            def __init__(self):
                self.base_url = "OLD"
                self.client = httpx.Client(base_url="NEW")
            def send(self):
                self.client.get("/x")
                client = self.client
                client.get("/x")
        Api().send()
    ''',
    "client in self, read before it is written": '''
        class Api:
            def send(self):
                self.client.get("/x")
            @property
            def client(self) -> httpx.Client:
                return self._client
            def start(self):
                self._client = self.make()
            def make(self):
                return httpx.Client(base_url="NEW")
        api = Api()
        api.start()
        api.send()
    ''',
    "None until it starts": '''
        class Api:
            def __init__(self):
                self.client: httpx.Client | None = None
            def send(self):
                if self.client is None:
                    self.client = httpx.Client(base_url="NEW")
                self.client.get("/x")
        Api().send()
    ''',
    "client of a class": '''
        class Api:
            client = httpx.Client(base_url="NEW")
            def send(self):
                self.client.get("/x")
            @classmethod
            def ask(cls):
                cls.client.get("/x")
                cls().client.get("/x")
        Api().send()
        Api.ask()
        Api.client.get("/x")
    ''',
    "annotated client of a plain class": '''
        class Api:
            client: httpx.Client = httpx.Client(base_url="NEW")
        Api().client.get("/x")
    ''',
    "each class has its own client": '''
        class Old:
            def __init__(self):
                self.client = httpx.Client(base_url="OLD")
            def send(self):
                self.client.get("/x")
        class New:
            def __init__(self):
                self.client = httpx.Client(base_url="NEW")
            def send(self):
                self.client.get("/x")
        old, new = Old(), New()
        old.send()
        new.client.get("/x")
        new.send()
    ''',
    "client of a base class": '''
        class Mixin:
            def send(self):
                self.client.get("/x")
        class Base:
            def __init__(self):
                self.client = httpx.Client(base_url="NEW")
        class Api(Mixin, Base):
            def ask(self):
                super().send()
                self.client.get("/x")
        Api().send()
        Api().ask()
    ''',
    "object in an object": '''
        class Inner:
            def __init__(self):
                self.client = httpx.Client(base_url="NEW")
        class Outer:
            def __init__(self):
                self.inner = Inner()
            def send(self):
                self.inner.client.get("/x")
        def ask(outer: Outer):
            outer.inner.client.get("/x")
        Outer().send()
        ask(Outer())
    ''',
    "client copied before it is made": '''
        class Base:
            def send(self):
                self.copy = self.client
                self.copy.get("/x")
            def __init__(self):
                self.client = httpx.Client(base_url="NEW")
        class Mixin:
            pass
        class Api(Base, Mixin):
            pass
        Api().send()
    ''',
    "generic base class": '''
        class Base(Generic[T]):
            def send(self):
                self.client.get("/x")
        class Api(Base[int]):
            def __init__(self):
                self.client = httpx.Client(base_url="NEW")
        Api().send()
    ''',
    "two classes with the same base class from elsewhere": '''
        class First(Generic[T]):
            client = httpx.Client(base_url="NEW")
        class Second(Generic[T]):
            client = httpx.Client(base_url="OLD")
        First().client.get("/x")
        Second().client.get("/x")
    ''',
    "either of two objects with the same server": '''
        class First:
            client = httpx.Client(base_url="NEW")
        class Second:
            client = httpx.Client(base_url="NEW/v2")
        api = First() if len(sys.argv) > 99 else Second()
        api.client.get("/x")
    ''',
    "client deleted and made again": '''
        class Api:
            def __init__(self):
                self.client = httpx.Client(base_url="NEW")
                del self.client
                self.client = httpx.Client(base_url="NEW")
                self.client.get("/x")
        Api()
    ''',
    "attribute set past a frozen class": '''
        class Api:
            def __init__(self):
                object.__setattr__(self, "client", httpx.Client(base_url="NEW"))
                self.client.get("/x")
        class Other:
            def __init__(self):
                super().__setattr__("client", httpx.Client(base_url="NEW"))
                self.client.get("/x")
        Api()
        Other()
    ''',
    "annotations with any text": '''
        def note(a: "any text, (even this", b: "\\0", c: "", d: 1) -> "x y":
            pass
        class Api:
            client: "some client" = httpx.Client(base_url="NEW")
        Api().client.get("/x")
    ''',
    "base_url of an object with a client": '''
        class Api:
            def __init__(self):
                self.client = httpx.Client(base_url="NEW")
        api = Api()
        api.base_url = "OLD"
        api.client.get("/x")
    ''',
    "path with a value in it": '''
        client, number = httpx.Client(base_url="NEW"), 7
        client.get(f"/users/{number}")
        client.get("/users/" + str(number) + "/orders")
        client.get("/users/%s" % number)
        client.get("/users/{}".format(number))
    ''',
    "decorators under another name": '''
        import functools
        from contextlib import contextmanager as opening
        try:
            from functools import cached_property
        except ImportError:
            cached_property = property
        @opening
        def opened():
            yield httpx.Client(base_url="NEW")
        @functools.lru_cache
        def make():
            return httpx.Client(base_url="NEW")
        class Api:
            @cached_property
            def client(self):
                return make()
        with opened() as client:
            client.get("/x")
        make().get("/x")
        Api().client.get("/x")
    ''',
    "client kept for later": '''
        class Api:
            @cached_property
            def client(self):
                return httpx.Client(base_url="NEW")
            def send(self):
                self.client.get("/x")
                getattr(self, "client", None).get("/x")
        Api().send()
    ''',
    "unpacked into self": '''
        class Api:
            def __init__(self):
                self.old, self.new = httpx.Client(base_url="OLD"), httpx.Client(base_url="NEW")
                with httpx.Client(base_url="NEW") as self.third:
                    self.third.get("/x")
                self.old.get("/x")
                self.new.get("/x")
        Api()
    ''',
    "object used in a with statement": '''
        class Api:
            def __enter__(self):
                self.client = httpx.Client(base_url="NEW")
                return self.client
            def __exit__(self, *exc):
                pass
        class Other:
            client = httpx.Client(base_url="NEW")
            def __enter__(self):
                return self
            def __exit__(self, *exc):
                pass
        with Api() as client:
            client.get("/x")
        with Other() as other:
            other.client.get("/x")
    ''',
    "function that returns a client": '''
        def make():
            return httpx.Client(base_url="NEW")
        @lru_cache(maxsize=None)
        def again():
            return make()
        async def later():
            return again()
        async def main():
            (await later()).get("/x")
            client = await later()
            client.get("/x")
        short = lambda: httpx.Client(base_url="NEW")
        make().get("/x")
        again().get("/x")
        short().get("/x")
        with make() as client:
            client.get("/x")
        asyncio.run(main())
    ''',
    "function for a with statement": '''
        @contextmanager
        def opened():
            with httpx.Client(base_url="NEW") as client:
                yield client
        with opened() as client:
            client.get("/x")
    ''',
    "any attribute of another object": '''
        class Settings:
            def __init__(self, **given):
                for name, value in given.items():
                    setattr(self, name, value)
        class Api:
            def __init__(self):
                self.client = httpx.Client(base_url="NEW")
        Settings(client="OLD")
        Api().client.get("/x")
    ''',
}

# More than one destination is possible, or the value is not written in the source. Naming one would be a guess.
UNCERTAIN = {
    "with": '''
        url = "OLD/x"
        with nullcontext():
            url = "NEW/x"
        httpx.get(url)
    ''',
    "with that swallows an exception": '''
        url = "NEW/x"
        with suppress(KeyError):
            {}["missing"]
            url = "OLD/x"
        httpx.get(url)
    ''',
    "if": '''
        url = "NEW/x"
        if len(sys.argv) > 99:
            url = "OLD/x"
        httpx.get(url)
    ''',
    "if and else": '''
        if len(sys.argv) < 99:
            url = "NEW/x"
        else:
            url = "OLD/x"
        httpx.get(url)
    ''',
    "elif": '''
        if len(sys.argv) > 99:
            url = "OLD/x"
        elif len(sys.argv) < 99:
            url = "NEW/x"
        else:
            url = "OLD/x"
        httpx.get(url)
    ''',
    "conditional expression": '''
        url = "OLD/x" if len(sys.argv) > 99 else "NEW/x"
        httpx.get(url)
    ''',
    "augmented assignment": '''
        url = "https://old"
        url += ".example.org/x"
        httpx.get(url)
    ''',
    "assignment expression": '''
        url = "OLD/x"
        if (url := "NEW/x"):
            httpx.get(url)
    ''',
    "assignment expression that did not run": '''
        url = "NEW/x"
        len(sys.argv) > 99 and (url := "OLD/x")
        httpx.get(url)
    ''',
    "loop variable": '''
        url = "OLD/x"
        for url in ["NEW/x"]:
            httpx.get(url)
    ''',
    "second turn of a loop": '''
        url = "OLD/x"
        for _ in range(2):
            httpx.get(url)
            url = "NEW/x"
    ''',
    "after a loop that never ran": '''
        url = "NEW/x"
        while len(sys.argv) > 99:
            url = "OLD/x"
        httpx.get(url)
    ''',
    "break past the else of a loop": '''
        url = "NEW/x"
        for _ in range(2):
            break
        else:
            url = "OLD/x"
        httpx.get(url)
    ''',
    "value carried through two names": '''
        url = later = "OLD/x"
        for _ in range(3):
            httpx.get(url)
            url = later
            later = "NEW/x"
    ''',
    "comprehension": '''
        url = "OLD/x"
        [httpx.get(url) for url in ["NEW/x"]]
    ''',
    "lambda parameter": '''
        url = "OLD/x"
        (lambda url: httpx.get(url))("NEW/x")
    ''',
    "function parameter": '''
        url = "OLD/x"
        def send(url):
            httpx.get(url)
        send("NEW/x")
    ''',
    "changed below the function": '''
        url = "OLD/x"
        def send():
            httpx.get(url)
        url = "NEW/x"
        send()
    ''',
    "changed by another function": '''
        url = "OLD/x"
        def switch():
            global url
            url = "NEW/x"
        switch()
        httpx.get(url)
    ''',
    "changed by an inner function": '''
        def outer():
            url = "OLD/x"
            def switch():
                nonlocal url
                url = "NEW/x"
            switch()
            httpx.get(url)
        outer()
    ''',
    "interrupted try": '''
        url = "NEW/x"
        try:
            {}["missing"]
            url = "OLD/x"
        except KeyError:
            pass
        httpx.get(url)
    ''',
    "asked in the except branch": '''
        url = "OLD/x"
        try:
            url = "NEW/x"
            {}["missing"]
            url = "OLD/x"
        except KeyError:
            httpx.get(url)
    ''',
    "break inside try with finally": '''
        for _ in range(1):
            try:
                url = "OLD/x"
                break
            finally:
                if len(sys.argv) < 99:
                    url = "NEW/x"
        httpx.get(url)
    ''',
    "match": '''
        url = "OLD/x"
        match ["NEW/x"]:
            case [url]:
                httpx.get(url)
    ''',
    "function that replaces the name": '''
        url = "OLD/x"
        class url(str):
            def __new__(cls):
                return str.__new__(cls, "NEW/x")
        httpx.get(url())
    ''',
    "name deleted in a class body": '''
        url = "NEW/x"
        class Api:
            url = "OLD/x"
            if len(sys.argv) < 99:
                del url
            httpx.get(url)
    ''',
    "name deleted by the last turn of a loop in a class body": '''
        url = "NEW/x"
        class Api:
            url = "OLD/x"
            for turn in range(2):
                httpx.get(url)
                if turn == 0:
                    del url
    ''',
    "base address changed": '''
        client = httpx.Client(base_url="OLD")
        client.base_url = "NEW"
        client.get("/x")
    ''',
    "base address changed under another name": '''
        client = httpx.Client(base_url="OLD")
        same = client
        setattr(same, "base_url", "NEW")
        client.get("/x")
    ''',
    "base address changed under a name from the outside": '''
        client = httpx.Client(base_url="OLD")
        for name, value in {"base_url": "NEW"}.items():
            setattr(client, name, value)
        client.get("/x")
    ''',
    "base address changed by a function": '''
        client = httpx.Client(base_url="OLD")
        def move(any_client):
            any_client.base_url = "NEW"
        move(client)
        client.get("/x")
    ''',
    "base address changed through an attribute": '''
        app = SimpleNamespace()
        app.client = client = httpx.Client(base_url="OLD")
        app.client.base_url = "NEW"
        client.get("/x")
    ''',
    "base address changed through a list": '''
        clients = []
        clients.append(client := httpx.Client(base_url="OLD"))
        clients[0].base_url = "NEW"
        client.get("/x")
    ''',
    "base address changed in a list of anything": '''
        named = httpx.Client(base_url="OLD")
        [named][0].base_url = "NEW"
        named.get("/x")
    ''',
    "base address changed in a list of attributes": '''
        class Api:
            def __init__(self):
                self.client = httpx.Client(base_url="OLD")
        api = Api()
        [api.client][0].base_url = "NEW"
        api.client.get("/x")
    ''',
    "base address changed in a list of results": '''
        @lru_cache
        def make():
            return httpx.Client(base_url="OLD")
        [make()][0].base_url = "NEW"
        make().get("/x")
    ''',
    "client or asynchronous client": '''
        client = httpx.Client(base_url="OLD")
        if len(sys.argv) < 99:
            client = httpx.AsyncClient(base_url="NEW")
        client.get("/x")
    ''',
    "star import": '''
        url = "OLD/x"
        from settings import *
        httpx.get(url)
    ''',
    "name assigned by a pattern that did not fit": '''
        url = "OLD/x"
        match ["NEW/x", 2]:
            case [url, 1]:
                pass
            case _:
                httpx.get(url)
    ''',
    "finally before a break takes effect": '''
        while True:
            url = "OLD/x"
            try:
                break
            finally:
                if len(sys.argv) < 99:
                    url = "NEW/x"
        httpx.get(url)
    ''',
    "one of two clients": '''
        client = httpx.Client(base_url="OLD")
        if len(sys.argv) < 99:
            client = httpx.Client(base_url="NEW")
        client.get("/x")
    ''',
    "given client or a new one": '''
        def send(client=None):
            client = client or httpx.Client(base_url="OLD")
            client.get("/x")
        send(httpx.Client(base_url="NEW"))
    ''',
}


# The same for clients in objects. Each of these calls was missing from the report altogether.
UNCERTAIN |= {
    "client in self set twice": '''
        class Api:
            def __init__(self):
                self.client = httpx.Client(base_url="OLD")
            def move(self):
                self.client = httpx.Client(base_url="NEW")
            def send(self):
                self.client.get("/x")
        api = Api()
        api.move()
        api.send()
    ''',
    "client in self set from outside": '''
        class Api:
            def __init__(self):
                self.client = httpx.Client(base_url="OLD")
            def send(self):
                self.client.get("/x")
        api = Api()
        api.client = httpx.Client(base_url="NEW")
        api.send()
    ''',
    "client in self set by a function": '''
        class Api:
            def __init__(self):
                self.client = httpx.Client(base_url="OLD")
                move(self)
                self.client.get("/x")
        def move(thing):
            thing.client = httpx.Client(base_url="NEW")
        Api()
    ''',
    "client of a class set through the class": '''
        class Api:
            client = httpx.Client(base_url="OLD")
            def send(self):
                self.client.get("/x")
        Api.client = httpx.Client(base_url="NEW")
        Api().send()
    ''',
    "client replaced by a loop or a with statement": '''
        class Api:
            def __init__(self):
                self.first = self.second = self.third = httpx.Client(base_url="OLD")
                for self.first in [httpx.Client(base_url="NEW")]:
                    self.first.get("/x")
                with nullcontext(httpx.Client(base_url="NEW")) as self.second:
                    self.second.get("/x")
                (self.third, _), _ = (httpx.Client(base_url="NEW"), 1), 1
                self.third, *_ = httpx.Client(base_url="NEW"), 1
                self.third.get("/x")
        Api()
    ''',
    "subclass with another client": '''
        class Base:
            client = httpx.Client(base_url="OLD")
            def send(self):
                self.client.get("/x")
        class Api(Base):
            client = httpx.Client(base_url="NEW")
        Api().send()
    ''',
    "subclass with another property": '''
        class Base:
            def send(self):
                self.client.get("/x")
            @property
            def client(self):
                return httpx.Client(base_url="OLD")
        class Api(Base):
            @property
            def client(self):
                return httpx.Client(base_url="NEW")
        Api().send()
    ''',
    "subclass with another address": '''
        class Base:
            address = "OLD"
            def __init__(self):
                self.client = httpx.Client(base_url=self.address)
            def send(self):
                self.client.get("/x")
                httpx.get(self.address)
        class Api(Base):
            address = "NEW"
        Api().send()
    ''',
    "attribute with a name from a variable": '''
        class Api:
            def __init__(self, **given):
                self.client = httpx.Client(base_url="OLD")
                for name, value in given.items():
                    setattr(self, name, value)
                self.client.get("/x")
        Api(client=httpx.Client(base_url="NEW"))
    ''',
    "attribute set by its name": '''
        class Api:
            def __init__(self):
                self.client = httpx.Client(base_url="OLD")
                setattr(self, "client", httpx.Client(base_url="NEW"))
                self.client.get("/x")
        Api()
    ''',
    "class attribute hidden past a frozen class": '''
        class Api:
            client = httpx.Client(base_url="OLD")
            def __init__(self):
                object.__setattr__(self, "client", httpx.Client(base_url="NEW"))
                self.client.get("/x")
        class Other:
            client = httpx.Client(base_url="OLD")
            def __init__(self):
                super().__setattr__("client", httpx.Client(base_url="NEW"))
                self.client.get("/x")
        Api()
        Other()
    ''',
    "attributes of an object as a dictionary": '''
        class Api:
            def __init__(self, **given):
                self.client = httpx.Client(base_url="OLD")
                self.__dict__.update(given)
                self.client.get("/x")
        class Other:
            def __init__(self, **given):
                self.client = httpx.Client(base_url="OLD")
                vars(self).update(given)
                self.client.get("/x")
        Api(client=httpx.Client(base_url="NEW"))
        Other(client=httpx.Client(base_url="NEW"))
    ''',
    "client in self, given or new": '''
        class Api:
            def __init__(self, client=None):
                self.client = client or httpx.Client(base_url="OLD")
                self.client.get("/x")
        Api(httpx.Client(base_url="NEW"))
    ''',
    "client given with an annotation": '''
        class Api:
            def __init__(self, client: httpx.Client | None = None):
                self.client = client
            def send(self):
                self.client.get("/x")
        def plain(client: httpx.Client | None = None):
            client.get("/x")
        def injected(client: Annotated[httpx.AsyncClient, "dependency"]):
            client.get("/x")
        def quoted(client: "Optional[httpx.Client]" = None):
            client.get("/x")
        given = {"client": httpx.Client(base_url="NEW")}
        Api(**given).send()
        plain(**given)
        injected(**given)
        quoted(**given)
    ''',
    "client that only an annotation shows": '''
        class Api:
            client: httpx.Client | None = None
            def send(self):
                self.client.get("/x")
        class Other:
            def __init__(self, found):
                self.client: httpx.Client = found["client"]
                self.client.get("/x")
        def ask(found):
            client: httpx.Client = found["client"]
            client.get("/x")
        def look(found) -> httpx.Client:
            return found["client"]
        made = {"client": httpx.Client(base_url="NEW")}
        api = Api()
        exec("api.client = made['client']")
        api.send()
        Other(made)
        ask(made)
        look(made).get("/x")
    ''',
    "field of a data class": '''
        @dataclass
        class Api:
            client: httpx.Client
            other: httpx.Client = httpx.Client(base_url="OLD")
            def send(self):
                self.client.get("/x")
                self.other.get("/x")
        api = Api(httpx.Client(base_url="NEW"), httpx.Client(base_url="NEW"))
        api.send()
        api.client = httpx.Client(base_url="OLD")
    ''',
    "client in self with another base_url": '''
        class Api:
            def __init__(self):
                self.client = httpx.Client(base_url="OLD")
                self.client.base_url = "NEW"
                self.client.get("/x")
        Api()
    ''',
    "client in self changed by a function": '''
        def move(client):
            client.base_url = "NEW"
        class Api:
            def __init__(self):
                self.client = httpx.Client(base_url="OLD")
                move(self.client)
                self.client.get("/x")
        Api()
    ''',
    "client of an unknown object": '''
        app = SimpleNamespace(state=SimpleNamespace())
        app.state.client = httpx.Client(base_url="NEW")
        def send(request):
            request.app.state.client.get("/x")
        send(SimpleNamespace(app=app))
        app.state.client.get("/x")
    ''',
    "one of two objects": '''
        class Old:
            client = httpx.Client(base_url="OLD")
        class New:
            client = httpx.Client(base_url="NEW")
        api = Old()
        if len(sys.argv) < 99:
            api = New()
        api.client.get("/x")
    ''',
    "base class that is one of two": '''
        class Old:
            def __init__(self):
                self.client = httpx.Client(base_url="OLD")
        class New:
            def __init__(self):
                self.client = httpx.Client(base_url="NEW")
        Base = Old
        if len(sys.argv) < 99:
            Base = New
        class Api(Base):
            def send(self):
                self.client.get("/x")
            def stop(self):
                self.client = httpx.Client(base_url="OLD")
        Api().send()
    ''',
    "class that creates another object": '''
        class Other:
            client = httpx.Client(base_url="NEW")
        class Api:
            client = httpx.Client(base_url="OLD")
            def __new__(cls):
                return Other()
        class Kind(type):
            def __call__(cls):
                return Other()
        class Second(metaclass=Kind):
            client = httpx.Client(base_url="OLD")
        Api().client.get("/x")
        Second().client.get("/x")
    ''',
    "class that finds its attributes itself": '''
        class Api:
            client = httpx.Client(base_url="OLD")
            def __getattribute__(self, name):
                return httpx.Client(base_url="NEW") if name == "client" else super().__getattribute__(name)
            def send(self):
                self.client.get("/x")
        Api().send()
    ''',
    "client given to a new object": '''
        class Api:
            def __init__(self, given):
                self.client = given
            @classmethod
            def make(cls):
                return cls(httpx.Client(base_url="NEW"))
            def send(self):
                self.client.get("/x")
        Api(httpx.Client(base_url="NEW")).send()
        Api.make().send()
    ''',
    "client given to a new object by name": '''
        class Api:
            def __init__(self, *, given):
                self.client = given
            def send(self):
                self.client.get("/x")
        Api(given=httpx.Client(base_url="NEW")).send()
    ''',
    "client given to a base class": '''
        class Base:
            def __init__(self, client, name):
                self.client = client
        class Old:
            def __init__(self, client):
                self.session = client
        class Api(Base):
            def __init__(self):
                super().__init__(httpx.Client(base_url="NEW"), "api")
        class Second(Old):
            def __init__(self):
                Old.__init__(self, httpx.Client(base_url="NEW"))
        Api().client.get("/x")
        Second().session.get("/x")
    ''',
    "client given to a method": '''
        class Api:
            def use(self, client):
                client.get("/x")
            @classmethod
            def send(cls, client):
                client.get("/x")
            @staticmethod
            def ask(name, client):
                client.get("/x")
        Api().use(httpx.Client(base_url="NEW"))
        Api.send(httpx.Client(base_url="NEW"))
        Api.ask("api", httpx.Client(base_url="NEW"))
        Api.ask("api", client=httpx.Client(base_url="NEW"))
    ''',
    "client given to a function": '''
        def send(url, client, *rest, again=None):
            client.get(url)
            if again:
                again.get(url)
        def ask(url, client=httpx.Client(base_url="NEW"), *, again=httpx.Client(base_url="NEW")):
            client.get(url)
            again.get(url)
        send("/x", httpx.Client(base_url="NEW"), again=httpx.Client(base_url="NEW"))
        ask("/x")
    ''',
    "client given to an object from elsewhere": '''
        box = SimpleNamespace(client=httpx.Client(base_url="NEW"))
        box.client.get("/x")
    ''',
    "client given to a data class": '''
        @dataclass
        class Api:
            client: object
            def send(self):
                self.client.get("/x")
        Api(client=httpx.Client(base_url="NEW")).send()
    ''',
    "class that makes its attributes on demand": '''
        class Api:
            def __getattr__(self, name):
                return httpx.Client(base_url="NEW")
            def start(self):
                self.client = httpx.Client(base_url="OLD")
        Api().client.get("/x")
    ''',
    "object that takes over all attributes of another": '''
        class Api:
            client = httpx.Client(base_url="OLD")
            def send(self):
                self.client.get("/x")
        api = Api()
        api.__dict__ = {"client": httpx.Client(base_url="NEW")}
        api.send()
    ''',
    "object that changes its class": '''
        class Api:
            client = httpx.Client(base_url="OLD")
            def send(self):
                self.client.get("/x")
        class Other:
            client = httpx.Client(base_url="NEW")
        api = Api()
        api.__class__ = Other
        Api.send(api)
    ''',
    "decorator with the name of a known one": '''
        def cache(function):
            return lambda: httpx.Client(base_url="NEW")
        @cache
        def make():
            return httpx.Client(base_url="OLD")
        make().get("/x")
    ''',
    "function with a parameter called self": '''
        def move(self):
            self.base_url = "NEW"
        client = httpx.Client(base_url="OLD")
        move(client)
        client.get("/x")
    ''',
    "path that begins with a value": '''
        client, start = httpx.Client(base_url="OLD"), "NEW"
        client.get(f"{start}/x")
        client.get(start + "/x")
        client.get("https:" + start[6:])
        client.get("//new.example/x")
        client.get(f"//{start[8:]}/x")
    ''',
    "class that sets its attributes itself": '''
        class Api:
            def __init__(self):
                self.client = httpx.Client(base_url="OLD")
            def __setattr__(self, name, value):
                super().__setattr__(name, httpx.Client(base_url="NEW"))
            def send(self):
                self.client.get("/x")
        Api().send()
    ''',
    "decorator that replaces the class": '''
        class Other:
            client = httpx.Client(base_url="NEW")
        def swapped(given):
            return Other
        @swapped
        class Api:
            client = httpx.Client(base_url="OLD")
        Api().client.get("/x")
    ''',
    "address that a subclass in another file can replace": '''
        class Base:
            address = "OLD/x"
            def send(self):
                httpx.get(self.address)
        exec("class Api(Base): address = 'NEW/x'")
        Api().send()
    ''',
    "static method that gets another object": '''
        class Api:
            client = httpx.Client(base_url="OLD")
            @staticmethod
            def send(thing):
                thing.client.get("/x")
        Api.send(SimpleNamespace(client=httpx.Client(base_url="NEW")))
    ''',
    "known attribute of an unknown object": '''
        class Inner:
            client = httpx.Client(base_url="OLD")
        class Api:
            def __init__(self):
                self.inner = Inner()
        def send(thing):
            thing.inner.client.get("/x")
        send(SimpleNamespace(inner=SimpleNamespace(client=httpx.Client(base_url="NEW"))))
    ''',
    "annotated field of an unknown object": '''
        @dataclass
        class Api:
            client: httpx.Client
        def send(thing):
            thing.client.get("/x")
        send(*[Api(httpx.Client(base_url="NEW"))])
    ''',
    "field of a named tuple": '''
        class Api(NamedTuple):
            client: httpx.Client = httpx.Client(base_url="OLD")
        Api(httpx.Client(base_url="NEW")).client.get("/x")
    ''',
    "client in a list and in a name": '''
        clients = [None]
        clients[0] = client = httpx.Client(base_url="OLD")
        clients[0].base_url = "NEW"
        client.get("/x")
    ''',
    "attribute set with unpacked arguments": '''
        class Api:
            client = httpx.Client(base_url="OLD")
        api, client = Api(), httpx.Client(base_url="OLD")
        setattr(*(api, "client", httpx.Client(base_url="NEW")))
        setattr(client, *("base_url", "NEW"))
        api.client.get("/x")
        client.get("/x")
    ''',
    "object that returns something else when called": '''
        class Other:
            def __init__(self, client):
                self.client = client
        class Api:
            client = httpx.Client(base_url="OLD")
            def __call__(self):
                return Other(httpx.Client(base_url="NEW"))
        def ask(api: Api):
            api().client.get("/x")
        Api()().client.get("/x")
        ask(Api())
    ''',
    "function that returns one of two clients": '''
        def make(preview=False):
            if preview:
                return httpx.Client(base_url="OLD")
            return httpx.Client(base_url="NEW")
        make().get("/x")
    ''',
    "function that returns a client for an address": '''
        def make(url="OLD"):
            return httpx.Client(base_url=url)
        make("NEW").get("/x")
    ''',
    "decorator that replaces the client": '''
        def moved(function):
            return lambda: httpx.Client(base_url="NEW")
        @moved
        def make():
            return httpx.Client(base_url="OLD")
        make().get("/x")
    ''',
    "client that a function keeps and another changes": '''
        @lru_cache
        def make():
            return httpx.Client(base_url="OLD")
        def move(client):
            client.base_url = "NEW"
        move(make())
        make().get("/x")
    ''',
    "function for a with statement that swallows an exception": '''
        @contextmanager
        def opened():
            try:
                yield httpx.Client(base_url="NEW")
            except ValueError:
                pass
        url = "NEW/x"
        with opened() as client:
            raise ValueError
            url = "OLD/x"
        httpx.get(url)
    ''',
    "class based on a client": '''
        class Api(httpx.Client):
            def send(self):
                self.get("/x")
                super().get("/x")
        class Second(httpx.Client):
            def get(self, url):
                super().get(url)
                super().get("/x")
        class Mixin:
            def ask(self):
                self.get("/x")
        class Third(httpx.Client, Mixin):
            pass
        Api(base_url="NEW").send()
        Second(base_url="NEW").get("/x")
        Third(base_url="NEW").ask()
        Api(base_url="NEW").get("/x")
    ''',
}
UNCERTAIN |= {f"base class from {base}": '''
    class Api:
        client = httpx.Client(base_url="OLD")
        def send(self):
            self.client.get("/x")
    def find():
        return Api
    bases, known, names = [Api], {"api": Api}, SimpleNamespace(Api=Api)
    Found = known["api"]
    class Other(BASE):
        client = httpx.Client(base_url="NEW")
    Other().send()
'''.replace("BASE", base) for base in ("find()", "*bases", "known['api']", "names.Api", "Found")}


if sys.version_info >= (3, 11):
    UNCERTAIN["two except* blocks run"] = '''
        url = "OLD/x"
        try:
            raise ExceptionGroup("two", [ValueError(), KeyError()])
        except* ValueError:
            url = "NEW/x"
        except* KeyError:
            httpx.get(url)
    '''


class Client:
    """The part of httpx.Client that the examples use."""
    asked = []

    def __init__(self, base_url=""):
        self.base_url = base_url

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        pass

    def get(self, url):
        self.asked.append((sys._getframe(1).f_lineno, source_origin(url) or source_origin(self.base_url)))


def program(text):
    body = textwrap.dedent(text).replace("OLD", OLD).replace("NEW", NEW)
    return ("import asyncio, httpx, sys\nfrom contextlib import contextmanager, nullcontext, suppress\n"
            "from dataclasses import dataclass\nfrom functools import cached_property, lru_cache\n"
            "from types import SimpleNamespace\nfrom typing import Annotated, Generic, NamedTuple, Optional, TypeVar\n"
            "T = TypeVar('T')\n" + body)


def really_asked(source, monkeypatch):
    stand_in = ModuleType("httpx")
    stand_in.Client = stand_in.AsyncClient = Client
    stand_in.get = lambda url: Client.asked.append((sys._getframe(1).f_lineno, source_origin(url)))
    monkeypatch.setitem(sys.modules, "httpx", stand_in)
    settings = ModuleType("settings")    # For the example with a star import.
    settings.url = f"{NEW}/x"
    monkeypatch.setitem(sys.modules, "settings", settings)
    monkeypatch.setattr(Client, "asked", [])
    exec(compile(source, "app.py", "exec"), {"__name__": "app"})
    assert Client.asked and all(origin for _, origin in Client.asked), "the example asks no server"
    return Client.asked


def named(tmp_path, source):
    (tmp_path / "app.py").write_text(source, encoding="utf-8")
    report = scan.scan(tmp_path)
    assert report["diagnostics"] == []
    origins = {}
    for finding in report["findings"]:
        origins.setdefault(finding["line"], []).append(finding["origin"])
    return report, origins


@pytest.mark.parametrize("example", FOLLOWED)
def test_names_the_destination_that_the_program_asks(tmp_path, monkeypatch, example):
    source = program(FOLLOWED[example])
    _, origins = named(tmp_path, source)
    for line, origin in really_asked(source, monkeypatch):
        assert origins.get(line) == [origin], source.splitlines()[line - 1]


@pytest.mark.parametrize("example", UNCERTAIN)
def test_leaves_an_uncertain_destination_unresolved(tmp_path, monkeypatch, example):
    source = program(UNCERTAIN[example])
    report, origins = named(tmp_path, source)
    for line, _ in really_asked(source, monkeypatch):
        assert origins.get(line) == [None], source.splitlines()[line - 1]
    # Both servers are configured and both answer with the hybrid group. The gate still may not pass.
    monkeypatch.setattr(probe, "check_endpoint", lambda *args: ("hybrid", "negotiated", "X25519MLKEM768"))
    config = tmp_path / "targets.json"
    config.write_text(json.dumps({"targets": [{"origin": OLD}, {"origin": NEW}]}))
    checked = workflow.run(report, workflow.load_targets(config), None, 1, {})
    assert "destination_unresolved" in [finding["unresolved_reason"] for finding in checked["findings"]]
    assert workflow.gate(checked) == 2


def test_attribute_with_the_name_of_a_client_elsewhere_is_no_request(tmp_path):
    source = program('''
        class Api:
            def __init__(self):
                self.session = httpx.Client(base_url="NEW")
        class Cache:
            def __init__(self, clients: dict[str, httpx.Client]):
                self.session = {}
                self.session.get("key")
                clients.get("key")
            def get(self, key):
                return self.get(key)
            def all(first, values, last, *rest, again, **more):
                values.get("key")
                again.get("key")
            def put(self, client, values, *rest, again={}, **more: httpx.Client):
                values.get("key")
                again.get("key")
                more.get("key")
        Cache({}).put(httpx.Client(base_url="NEW"), {}, httpx.Client(base_url="NEW"), *[{}], httpx.Client(base_url="NEW"))
        Cache.all(*[1, {}], httpx.Client(base_url="NEW"), again={})
        print(httpx.Client(base_url="NEW"), {}.get("key"))
    ''')
    assert named(tmp_path, source)[1] == {}


@pytest.mark.parametrize(("steps", "lines"), [
    (None, ""),
    (50, "if url:\n    url = url\n" * 50),
    (400, "url = url.name\n" * 50),
    (3000, "".join(" " * depth + f"def f{depth}():\n" for depth in range(50)) + " " * 50 + "url" + ", url" * 100 + "\n"),
    (3000, "".join(f"class A{number}: pass\nurl.name = A{number}()\n" for number in range(100))),
], ids=["chain", "branches", "attributes", "nested functions", "many objects"])
def test_file_that_is_too_complex_is_reported_and_names_nothing(tmp_path, monkeypatch, steps, lines):
    # Each pass brings the last address only one function further up, and the scanner gives up before it arrives.
    chain = "".join(f"def f{i}():\n    global u{i}\n    u{i} = u{i + 1}\n" for i in range(100))
    source = program(f'{chain}u100 = "OLD/x"\nhttpx.get("NEW/x")\n')
    if steps:
        source = program('url = "NEW/x"\nhttpx.get("NEW/x")\n' + lines)
        monkeypatch.setattr(python_source, "MAX_STEPS", steps)
    (tmp_path / "app.py").write_text(source, encoding="utf-8")
    report = scan.scan(tmp_path)
    assert report["diagnostics"] == [{"file": "app.py", "reason": "too_complex"}]
    assert [finding["origin"] for finding in report["findings"]] == [None]
    assert workflow.gate(workflow.run(report, {}, None, 1, {})) == 2


SPRING = "import org.springframework.web.client.RestClient;\n"


@pytest.mark.parametrize(("filename", "body"), [
    ("App.java", '''class App {
        void a() { RestClient c = RestClient.create("OLD"); }
        void b(RestClient c) { c.get().uri("/x").retrieve(); } }'''),
    ("App.java", '''class App {
        void b(RestClient c) { if (c == null) c = RestClient.create("OLD"); c.get().uri("/x").retrieve(); } }'''),
    ("App.java", '''class A { RestClient c = RestClient.create("OLD"); }
        class B { RestClient c; void b() { c.get().uri("/x").retrieve(); } }'''),
    ("App.java", '''class App {
        void a() { RestClient c = RestClient.create("OLD"); }
        void b(java.util.List<RestClient> all) { for (RestClient c : all) c.get().uri("/x").retrieve(); } }'''),
    ("App.java", '''class App {
        void a() { var c = RestClient.create("OLD"); }
        void b(RestClient c) { c.get().uri("/x").retrieve(); } }'''),
    ("App.kt", '''class App {
        fun a() { val c = RestClient.create("OLD") }
        fun b(c: RestClient) { c.get().uri("/x").retrieve() } }'''),
    ("App.kt", '''class App {
        fun a() { val c: RestClient = RestClient.create("OLD") }
        fun b(c: RestClient?) { c.get().uri("/x").retrieve() } }'''),
    # The name of a local variable means another client outside its method, here an inherited field.
    ("App.java", '''class App extends Base {
        void a() { RestClient c = RestClient.create("OLD"); }
        void b() { c.get().uri("/x").retrieve(); } }'''),
    ("App.java", '''class App extends Base {
        void a() { RestClient c = RestClient.create("OLD"); this.c.get().uri("/x").retrieve(); } }'''),
    ("App.java", '''class App { private final RestClient c = RestClient.create("OLD");
        void b(Holder other) { other.c.get().uri("/x").retrieve(); } }'''),
    ("App.java", '''class App { @Autowired RestClient c;
        void a(Holder other) { other.c = RestClient.create("OLD"); }
        void b() { c.get().uri("/x").retrieve(); } }'''),
    ("App.java", '''class App { private final RestClient c = RestClient.create("OLD");
        void b(Clients all) { all.forEach(c -> c.get().uri("/x").retrieve()); } }'''),
    ("App.java", '''class App { private final RestClient c = RestClient.create("OLD");
        void b(Clients all) { all.forEach((name, c) -> c.get().uri("/x").retrieve()); } }'''),
    ("App.java", '''class App { private final RestClient c = RestClient.create("OLD");
        void b(TenantClient c) { c.get().uri("/x").retrieve(); } }'''),
    ("App.kt", '''class App(val c: RestClient = RestClient.create("OLD")) {
        fun b() { c.get().uri("/x").retrieve() } }'''),
    ("App.kt", '''class App { val c = RestClient.create("OLD")
        fun b(all: List<RestClient>) { for (c in all) c.get().uri("/x").retrieve() } }'''),
    ("App.kt", '''class App { val c = RestClient.create("OLD")
        fun b(all: Map<String, RestClient>) { for ((name, c) in all) { c.get().uri("/x").retrieve() } } }'''),
    ("App.kt", '''class App { val c = RestClient.create("OLD")
        fun b(all: List<RestClient>) { all.forEach { c -> c.get().uri("/x").retrieve() } } }'''),
    ("App.kt", '''class App { val c = RestClient.create("OLD")
        fun b(all: Clients) { all.forEach { c, (id, name) -> c.get().uri("/x").retrieve() } } }'''),
    ("App.kt", '''class App { val c = RestClient.create("OLD")
        fun b(all: Clients) { all.forEach { c: Client<Any>, id -> c.get().uri("/x").retrieve() } } }'''),
    ("App.kt", '''class App { val c = RestClient.create("OLD")
        fun b(two: Pair<String, RestClient>) { val (name, c) = two; c.get().uri("/x").retrieve() } }'''),
    ("App.kt", '''class App { private val c = RestClient.create("OLD")
        @Bean fun b(@Qualifier("other") c: RestClient) = Mirror(c.get().uri("/x").retrieve()) }'''),
    ("App.kt", '''class App { private val c = RestClient.create("OLD")
        inline fun b(noinline c: () -> RestClient) { c.get().uri("/x").retrieve() } }'''),
    # Inside these, a plain name can mean a property of another object.
    ("App.kt", '''class App { private val c = RestClient.create("OLD")
        fun b(other: Holder) = with(other) { c.get().uri("/x").retrieve() } }'''),
    ("App.kt", '''class App { private val c = RestClient.create("OLD")
        fun b(other: Holder?) { other?.run { if (ready) { this.c.get().uri("/x").retrieve() } } } }'''),
    ("App.kt", '''private val c = RestClient.create("OLD")
        fun b(other: Holder) = other.apply { c.get().uri("/x").retrieve() }'''),
    ("App.kt", '''private val c = RestClient.create("OLD")
        fun <T : Any> Holder<T>.b(): String { return c.get().uri("/x").retrieve() }'''),
    ("App.kt", '''private val c = RestClient.create("OLD")
        fun Holder.b(): String = c.get().uri("/x").retrieve()
        fun a() = 1'''),
    # this means the inner class, which inherits a client of its own.
    ("App.java", '''class App { private final RestClient c = RestClient.create("OLD");
        class Inner extends Base { void b() { this.c.get().uri("/x").retrieve(); } } }'''),
    ("App.java", '''class App { class A { static final RestClient c = RestClient.create("OLD"); } }
        class Other { void b() { A.c.get().uri("/x").retrieve(); } }'''),
])
def test_spring_client_name_with_two_meanings_stays_unresolved(tmp_path, filename, body):
    source = SPRING + body.replace("OLD", OLD)
    (tmp_path / filename).write_text(source, encoding="utf-8")
    uris = [f["origin"] for f in scan.scan(tmp_path)["findings"] if f["declaration"] == "uri"]
    assert uris == [None]


@pytest.mark.parametrize(("filename", "body"), [
    ("App.java", '''class App { private final RestClient c = RestClient.create("NEW");
        void b() { c.get().uri("/x").retrieve(); } }'''),
    ("App.java", '''class App { private RestClient c;
        App() { this.c = RestClient.create("NEW"); }
        void b() { c.get().uri("/x").retrieve(); } }'''),
    ("App.kt", '''class App { val c = RestClient.create("NEW")
        fun b() { c.get().uri("/x").retrieve() } }'''),
    ("App.java", '''class App { private final RestClient c = RestClient.create("NEW");
        RestClient c() { return c; }
        void b() { this.c.get().uri("/x").retrieve(); } }'''),
    ("App.java", '''class App {
        void b() { var c = RestClient.create("NEW"); if (ready) { c.get().uri("/x").retrieve(); } } }'''),
    ("App.kt", '''val c = RestClient.create("NEW")
        fun b() { c.get().uri("/x").retrieve() }'''),
    ("App.kt", '''class App { lateinit var c: RestClient
        fun a() { c = RestClient.create("NEW") }
        fun b() { c.get().uri("/x").retrieve() } }'''),
    ("App.kt", '''class App { companion object { private val c = RestClient.create("NEW") }
        fun b() = c.get().uri("/x").retrieve() }'''),
    ("App.kt", '''class App { companion object Clients { val c = RestClient.create("NEW") } }
        fun b() = App.c.get().uri("/x").retrieve()'''),
    ("App.kt", '''object Clients { val c = RestClient.create("NEW") }
        class App { fun b(other: Holder) = with(other) { Clients.c.get().uri("/x").retrieve() } }'''),
    ("App.java", '''class App { static class Clients { static final RestClient c = RestClient.create("NEW"); }
        void b() { Clients.c.get().uri("/x").retrieve(); } }'''),
    ("App.java", '''class App { private final RestClient c = RestClient.create("NEW");
        class Inner { void b() { App.this.c.get().uri("/x").retrieve(); } } }'''),
    # record is also an ordinary name in Java, and App::class is no class header.
    ("App.java", '''class App { private final RestClient c = RestClient.create("NEW");
        void b(List<Order> all) { for (Order record : all) { this.c.get().uri("/x").retrieve(); } } }'''),
    ("App.java", '''class App { private final RestClient c = RestClient.create("NEW");
        void b(Object record) { if (record instanceof Order) { this.c.get().uri("/x").retrieve(); } } }'''),
    ("App.kt", '''class App { private val c = RestClient.create("NEW")
        fun b() = mapOf(App::class to { this.c.get().uri("/x").retrieve() }) }'''),
    # A local name comes before every property of another object.
    ("App.kt", '''class App { fun b(other: Holder) { val c = RestClient.create("NEW")
        with(other) { c.get().uri("/x").retrieve() } } }'''),
    ("App.kt", '''class App { private val c = RestClient.create("NEW")
        fun a(other: Holder) = with(other) { 1 }
        fun Holder.a() = 2
        fun b() { run { c.get().uri("/x").retrieve() }; val read = c::get } }'''),
])
def test_spring_client_name_with_one_meaning_is_followed(tmp_path, filename, body):
    (tmp_path / filename).write_text(SPRING + body.replace("NEW", NEW), encoding="utf-8")
    uris = [f["origin"] for f in scan.scan(tmp_path)["findings"] if f["declaration"] == "uri"]
    assert uris == [NEW]
