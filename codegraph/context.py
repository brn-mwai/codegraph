"""Context packs: turn the graph into token-budgeted text an LLM can act on."""

from __future__ import annotations

import networkx as nx

from .analyze import rank
from .graph import CodeGraph

CHARS_PER_TOKEN = 4


def estimate_tokens(text: str) -> int:
    return len(text) // CHARS_PER_TOKEN


def _fit(lines: list[str], budget_tokens: int) -> str:
    out, used = [], 0
    for line in lines:
        cost = estimate_tokens(line) + 1
        if used + cost > budget_tokens:
            out.append(f"... truncated at {budget_tokens} token budget")
            break
        out.append(line)
        used += cost
    return "\n".join(out)


def repo_map(cg: CodeGraph, budget_tokens: int = 2000, focus: list[str] | None = None) -> str:
    """Ranked structural overview. Focus files get their rank boosted, aider-style, so the
    map reorients around whatever is being worked on."""
    scores = rank(cg)
    if focus:
        for node, data in cg.graph.nodes(data=True):
            owner = node if data.get("type") == "file" else data.get("file")
            if any(owner and f in owner for f in focus):
                scores[node] = scores.get(node, 0) * 4 + 0.01

    per_file: dict[str, list[tuple[float, str]]] = {}
    file_score: dict[str, float] = {}
    for node, data in cg.graph.nodes(data=True):
        if data.get("type") != "symbol":
            continue
        score = scores.get(node, 0)
        per_file.setdefault(data["file"], []).append((score, node))
        file_score[data["file"]] = file_score.get(data["file"], 0) + score

    lines = [f"# repo map: {cg.root.name}", ""]
    for path in sorted(file_score, key=lambda p: file_score[p], reverse=True):
        data = cg.graph.nodes[path]
        deps = sum(1 for *_, d in cg.graph.in_edges(path, data=True) if d.get("type") == "imports")
        lines.append(f"{path}  [{data.get('language')}, {data.get('lines')} lines, {deps} dependents]")
        for score, node in sorted(per_file[path], reverse=True)[:8]:
            symbol = cg.graph.nodes[node]
            callers = sum(1 for *_, d in cg.graph.in_edges(node, data=True) if d.get("type") == "calls")
            lines.append(f"    {symbol['kind']:<8} {symbol['name']:<28} L{symbol['line']:<5} "
                         f"callers={callers}")
        lines.append("")
    return _fit(lines, budget_tokens)


def find_symbols(cg: CodeGraph, query: str, limit: int = 20) -> list[dict]:
    needle = query.lower()
    scores = rank(cg)
    hits = []
    for node, data in cg.graph.nodes(data=True):
        if data.get("type") != "symbol":
            continue
        if needle in data["name"].lower() or needle in node.lower():
            hits.append({"symbol": node, "kind": data["kind"], "file": data["file"],
                         "line": data["line"], "signature": data["signature"],
                         "rank": round(scores.get(node, 0), 6)})
    hits.sort(key=lambda h: h["rank"], reverse=True)
    return hits[:limit]


def symbol_context(cg: CodeGraph, symbol: str, depth: int = 1, budget_tokens: int = 1500) -> str:
    matches = [symbol] if symbol in cg.graph else [h["symbol"] for h in find_symbols(cg, symbol, 1)]
    if not matches:
        return f"no symbol matching '{symbol}'"
    target = matches[0]
    data = cg.graph.nodes[target]

    lines = [f"# {target}", f"{data['kind']} at {data['file']}:{data['line']}-{data.get('end_line')}",
             f"signature: {data['signature']}", ""]

    callers = [a for a, _, d in cg.graph.in_edges(target, data=True) if d.get("type") == "calls"]
    callees = [b for _, b, d in cg.graph.out_edges(target, data=True) if d.get("type") == "calls"]

    lines.append(f"## called by ({len(callers)})")
    lines += [f"- {c}  ({cg.graph.nodes[c]['file']}:{cg.graph.nodes[c]['line']})" for c in callers] or ["- (none)"]
    lines.append("")
    lines.append(f"## calls ({len(callees)})")
    lines += [f"- {c}  ({cg.graph.nodes[c]['file']}:{cg.graph.nodes[c]['line']})" for c in callees] or ["- (none)"]

    if depth > 1:
        ring = set()
        for node in callers + callees:
            ring |= set(cg.graph.predecessors(node)) | set(cg.graph.successors(node))
        ring -= {target, *callers, *callees}
        second = [n for n in ring if cg.graph.nodes[n].get("type") == "symbol"]
        lines += ["", f"## second ring ({len(second)})"]
        lines += [f"- {n}" for n in sorted(second)[:40]]

    siblings = [n for n in cg.graph.successors(data["file"])
                if cg.graph.nodes[n].get("type") == "symbol" and n != target]
    lines += ["", f"## same file ({len(siblings)})"]
    lines += [f"- {cg.graph.nodes[n]['kind']} {cg.graph.nodes[n]['name']} L{cg.graph.nodes[n]['line']}"
              for n in siblings[:25]]
    return _fit(lines, budget_tokens)


def impact(cg: CodeGraph, target: str, budget_tokens: int = 1200) -> str:
    """What breaks if this changes: reverse reachability over calls and imports."""
    if target not in cg.graph:
        hits = find_symbols(cg, target, 1)
        if not hits:
            return f"no file or symbol matching '{target}'"
        target = hits[0]["symbol"]

    reverse = cg.graph.reverse(copy=True)
    reachable = nx.descendants(reverse, target)
    direct = set(reverse.successors(target))
    files = sorted({cg.graph.nodes[n].get("file", n) for n in reachable
                    if cg.graph.nodes[n].get("type") in ("symbol", "file")})

    lines = [f"# impact of changing {target}", "",
             f"direct dependents: {len(direct)}",
             f"transitive dependents: {len(reachable)}",
             f"files touched: {len(files)}", "", "## direct"]
    lines += [f"- {n}" for n in sorted(direct)] or ["- (none)"]
    lines += ["", "## files in the blast radius"]
    lines += [f"- {f}" for f in files] or ["- (none)"]
    return _fit(lines, budget_tokens)


def entry_points(cg: CodeGraph) -> list[str]:
    files = cg.file_graph()
    return sorted(n for n in files.nodes if files.in_degree(n) == 0)
