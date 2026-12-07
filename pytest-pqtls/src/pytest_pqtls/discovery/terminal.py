"""Small, stderr-only presentation layer for the discovery commands."""
from contextlib import contextmanager
import os
import sys
import threading


def quantity(n, noun):
    return f"{n} {noun}" + ("" if n == 1 else "s")


class Terminal:
    def __init__(self, quiet=False):
        self.stream = sys.stderr
        self.enabled = (not quiet and self.stream is not None and self.stream.isatty() and not os.getenv("CI")
                        and os.getenv("TERM") != "dumb")
        self.colored = not os.getenv("NO_COLOR") and (os.name != "nt" or bool(os.getenv("WT_SESSION")))
        self.files = 0
        self.width = 0

    def counted(self):
        self.files += 1

    def _frame(self, step):
        # A pulse travels out and back along a seven-cell track.
        position = 6 - abs(6 - step % 12)
        cells = ["."] * 7
        for neighbor in (position - 1, position + 1):
            if 0 <= neighbor < len(cells):
                cells[neighbor] = "="
        cells[position] = "#"
        track = "".join(cells)
        text = f"PQ-TLS  [{track}]  Scanning source | {quantity(self.files, 'file')}"
        self.width = max(self.width, len(text))
        text = text.ljust(self.width)
        if self.colored:
            text = "\x1b[36m" + text + "\x1b[0m"
        self.stream.write("\r" + text)
        self.stream.flush()

    @contextmanager
    def scanning(self):
        if not self.enabled:
            yield
            return
        stop = threading.Event()

        def animate():
            step = 1
            while not stop.wait(0.10):
                self._frame(step)
                step += 1

        self._frame(0)
        worker = threading.Thread(target=animate, name="pqtls-terminal", daemon=True)
        worker.start()
        try:
            yield
        finally:
            stop.set()
            worker.join()
            self.stream.write("\r" + " " * self.width + "\r")
            self.stream.flush()

    def message(self, text):
        if self.enabled:
            print("PQ-TLS  " + text, file=self.stream, flush=True)

    def inventory(self, report):
        findings = report["findings"]
        routes = sum(f["kind"] == "route" for f in findings)
        self.message(" | ".join([quantity(sum(report["source_files"].values()), "source file"),
                                quantity(routes, "route"), f"{len(findings) - routes} outbound",
                                quantity(len(report["diagnostics"]), "diagnostic")]))
