"""Terminal UI: the graph inside Zed's own terminal, since extensions cannot draw panels.

Renders with plain ANSI (no curses dependency) and reads keys unbuffered, so it runs the
same in Zed's terminal, Windows Terminal, or over SSH.
"""

from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path

from . import advise, analyze, context, rules
from .graph import CodeGraph, build, load

ESC = "\x1b"
CLAY, DIM, TEXT, OK, WARN, CRIT = "38;5;173", "38;5;245", "38;5;253", "38;5;42", "38;5;214", "38;5;196"
ZED = Path.home() / "AppData/Local/Programs/Zed/bin/zed.exe"

VIEWS = ["moves", "hotspots", "risk", "cycles", "clusters"]


def paint(text: str, color: str) -> str:
    return f"{ESC}[{color}m{text}{ESC}[0m"


def read_key() -> str:
    if os.name == "nt":
        import msvcrt

        char = msvcrt.getwch()
        if char in ("\x00", "\xe0"):
            return {"H": "up", "P": "down", "K": "left", "M": "right"}.get(msvcrt.getwch(), "")
        return char
    import termios
    import tty

    fd = sys.stdin.fileno()
    saved = termios.tcgetattr(fd)
    try:
        tty.setraw(fd)
        char = sys.stdin.read(1)
        if char == ESC:
            rest = sys.stdin.read(2)
            return {"[A": "up", "[B": "down", "[D": "left", "[C": "right"}.get(rest, "")
        return char
    finally:
        termios.tcsetattr(fd, termios.TCSADRAIN, saved)


class Tui:
    def __init__(self, cg: CodeGraph, root: Path):
        self.cg = cg
        self.root = root
        self.view = 0
        self.cursor = 0
        self.message = ""
        self.rows: list[dict] = []
        self.refresh()

    def refresh(self):
        name = VIEWS[self.view]
        if name == "moves":
            self.rows = [{"label": f"[{m.score:>4}] {m.title}", "detail": m.action,
                          "path": m.files[0] if m.files else "", "line": None}
                         for m in advise.advise(self.cg, self.root, 12)]
        elif name == "hotspots":
            self.rows = [{"label": f"{h['callers']:>3} callers  {h['symbol']}",
                          "detail": h["signature"] or "", "path": h["file"], "line": h["line"]}
                         for h in analyze.hotspots(self.cg, 40)]
        elif name == "risk":
            self.rows = [{"label": f"{r['transitive_dependents']:>4} deps  {r['file']}",
                          "detail": f"{r['lines']} lines, {r['dependents']} direct dependents",
                          "path": r["file"], "line": 1}
                         for r in analyze.churn_risk(self.cg, 40)]
        elif name == "cycles":
            found = analyze.cycles(self.cg)
            self.rows = [{"label": " -> ".join(c[:4]) + ("..." if len(c) > 4 else ""),
                          "detail": f"{len(c)} files in the cycle", "path": c[0], "line": 1}
                         for c in found] or [{"label": "no cycles", "detail": "", "path": "", "line": None}]
        else:
            self.rows = [{"label": f"{len(group):>4} files  {group[0].rsplit('/', 1)[0] or 'root'}",
                          "detail": ", ".join(Path(f).name for f in group[:5]),
                          "path": group[0], "line": 1}
                         for group in analyze.clusters(self.cg)[:40]]
        self.cursor = min(self.cursor, max(0, len(self.rows) - 1))

    def draw(self):
        width, height = shutil.get_terminal_size((100, 30))
        body = max(6, height - 7)
        counts = self.cg.to_dict()["counts"]

        out = [f"{ESC}[2J{ESC}[H"]
        out.append(paint(f"  codegraph  {self.root.name}", CLAY) + "  " +
                   paint(f"{counts['files']} files · {counts['symbols']} symbols · "
                         f"{counts['calls']} calls", DIM))
        tabs = "  ".join(paint(f" {name} ", CLAY if i == self.view else DIM)
                         for i, name in enumerate(VIEWS))
        out.append("  " + tabs)
        out.append("  " + paint("-" * (width - 4), DIM))

        start = max(0, self.cursor - body + 3)
        for i, row in enumerate(self.rows[start:start + body], start):
            selected = i == self.cursor
            marker = paint(">", CLAY) if selected else " "
            label = row["label"][:width - 8]
            out.append(f" {marker} " + (paint(label, TEXT) if selected else paint(label, DIM)))

        out.append("")
        current = self.rows[self.cursor] if self.rows else {"detail": "", "path": ""}
        out.append("  " + paint((current.get("detail") or "")[:width - 4], DIM))
        out.append("  " + paint(self.message or
                                "up/down move · enter opens in Zed · tab switches view · i impact · r refresh · q quit",
                                OK if self.message else DIM))
        sys.stdout.write("\n".join(out))
        sys.stdout.flush()

    def open_selected(self):
        if not self.rows:
            return
        row = self.rows[self.cursor]
        if not row.get("path") or not ZED.exists():
            self.message = "nothing to open"
            return
        target = (self.root / row["path"]).resolve()
        arg = f"{target}:{row['line']}" if row.get("line") else str(target)
        os.spawnv(os.P_NOWAIT, str(ZED), [str(ZED), arg])
        self.message = f"opened {row['path']}"

    def show_impact(self):
        if not self.rows:
            return
        row = self.rows[self.cursor]
        target = row.get("path") or ""
        sys.stdout.write(f"{ESC}[2J{ESC}[H")
        print(context.impact(self.cg, target, 1200))
        print(paint("\n  any key to go back", DIM))
        read_key()

    def run(self):
        sys.stdout.write(f"{ESC}[?25l")
        try:
            while True:
                self.draw()
                key = read_key()
                self.message = ""
                if key in ("q", "\x03"):
                    break
                if key == "up":
                    self.cursor = max(0, self.cursor - 1)
                elif key == "down":
                    self.cursor = min(len(self.rows) - 1, self.cursor + 1)
                elif key in ("\t", "right"):
                    self.view = (self.view + 1) % len(VIEWS)
                    self.cursor = 0
                    self.refresh()
                elif key == "left":
                    self.view = (self.view - 1) % len(VIEWS)
                    self.cursor = 0
                    self.refresh()
                elif key in ("\r", "\n"):
                    self.open_selected()
                elif key == "i":
                    self.show_impact()
                elif key == "r":
                    self.cg = build(self.root)
                    self.cg.save(self.root / "CODEGRAPH.json")
                    self.refresh()
                    self.message = "reindexed"
                elif key == "a":
                    sys.stdout.write(f"{ESC}[2J{ESC}[H")
                    print(advise.render(advise.advise(self.cg, self.root, 7), self.cg))
                    print(paint("\n  any key to go back", DIM))
                    read_key()
        finally:
            sys.stdout.write(f"{ESC}[?25h{ESC}[2J{ESC}[H")
            sys.stdout.flush()


def run_tui(root: Path):
    index = root / "CODEGRAPH.json"
    cg = load(index) if index.exists() else build(root)
    Tui(cg, root).run()
