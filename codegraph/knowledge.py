"""Turn a markdown vault into a link graph: notes are nodes, [[wikilinks]] are edges.

The same shape as the code graph, so the same ranking and views apply. Every edge
here is asserted - it was written in a file - and carries confidence 1.0. Inferred
edges, when they exist, must carry the rule that produced them and a lower score.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

import networkx as nx

WIKILINK = re.compile(r"\[\[([^\]|#]+)(?:[|#][^\]]*)?\]\]")
MD_LINK = re.compile(r"\[[^\]]*\]\(([^)]+\.md)\)")
HEADING = re.compile(r"^(#{1,6})\s+(.*)$", re.MULTILINE)
FRONTMATTER = re.compile(r"\A---\s*\n(.*?)\n---\s*\n", re.DOTALL)
SKIP_DIRS = {".git", "node_modules", "__pycache__", ".venv", "venv", "dist", "build", ".next"}


@dataclass
class Note:
    path: str
    title: str
    name: str
    kind: str
    description: str
    lines: int
    headings: int
    links: list[str] = field(default_factory=list)


def _frontmatter(text: str) -> dict[str, str]:
    """Top-level scalars plus one nested level, without taking a YAML dependency."""
    match = FRONTMATTER.match(text)
    if not match:
        return {}
    out: dict[str, str] = {}
    for line in match.group(1).splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        if ":" not in line:
            continue
        key, _, value = line.partition(":")
        value = value.strip().strip('"').strip("'")
        if value:
            out.setdefault(key.strip(), value)
    return out


def _read(path: Path, root: Path) -> Note:
    text = path.read_text(encoding="utf-8", errors="replace")
    meta = _frontmatter(text)
    headings = HEADING.findall(text)
    links = [m.strip() for m in WIKILINK.findall(text)]
    links += [Path(m).stem for m in MD_LINK.findall(text) if not m.startswith("http")]
    title = meta.get("name") or (headings[0][1].strip() if headings else path.stem)
    return Note(
        path=path.relative_to(root).as_posix(),
        title=title,
        name=meta.get("name", path.stem),
        kind=meta.get("type", "note"),
        description=meta.get("description", ""),
        lines=text.count("\n") + 1,
        headings=len(headings),
        links=links,
    )


def _collect(roots: list[Path]) -> list[tuple[Path, Note]]:
    notes = []
    for root in roots:
        for path in sorted(root.rglob("*.md")):
            if any(part in SKIP_DIRS for part in path.parts):
                continue
            notes.append((root, _read(path, root)))
    return notes


class KnowledgeGraph:
    def __init__(self, roots: list[Path], notes: list[tuple[Path, Note]]):
        self.roots = roots
        self.notes = [n for _, n in notes]
        self.owner = {n.path: r for r, n in notes}
        self.graph = nx.DiGraph()
        self._build()

    def _index(self) -> dict[str, str]:
        """Resolution order: frontmatter name, then filename stem, then title."""
        index: dict[str, str] = {}
        for note in self.notes:
            for key in (note.title, Path(note.path).stem, note.name):
                index.setdefault(key.lower(), note.path)
        return index

    @staticmethod
    def _normalize(parts: list[str]) -> str:
        out: list[str] = []
        for part in parts:
            if part == "..":
                if out:
                    out.pop()
            elif part not in ("", "."):
                out.append(part)
        return "/".join(out)

    def _resolve(self, source: str, target: str, index: dict[str, str]) -> str | None:
        """Wikilinks come in two dialects: a bare note name, or a path relative to the linker."""
        if "/" in target or "\\" in target:
            cleaned = target.replace("\\", "/")
            stem = cleaned[:-3] if cleaned.endswith(".md") else cleaned
            relative = self._normalize(Path(source).parent.as_posix().split("/") + stem.split("/"))
            for candidate in (f"{relative}.md", relative):
                if candidate in self.graph:
                    return candidate
            tail = stem.rsplit("/", 1)[-1]
            return index.get(tail.lower())
        bare = target[:-3] if target.endswith(".md") else target
        return index.get(bare.lower())

    def _build(self):
        for note in self.notes:
            self.graph.add_node(
                note.path, type="note", title=note.title, kind=note.kind,
                lines=note.lines, headings=note.headings, description=note.description,
            )
        index = self._index()
        self.broken: list[tuple[str, str]] = []
        for note in self.notes:
            for target in note.links:
                resolved = self._resolve(note.path, target, index)
                if resolved is None:
                    # A dangling [[link]] marks a note worth writing, not a parse failure.
                    self.broken.append((note.path, target))
                elif resolved != note.path:
                    if self.graph.has_edge(note.path, resolved):
                        self.graph[note.path][resolved]["weight"] += 1
                    else:
                        self.graph.add_edge(note.path, resolved, type="links", weight=1, confidence=1.0)

    def rank(self) -> dict[str, float]:
        if self.graph.number_of_edges() == 0:
            return {n: 0.0 for n in self.graph}
        return nx.pagerank(self.graph, weight="weight")

    def orphans(self) -> list[str]:
        return sorted(n for n in self.graph if self.graph.degree(n) == 0)

    def hubs(self, limit: int = 15) -> list[tuple[str, float, int, int]]:
        ranked = self.rank()
        rows = [(n, ranked[n], self.graph.in_degree(n), self.graph.out_degree(n)) for n in self.graph]
        return sorted(rows, key=lambda r: r[1], reverse=True)[:limit]

    def missing(self, limit: int = 15) -> list[tuple[str, int]]:
        """Dangling targets, most-requested first: the notes the vault keeps asking for."""
        counts: dict[str, int] = {}
        for _, target in self.broken:
            counts[target] = counts.get(target, 0) + 1
        return sorted(counts.items(), key=lambda kv: kv[1], reverse=True)[:limit]

    def counts(self) -> dict[str, int]:
        return {
            "notes": self.graph.number_of_nodes(),
            "links": self.graph.number_of_edges(),
            "broken_links": len(self.broken),
            "orphans": len(self.orphans()),
        }

    def to_dict(self) -> dict:
        ranked = self.rank()
        return {
            "roots": [str(r) for r in self.roots],
            "counts": self.counts(),
            "nodes": [{"id": n, "rank": round(ranked[n], 6), **d} for n, d in self.graph.nodes(data=True)],
            "edges": [{"from": a, "to": b, **d} for a, b, d in self.graph.edges(data=True)],
            "broken": [{"from": src, "target": tgt} for src, tgt in self.broken],
        }

    def save(self, path: Path) -> Path:
        path.write_text(json.dumps(self.to_dict(), indent=1), encoding="utf-8")
        return path

    def report(self) -> str:
        counts = self.counts()
        lines = [
            f"notes         {counts['notes']}",
            f"links         {counts['links']}",
            f"broken links  {counts['broken_links']}",
            f"orphans       {counts['orphans']} ({counts['orphans'] / max(counts['notes'], 1):.0%} of the vault)",
            "",
            "hubs (pagerank over the link graph)",
        ]
        for path, rank, incoming, outgoing in self.hubs():
            lines.append(f"  {rank:.5f}  in {incoming:>3}  out {outgoing:>3}  {path}")
        missing = self.missing()
        if missing:
            lines += ["", "most-requested notes that do not exist yet"]
            lines += [f"  {count:>3}x  [[{target}]]" for target, count in missing]
        return "\n".join(lines)


def build(roots: list[Path]) -> KnowledgeGraph:
    return KnowledgeGraph(roots, _collect(roots))
