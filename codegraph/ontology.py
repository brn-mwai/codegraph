"""Ontology layer: typed entities and typed relations with provenance.

The raw graph answers "what imports what". An LLM needs "what kind of thing is this, what
role does it play, and what is it connected to and why". Types and roles are inferred from
the repository itself rather than hardcoded, so the same vocabulary fits any codebase.
"""

from __future__ import annotations

import json
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

import networkx as nx

from .graph import CodeGraph

SCHEMA = {
    "entities": {
        "Repository": "the indexed root",
        "Module": "a directory that groups files",
        "File": "one source file",
        "Symbol": "a definition inside a file",
        "Role": "an inferred architectural role a module plays",
    },
    "symbol_kinds": ["function", "method", "class", "type", "interface", "enum", "trait"],
    "relations": {
        "CONTAINS": "Repository -> Module, Module -> File",
        "DEFINES": "File -> Symbol",
        "IMPORTS": "File -> File",
        "CALLS": "Symbol -> Symbol",
        "DEPENDS_ON": "Module -> Module, aggregated from IMPORTS",
        "PLAYS": "Module -> Role",
        "TESTS": "File -> File, inferred from test naming",
        "ENTRY_OF": "File -> Repository, nothing imports it",
    },
    "properties": {
        "File": ["language", "lines", "symbols", "dependents", "depth", "is_test"],
        "Symbol": ["kind", "line", "signature", "callers", "rank"],
        "Module": ["files", "lines", "fan_in", "fan_out", "role", "cohesion"],
    },
}

TEST_MARKERS = ("test", "spec", "__tests__", "_test.", ".test.", ".spec.")

# Role inference works on evidence, not on one directory name matching a list. Each rule
# contributes a score, and the highest-scoring role wins; ties fall back to "component".
ROLE_HINTS = {
    "entry": ("main", "index", "cli", "bin", "app", "server", "start", "__main__"),
    "interface": ("channel", "adapter", "route", "api", "controller", "handler", "gateway",
                  "endpoint", "transport", "rest", "graphql", "rpc"),
    "core": ("core", "domain", "service", "agent", "engine", "orchestr", "workflow", "logic"),
    "integration": ("integration", "client", "provider", "connector", "sdk", "vendor", "external"),
    "data": ("db", "store", "repo", "schema", "model", "migration", "cache", "persist", "entity"),
    "support": ("util", "helper", "lib", "config", "type", "infra", "shared", "common", "const"),
    "presentation": ("ui", "component", "view", "page", "screen", "widget", "template", "style"),
    "test": TEST_MARKERS,
}


@dataclass
class Entity:
    id: str
    type: str
    label: str
    props: dict = field(default_factory=dict)


@dataclass
class Relation:
    source: str
    target: str
    type: str
    props: dict = field(default_factory=dict)


def is_test(path: str) -> bool:
    lowered = path.lower()
    return any(marker in lowered for marker in TEST_MARKERS)


def infer_module_role(module: str, files_in: list[str], fan_in: int, fan_out: int,
                      total_files: int) -> tuple[str, float, list[str]]:
    """Score every candidate role from three kinds of evidence: what the paths are called,
    which way dependencies point, and whether the files look like tests."""
    scores: Counter[str] = Counter()
    evidence: list[str] = []
    haystack = (module + " " + " ".join(Path(f).name for f in files_in)).lower()

    for role, hints in ROLE_HINTS.items():
        hits = [hint for hint in hints if hint in haystack]
        if hits:
            scores[role] += 2 * len(hits)
            evidence.append(f"name matches {role}: {', '.join(hits[:3])}")

    if all(is_test(f) for f in files_in) and files_in:
        scores["test"] += 6
        evidence.append("every file looks like a test")

    # A module nothing imports, that imports plenty, is where execution starts.
    if fan_in == 0 and fan_out > 0:
        scores["entry"] += 3
        evidence.append("nothing imports it and it imports others")
    # The inverse is a leaf everyone leans on.
    if fan_out == 0 and fan_in >= 2:
        scores["support"] += 3
        evidence.append(f"{fan_in} modules depend on it, it depends on nothing")
    if fan_in >= max(3, total_files * 0.05) and fan_out >= 3:
        scores["core"] += 2
        evidence.append("high traffic in both directions")

    if not scores:
        return "component", 0.0, ["no signal, defaulted"]
    role, top = scores.most_common(1)[0]
    confidence = round(min(1.0, top / 8), 2)
    return role, confidence, evidence[:4]


class Ontology:
    def __init__(self, cg: CodeGraph):
        self.cg = cg
        self.entities: dict[str, Entity] = {}
        self.relations: list[Relation] = []
        self._build()

    def add(self, entity: Entity):
        self.entities[entity.id] = entity

    def link(self, source: str, target: str, relation: str, **props):
        self.relations.append(Relation(source, target, relation, props))

    def _build(self):
        cg = self.cg
        files = cg.file_graph()
        repo = f"repo:{cg.root.name}"
        self.add(Entity(repo, "Repository", cg.root.name,
                        {"path": str(cg.root), "files": len(cg.files())}))

        ranks = nx.pagerank(cg.graph.reverse(copy=True), alpha=0.85) if cg.graph.number_of_nodes() else {}
        modules: dict[str, list[str]] = {}
        for path in cg.files():
            modules.setdefault(path.rsplit("/", 1)[0] if "/" in path else ".", []).append(path)

        for path in cg.files():
            data = cg.graph.nodes[path]
            symbols = [n for n in cg.graph.successors(path)
                       if cg.graph.nodes[n].get("type") == "symbol"]
            entity_id = f"file:{path}"
            self.add(Entity(entity_id, "File", Path(path).name, {
                "path": path, "language": data.get("language"), "lines": data.get("lines"),
                "symbols": len(symbols), "dependents": files.in_degree(path),
                "dependencies": files.out_degree(path), "is_test": is_test(path),
            }))
            if files.in_degree(path) == 0:
                self.link(entity_id, repo, "ENTRY_OF")
            for symbol in symbols:
                sym = cg.graph.nodes[symbol]
                sym_id = f"symbol:{symbol}"
                self.add(Entity(sym_id, "Symbol", sym["name"], {
                    "kind": sym.get("kind"), "file": path, "line": sym.get("line"),
                    "signature": sym.get("signature"),
                    "callers": sum(1 for *_, d in cg.graph.in_edges(symbol, data=True)
                                   if d.get("type") == "calls"),
                    "rank": round(ranks.get(symbol, 0), 6),
                }))
                self.link(entity_id, sym_id, "DEFINES", line=sym.get("line"))

        for module, members in modules.items():
            module_id = f"module:{module}"
            fan_in = sum(1 for f in members for _ in files.in_edges(f))
            fan_out = sum(1 for f in members for _ in files.out_edges(f))
            internal = sum(1 for a, b in files.edges()
                           if a in members and b in members)
            role, confidence, evidence = infer_module_role(
                module, members, fan_in, fan_out, len(cg.files()))
            self.add(Entity(module_id, "Module", module.split("/")[-1] or ".", {
                "path": module, "files": len(members),
                "lines": sum(cg.graph.nodes[f].get("lines", 0) for f in members),
                "fan_in": fan_in, "fan_out": fan_out,
                "cohesion": round(internal / max(1, fan_in + fan_out), 2),
                "role": role, "role_confidence": confidence, "role_evidence": evidence,
            }))
            self.link(repo, module_id, "CONTAINS")
            for member in members:
                self.link(module_id, f"file:{member}", "CONTAINS")
            role_id = f"role:{role}"
            if role_id not in self.entities:
                self.add(Entity(role_id, "Role", role, {"description": ROLE_DESCRIPTIONS.get(role, "")}))
            self.link(module_id, role_id, "PLAYS", confidence=confidence, evidence=evidence)

        for a, b, data in cg.graph.edges(data=True):
            if data.get("type") == "imports":
                self.link(f"file:{a}", f"file:{b}", "IMPORTS")
                if is_test(a) and not is_test(b):
                    self.link(f"file:{a}", f"file:{b}", "TESTS")
            elif data.get("type") == "calls":
                self.link(f"symbol:{a}", f"symbol:{b}", "CALLS", weight=data.get("weight", 1))

        module_of = {f: m for m, members in modules.items() for f in members}
        aggregated: dict[tuple[str, str], int] = {}
        for a, b in files.edges():
            ma, mb = module_of.get(a), module_of.get(b)
            if ma and mb and ma != mb:
                aggregated[(ma, mb)] = aggregated.get((ma, mb), 0) + 1
        for (ma, mb), count in aggregated.items():
            self.link(f"module:{ma}", f"module:{mb}", "DEPENDS_ON", count=count)

    def by_type(self, entity_type: str) -> list[Entity]:
        return [e for e in self.entities.values() if e.type == entity_type]

    def relations_of(self, entity_id: str, relation: str | None = None) -> list[Relation]:
        return [r for r in self.relations
                if (r.source == entity_id or r.target == entity_id)
                and (relation is None or r.type == relation)]

    def neighbourhood(self, entity_id: str, hops: int = 1) -> dict:
        frontier, seen = {entity_id}, {entity_id}
        for _ in range(hops):
            nxt = set()
            for relation in self.relations:
                if relation.source in frontier:
                    nxt.add(relation.target)
                elif relation.target in frontier:
                    nxt.add(relation.source)
            frontier = nxt - seen
            seen |= nxt
        return {"root": entity_id, "entities": [self.entities[e].__dict__
                                                for e in seen if e in self.entities]}

    def to_dict(self) -> dict:
        roles = Counter(e.props.get("role") for e in self.by_type("Module"))
        return {
            "schema": SCHEMA,
            "repository": self.cg.root.name,
            "counts": {
                "entities": len(self.entities),
                "relations": len(self.relations),
                "by_type": dict(Counter(e.type for e in self.entities.values())),
                "by_relation": dict(Counter(r.type for r in self.relations)),
                "roles": dict(roles),
            },
            "entities": [e.__dict__ for e in self.entities.values()],
            "relations": [r.__dict__ for r in self.relations],
        }

    def summary(self) -> str:
        data = self.to_dict()
        counts = data["counts"]
        lines = [f"# ontology: {data['repository']}", "",
                 f"{counts['entities']} entities, {counts['relations']} relations", "",
                 "## entity types"]
        lines += [f"- {name}: {count}" for name, count in sorted(counts["by_type"].items())]
        lines += ["", "## relation types"]
        lines += [f"- {name}: {count}" for name, count in sorted(counts["by_relation"].items())]
        lines += ["", "## inferred roles", "",
                  "| role | modules | representative | confidence |",
                  "|------|---------|----------------|------------|"]
        for role in sorted(counts["roles"], key=counts["roles"].get, reverse=True):
            sample = [m for m in self.by_type("Module") if m.props.get("role") == role]
            best = max(sample, key=lambda m: m.props.get("role_confidence", 0))
            lines.append(f"| {role} | {counts['roles'][role]} | `{best.props['path']}` | "
                         f"{best.props.get('role_confidence')} |")
        return "\n".join(lines)


ROLE_DESCRIPTIONS = {
    "entry": "where execution starts",
    "interface": "boundary with the outside world",
    "core": "domain logic the product is about",
    "integration": "talks to third-party systems",
    "data": "persistence and schema",
    "support": "shared helpers everything leans on",
    "presentation": "what a user sees",
    "test": "verification",
    "component": "unclassified building block",
}


def build(cg: CodeGraph) -> Ontology:
    return Ontology(cg)


def save(ontology: Ontology, root: Path) -> tuple[Path, Path]:
    json_path = root / "CODEGRAPH-ONTOLOGY.json"
    md_path = root / "CODEGRAPH-ONTOLOGY.md"
    json_path.write_text(json.dumps(ontology.to_dict(), indent=1), encoding="utf-8")
    md_path.write_text(ontology.summary() + "\n", encoding="utf-8")
    return json_path, md_path
