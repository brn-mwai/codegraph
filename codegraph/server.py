"""Local viewer server: serves the network page, keeps it live, opens nodes in Zed.

A static file cannot launch an editor or notice edits, so the page talks to this loopback
server: it re-indexes on file change and streams the new version over SSE. 127.0.0.1 only.
"""

from __future__ import annotations

import json
import queue
import subprocess
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from . import advise, analyze, view
from .graph import CodeGraph, build, load
from .watch import RepoWatcher

ZED = Path.home() / "AppData/Local/Programs/Zed/bin/zed.exe"

HELP = """commands
  map [budget]          ranked structural overview
  advise                the next move, ranked by payoff over effort
  stats                 hotspots, cycles, churn risk
  symbol <name>         definition, callers, callees
  impact <file|symbol>  blast radius of a change
  search <query>        symbol search, ranked
  hotspots [n]          most depended-upon symbols
  cycles                import cycles
  flow                  platform flow between roles, plus a mermaid chart
  rules                 architecture contract check
  open <file> [line]    open it in Zed
  ontology              typed entities, relations and inferred roles
  def <name>            where a symbol is defined
  refs <name>           everywhere a symbol is referenced
  keys                  keyboard shortcuts
  clear                 clear this console"""

KEYS = """views
  1  folders     one node per directory, the altitude to start at
  2  tree        file tree with sizes and symbol counts
  3  flow        role-to-role data flow across the platform
  4  imports     file import graph, force layout
  5  calls       symbol call graph
  6  layers      columns by dependency depth
  7  treemap     rectangles sized by lines
  8  matrix      who imports whom
  9  radial      package ring, radius by depth

everywhere
  ~ or `        toggle this console
  ?             this list
  double-click  open that file in Zed
  right-click   run impact on that node
  drag / wheel  pan / zoom
  up / down     command history in the console"""


def _zed_target(root: Path, path: str, line: str | None) -> str:
    target = (root / path).resolve()
    return f"{target}:{line}" if line and str(line).isdigit() else str(target)


def _open_in_zed(root: Path, path: str, line: str | None) -> bool:
    if not ZED.exists():
        return False
    subprocess.Popen([str(ZED), _zed_target(root, path, line)],
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    return True


def run_command(cg: CodeGraph, root: Path, command: str) -> str:
    from . import context, rules

    if not command:
        return ""
    head, _, rest = command.partition(" ")
    head, rest = head.lower(), rest.strip()

    if head in ("help", "?"):
        return HELP
    if head == "keys":
        return KEYS
    if head == "map":
        return context.repo_map(cg, int(rest) if rest.isdigit() else 2000)
    if head == "advise":
        return advise.render(advise.advise(cg, root, 7), cg)
    if head == "stats":
        return json.dumps(analyze.summarize(cg), indent=1)
    if head == "symbol":
        return context.symbol_context(cg, rest) if rest else "usage: symbol <name>"
    if head == "impact":
        return context.impact(cg, rest) if rest else "usage: impact <file|symbol>"
    if head == "search":
        hits = context.find_symbols(cg, rest, 25) if rest else []
        return "\n".join(f"{h['rank']:.5f}  {h['kind']:<8} {h['symbol']}  L{h['line']}"
                         for h in hits) or "no matches"
    if head == "hotspots":
        limit = int(rest) if rest.isdigit() else 15
        return "\n".join(f"{h['rank']:.5f}  {h['callers']:>3} callers  {h['symbol']}"
                         for h in analyze.hotspots(cg, limit))
    if head == "flow":
        model = view.build_flow(cg, cg.file_graph())
        lines = [f"{n['label']:<12} {n['files']:>4} files  {n['lines']:>6} lines  "
                 f"top: {', '.join(Path(f).name for f in n['top'][:3])}" for n in model["nodes"]]
        lines.append("")
        lines += [f"{e['from']:>12} -> {e['to']:<12} {e['count']} imports"
                  for e in model["edges"]]
        lines += ["", view.mermaid(cg)]
        return "\n".join(lines)
    if head == "ontology":
        from . import ontology as onto
        return onto.build(cg).summary()
    if head == "def":
        from . import navigate
        hits = navigate.definitions(cg, rest)
        return "\n".join(f"{h['file']}:{h['line']}  {h['kind']:<9} {h['signature']}"
                         for h in hits) or f"no definition of '{rest}'"
    if head == "refs":
        from . import navigate
        return navigate.where_used(cg, rest) if rest else "usage: refs <name>"
    if head == "cycles":
        found = analyze.cycles(cg)
        return "\n".join(" -> ".join(c) for c in found) or "no cycles"
    if head == "rules":
        loaded = rules.load_rules(root)
        if not loaded:
            return f"no {rules.RULES_FILE} in this repo. run: codegraph rules --init"
        return rules.report(rules.check(cg, loaded), loaded)
    if head == "open":
        parts = rest.rsplit(" ", 1)
        path, line = (parts[0], parts[1]) if len(parts) == 2 and parts[1].isdigit() else (rest, None)
        if not path:
            return "usage: open <file> [line]"
        return f"opened {path}" + (f":{line}" if line else "") if _open_in_zed(root, path, line) \
            else "zed cli not found"
    return f"unknown command: {head}. type help"


def make_handler(watcher: RepoWatcher, root: Path, page: str, subscribers: list):
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *_):
            pass

        def _send(self, body: bytes, content_type: str, status: int = 200):
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            parsed = urlparse(self.path)
            params = parse_qs(parsed.query)
            cg = watcher.current()

            if parsed.path in ("/", "/index.html"):
                self._send(page.encode("utf-8"), "text/html; charset=utf-8")
                return

            if parsed.path == "/events":
                self._stream_events()
                return

            if parsed.path == "/api/graph":
                self._send(json.dumps(view.payload(cg)).encode("utf-8"), "application/json")
                return

            if parsed.path == "/open":
                path = (params.get("path") or [""])[0]
                line = (params.get("line") or [None])[0]
                if not path:
                    self._send(b'{"ok":false,"error":"no path"}', "application/json", 400)
                elif _open_in_zed(root, path, line):
                    self._send(json.dumps({"ok": True, "path": path, "line": line}).encode(),
                               "application/json")
                else:
                    self._send(b'{"ok":false,"error":"zed cli not found"}', "application/json", 500)
                return

            if parsed.path == "/api/exec":
                self._send(run_command(cg, root, (params.get("cmd") or [""])[0].strip())
                           .encode("utf-8"), "text/plain; charset=utf-8")
                return

            if parsed.path == "/api/advise":
                self._send(advise.to_json(advise.advise(cg, root, 7)).encode("utf-8"),
                           "application/json")
                return

            if parsed.path == "/api/stats":
                self._send(json.dumps(analyze.summarize(cg), indent=1).encode("utf-8"),
                           "application/json")
                return

            self._send(b"not found", "text/plain", 404)

        def _stream_events(self):
            channel: queue.Queue = queue.Queue()
            subscribers.append(channel)
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("Connection", "keep-alive")
            self.end_headers()
            try:
                while True:
                    try:
                        message = channel.get(timeout=20)
                    except queue.Empty:
                        message = "ping"
                    self.wfile.write(f"data: {message}\n\n".encode())
                    self.wfile.flush()
            except (BrokenPipeError, ConnectionResetError, OSError):
                pass
            finally:
                if channel in subscribers:
                    subscribers.remove(channel)

    return Handler


def serve_view(root: Path, port: int = 7777, open_browser: bool = True) -> None:
    index = root / "CODEGRAPH.json"
    cg = load(index) if index.exists() else build(root)

    watcher = RepoWatcher(root)
    watcher.set_graph(cg)
    subscribers: list[queue.Queue] = []
    watcher.start(lambda version: [channel.put(str(version)) for channel in list(subscribers)])

    page = view.build_page(cg, open_endpoint="/open")
    httpd = ThreadingHTTPServer(("127.0.0.1", port), make_handler(watcher, root, page, subscribers))
    httpd.daemon_threads = True

    url = f"http://127.0.0.1:{port}/"
    print(f"codegraph viewer on {url}")
    print("  double-click a node opens it in Zed, right-click runs impact, ~ opens the console")
    print("  watching for edits: the graph reindexes and refreshes itself. ctrl-c to stop")
    if open_browser:
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nstopped")
    finally:
        watcher.stop()
        httpd.server_close()
