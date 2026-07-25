"""Synthesis, not decoration: read the graph and return the next move, ranked by payoff.

A map shows everything and decides nothing. Every finding here carries an estimated payoff,
an effort, the exact files to open, and the instruction an agent can execute directly.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path

import networkx as nx

from . import analyze, rules
from .graph import CodeGraph


@dataclass
class Move:
    title: str
    why: str
    action: str
    files: list[str]
    payoff: int
    effort: int
    kind: str
    evidence: dict = field(default_factory=dict)

    @property
    def score(self) -> float:
        return round(self.payoff / max(1, self.effort), 2)


def _god_files(cg: CodeGraph, files: nx.DiGraph) -> list[Move]:
    moves = []
    for node in files.nodes:
        data = cg.graph.nodes[node]
        lines = data.get("lines", 0)
        fan_out = files.out_degree(node)
        dependents = files.in_degree(node)
        if lines < 400 or fan_out < 8:
            continue
        symbols = [n for n in cg.graph.successors(node)
                   if cg.graph.nodes[n].get("type") == "symbol"]
        moves.append(Move(
            title=f"Split {node}",
            why=f"{lines} lines, imports {fan_out} modules, {dependents} files depend on it. "
                f"Every change here risks {dependents} callers and costs the agent a large read.",
            action=f"Extract the {len(symbols)} symbols in {node} into cohesive modules by "
                   f"responsibility, keeping the public names re-exported so callers do not move.",
            files=[node],
            payoff=min(10, 3 + dependents // 2 + lines // 400),
            effort=min(10, 3 + fan_out // 6),
            kind="split",
            evidence={"lines": lines, "fan_out": fan_out, "dependents": dependents,
                      "symbols": len(symbols)},
        ))
    return moves


def _cycles(cg: CodeGraph) -> list[Move]:
    moves = []
    for cycle in analyze.cycles(cg)[:5]:
        moves.append(Move(
            title=f"Break import cycle across {len(cycle)} files",
            why="Cyclic imports block incremental builds, defeat lazy loading and make any "
                "reasoning about ownership circular.",
            action=f"Invert one edge in {' -> '.join(cycle[:4])}: move the shared type or "
                   f"interface into a leaf module both sides import.",
            files=cycle,
            payoff=8,
            effort=min(8, 2 + len(cycle)),
            kind="cycle",
            evidence={"cycle": cycle},
        ))
    return moves


def _untested_hotspots(cg: CodeGraph, files: nx.DiGraph) -> list[Move]:
    test_files = [f for f in files.nodes
                  if "test" in f.lower() or "spec" in f.lower() or "__tests__" in f.lower()]
    tested = set()
    for test in test_files:
        tested |= set(files.successors(test))

    moves = []
    for hotspot in analyze.hotspots(cg, 40):
        owner = hotspot["file"]
        if owner in tested or hotspot["callers"] < 3:
            continue
        moves.append(Move(
            title=f"Cover {hotspot['symbol'].split('::')[-1]} with tests",
            why=f"{hotspot['callers']} call sites depend on it and no test file imports "
                f"{owner}. It is load-bearing and unverified.",
            action=f"Write tests for {hotspot['symbol']} covering its callers' assumptions "
                   f"before any refactor touches it.",
            files=[owner],
            payoff=min(10, 4 + hotspot["callers"]),
            effort=3,
            kind="test",
            evidence={"callers": hotspot["callers"], "rank": hotspot["rank"],
                      "line": hotspot["line"]},
        ))
        if len(moves) >= 5:
            break
    return moves


def _architecture(cg: CodeGraph, root: Path) -> list[Move]:
    loaded = rules.load_rules(root)
    if not loaded:
        return [Move(
            title="Declare the architecture contract",
            why="Nothing machine-checkable defines which layer may import which, so every "
                "agent invents its own answer and drift is invisible.",
            action="Run `codegraph rules --init`, edit the layer globs to match this repo, "
                   "then wire `codegraph rules --strict` into CI.",
            files=[rules.RULES_FILE],
            payoff=7,
            effort=2,
            kind="contract",
        )]
    violations = rules.check(cg, loaded)
    if not violations:
        return []
    by_rule: dict[str, list[dict]] = {}
    for violation in violations:
        by_rule.setdefault(violation["rule"], []).append(violation)
    moves = []
    for rule, group in by_rule.items():
        worst = group[0]
        moves.append(Move(
            title=f"Fix {len(group)} {rule} violations",
            why=f"The contract in {rules.RULES_FILE} is being broken, starting with "
                f"{worst['from']}: {worst['detail']}.",
            action=f"Resolve the {rule} violations listed by `codegraph rules`, worst first.",
            files=sorted({v["from"] for v in group})[:8],
            payoff=9 if worst["severity"] == "high" else 5,
            effort=min(9, 2 + len(group) // 3),
            kind="violation",
            evidence={"count": len(group), "sample": group[:3]},
        ))
    return moves


def _orphans(cg: CodeGraph, files: nx.DiGraph) -> list[Move]:
    dead = [f for f in files.nodes
            if files.in_degree(f) == 0 and files.out_degree(f) == 0
            and not any(k in f.lower() for k in ("main", "index", "cli", "setup", "conf"))]
    if len(dead) < 3:
        return []
    return [Move(
        title=f"Retire {len(dead)} disconnected files",
        why="Nothing imports them and they import nothing. They still cost review time, "
            "search noise and agent context on every task.",
        action="Confirm each is unreachable from an entry point, then delete or move it "
               "behind an explicit archive directory.",
        files=sorted(dead)[:10],
        payoff=4,
        effort=2,
        kind="cleanup",
        evidence={"count": len(dead)},
    )]


def _entry_risk(cg: CodeGraph, files: nx.DiGraph) -> list[Move]:
    risky = [row for row in analyze.churn_risk(cg, 5) if row["transitive_dependents"] >= 8]
    if not risky:
        return []
    top = risky[0]
    return [Move(
        title=f"Stabilize {top['file']} behind an interface",
        why=f"{top['transitive_dependents']} files transitively depend on it. It is the "
            f"single highest-blast-radius file in the repo.",
        action=f"Freeze its public surface: define the interface it must satisfy, add tests "
               f"against that interface, then refactor behind it.",
        files=[top["file"]],
        payoff=min(10, 5 + top["transitive_dependents"] // 5),
        effort=5,
        kind="stabilize",
        evidence=top,
    )]


def advise(cg: CodeGraph, root: Path, limit: int = 7) -> list[Move]:
    files = cg.file_graph()
    moves = (_architecture(cg, root) + _cycles(cg) + _entry_risk(cg, files)
             + _untested_hotspots(cg, files) + _god_files(cg, files) + _orphans(cg, files))
    moves.sort(key=lambda m: (m.score, m.payoff), reverse=True)
    return moves[:limit]


def render(moves: list[Move], cg: CodeGraph) -> str:
    counts = cg.to_dict()["counts"]
    if not moves:
        return (f"# next move\n\nNothing scored above the noise floor. "
                f"{counts['files']} files, {counts['symbols']} symbols, no cycles, "
                f"no contract violations.")

    top = moves[0]
    lines = [
        "# the move",
        "",
        f"**{top.title}**  (payoff {top.payoff}/10, effort {top.effort}/10, score {top.score})",
        "",
        top.why,
        "",
        f"Do this: {top.action}",
        "",
        "Files: " + ", ".join(f"`{f}`" for f in top.files[:6]),
        "",
        "---",
        "",
        f"## queue ({len(moves) - 1} more)",
        "",
    ]
    for move in moves[1:]:
        lines.append(f"- **{move.title}** - score {move.score} "
                     f"(payoff {move.payoff}, effort {move.effort}). {move.action}")
    lines += ["", "---", "",
              f"_graph: {counts['files']} files, {counts['symbols']} symbols, "
              f"{counts['imports']} imports, {counts['calls']} calls_"]
    return "\n".join(lines)


def to_json(moves: list[Move]) -> str:
    return json.dumps([{**asdict(m), "score": m.score} for m in moves], indent=1)
