"""Turn parsed facts into a symbol-and-file graph, with import resolution."""

from __future__ import annotations

import json
from dataclasses import asdict
from pathlib import Path

import networkx as nx

from .parse import FileFacts, parse_repo

JS_SUFFIXES = (".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs")
INDEX_NAMES = tuple(f"index{s}" for s in JS_SUFFIXES) + ("__init__.py",)


def _tsconfig_aliases(root: Path) -> dict[str, str]:
    config = root / "tsconfig.json"
    if not config.exists():
        return {}
    raw = config.read_text(encoding="utf-8", errors="replace")
    cleaned = "\n".join(line for line in raw.splitlines() if not line.strip().startswith("//"))
    try:
        parsed = json.loads(cleaned)
    except json.JSONDecodeError:
        return {}
    options = parsed.get("compilerOptions", {})
    base = options.get("baseUrl", ".")
    aliases = {}
    for pattern, targets in (options.get("paths") or {}).items():
        if targets:
            aliases[pattern.rstrip("*").rstrip("/")] = str(Path(base) / targets[0].rstrip("*").rstrip("/"))
    return aliases


class CodeGraph:
    def __init__(self, root: Path, facts: list[FileFacts]):
        self.root = root
        self.facts = facts
        self.by_path = {f.path: f for f in facts}
        self.graph = nx.DiGraph()
        self._aliases = _tsconfig_aliases(root)
        self._build()

    def _resolve_import(self, source_file: str, target: str) -> str | None:
        if not target:
            return None
        base = Path(source_file).parent

        for alias, replacement in self._aliases.items():
            if alias and target.startswith(alias):
                target = target.replace(alias, replacement, 1)
                base = Path(".")
                break

        if target.startswith("."):
            candidate = (base / target).as_posix()
        elif target.replace(".", "/") + ".py" in self.by_path:
            candidate = target.replace(".", "/")
        else:
            candidate = target.lstrip("/")

        candidate = candidate.replace("\\", "/").replace("//", "/")
        while candidate.startswith("./"):
            candidate = candidate[2:]
        parts: list[str] = []
        for part in candidate.split("/"):
            if part == "..":
                if parts:
                    parts.pop()
            elif part not in ("", "."):
                parts.append(part)
        candidate = "/".join(parts)

        if candidate in self.by_path:
            return candidate
        stem = candidate.rsplit(".", 1)[0] if candidate.endswith(JS_SUFFIXES) else candidate
        for suffix in (".py", *JS_SUFFIXES):
            if stem + suffix in self.by_path:
                return stem + suffix
        for index in INDEX_NAMES:
            if f"{stem}/{index}" in self.by_path:
                return f"{stem}/{index}"
        return None

    def _build(self):
        for facts in self.facts:
            self.graph.add_node(facts.path, type="file", language=facts.language, lines=facts.lines)
            for definition in facts.definitions:
                node = f"{facts.path}::{definition.name}"
                self.graph.add_node(
                    node, type="symbol", kind=definition.kind, name=definition.name,
                    file=facts.path, line=definition.line, end_line=definition.end_line,
                    signature=definition.signature,
                )
                self.graph.add_edge(facts.path, node, type="defines")

        self.unresolved_imports = 0
        self.external_imports = 0
        for facts in self.facts:
            for target in facts.imports:
                resolved = self._resolve_import(facts.path, target)
                if resolved and resolved != facts.path:
                    self.graph.add_edge(facts.path, resolved, type="imports")
                elif not resolved:
                    # A bare specifier that resolves nowhere in-tree is a third-party package,
                    # not a broken link; only in-repo references count as unresolved.
                    internal = target.startswith(".") or any(
                        target.startswith(alias) for alias in self._aliases)
                    if internal:
                        self.unresolved_imports += 1
                    else:
                        self.external_imports += 1

        by_name: dict[str, list[str]] = {}
        for node, data in self.graph.nodes(data=True):
            if data.get("type") == "symbol":
                by_name.setdefault(data["name"], []).append(node)

        self.ambiguous_calls = 0
        for facts in self.facts:
            local = {d.name: f"{facts.path}::{d.name}" for d in facts.definitions}
            imported = {t for _, t, d in self.graph.out_edges(facts.path, data=True)
                        if d.get("type") == "imports"}
            for callee, line in facts.calls:
                caller = self._enclosing(facts, line)
                if not caller:
                    continue
                target = local.get(callee)
                if not target:
                    candidates = [c for c in by_name.get(callee, []) if self.graph.nodes[c]["file"] in imported]
                    if len(candidates) == 1:
                        target = candidates[0]
                    elif not candidates and len(by_name.get(callee, [])) == 1:
                        target = by_name[callee][0]
                    elif len(candidates) > 1:
                        self.ambiguous_calls += 1
                if target and target != caller:
                    if self.graph.has_edge(caller, target):
                        self.graph[caller][target]["weight"] = self.graph[caller][target].get("weight", 1) + 1
                    else:
                        self.graph.add_edge(caller, target, type="calls", weight=1)

    @staticmethod
    def _enclosing(facts: FileFacts, line: int) -> str | None:
        best = None
        for definition in facts.definitions:
            if definition.line <= line <= definition.end_line:
                if best is None or definition.line > best.line:
                    best = definition
        return f"{facts.path}::{best.name}" if best else None

    def files(self) -> list[str]:
        return [n for n, d in self.graph.nodes(data=True) if d.get("type") == "file"]

    def symbols(self) -> list[str]:
        return [n for n, d in self.graph.nodes(data=True) if d.get("type") == "symbol"]

    def file_graph(self) -> nx.DiGraph:
        sub = nx.DiGraph()
        sub.add_nodes_from((n, self.graph.nodes[n]) for n in self.files())
        for a, b, data in self.graph.edges(data=True):
            if data.get("type") == "imports":
                sub.add_edge(a, b, type="imports")
            elif data.get("type") == "calls":
                fa, fb = self.graph.nodes[a]["file"], self.graph.nodes[b]["file"]
                if fa != fb:
                    sub.add_edge(fa, fb, type="calls")
        return sub

    def to_dict(self) -> dict:
        return {
            "root": str(self.root),
            "counts": {
                "files": len(self.files()),
                "symbols": len(self.symbols()),
                "imports": sum(1 for *_, d in self.graph.edges(data=True) if d.get("type") == "imports"),
                "calls": sum(1 for *_, d in self.graph.edges(data=True) if d.get("type") == "calls"),
                "unresolved_imports": self.unresolved_imports,
                "external_imports": getattr(self, "external_imports", 0),
                "ambiguous_calls": self.ambiguous_calls,
            },
            "nodes": [{"id": n, **d} for n, d in self.graph.nodes(data=True)],
            "edges": [{"from": a, "to": b, **d} for a, b, d in self.graph.edges(data=True)],
        }

    def save(self, path: Path):
        path.write_text(json.dumps(self.to_dict(), indent=1), encoding="utf-8")


def build(root: Path) -> CodeGraph:
    return CodeGraph(root, parse_repo(root))


def load(path: Path) -> CodeGraph:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    graph = CodeGraph.__new__(CodeGraph)
    graph.root = Path(data["root"])
    graph.facts = []
    graph.by_path = {}
    graph.unresolved_imports = data["counts"].get("unresolved_imports", 0)
    graph.external_imports = data["counts"].get("external_imports", 0)
    graph.ambiguous_calls = data["counts"].get("ambiguous_calls", 0)
    graph.graph = nx.DiGraph()
    for node in data["nodes"]:
        graph.graph.add_node(node.pop("id"), **node)
    for edge in data["edges"]:
        graph.graph.add_edge(edge.pop("from"), edge.pop("to"), **edge)
    return graph
