"""Structural analysis over a CodeGraph: importance, clusters, cycles, hotspots, orphans."""

from __future__ import annotations

import networkx as nx

from .graph import CodeGraph

MAX_CYCLES = 40


def rank(cg: CodeGraph) -> dict[str, float]:
    """PageRank on the reversed graph: a symbol many things depend on scores high."""
    if cg.graph.number_of_nodes() == 0:
        return {}
    return nx.pagerank(cg.graph.reverse(copy=True), alpha=0.85, weight="weight")


def clusters(cg: CodeGraph) -> list[list[str]]:
    files = cg.file_graph()
    if files.number_of_nodes() == 0:
        return []
    undirected = files.to_undirected()
    communities = nx.community.louvain_communities(undirected, seed=42)
    return [sorted(c) for c in sorted(communities, key=len, reverse=True)]


def cycles(cg: CodeGraph) -> list[list[str]]:
    files = cg.file_graph()
    found = []
    for cycle in nx.simple_cycles(files):
        if len(cycle) > 1:
            found.append(cycle)
        if len(found) >= MAX_CYCLES:
            break
    return sorted(found, key=len, reverse=True)


def hotspots(cg: CodeGraph, limit: int = 25) -> list[dict]:
    scores = rank(cg)
    rows = []
    for node, data in cg.graph.nodes(data=True):
        if data.get("type") != "symbol":
            continue
        callers = sum(1 for a, _, d in cg.graph.in_edges(node, data=True) if d.get("type") == "calls")
        callees = sum(1 for _, b, d in cg.graph.out_edges(node, data=True) if d.get("type") == "calls")
        rows.append({
            "symbol": node, "kind": data.get("kind"), "signature": data.get("signature"),
            "file": data.get("file"), "line": data.get("line"),
            "callers": callers, "callees": callees, "rank": round(scores.get(node, 0), 6),
        })
    rows.sort(key=lambda r: (r["rank"], r["callers"]), reverse=True)
    return rows[:limit]


def orphans(cg: CodeGraph) -> list[str]:
    """Symbols nothing calls and no file imports; entry points show up here too."""
    out = []
    for node, data in cg.graph.nodes(data=True):
        if data.get("type") != "symbol":
            continue
        called = any(d.get("type") == "calls" for *_, d in cg.graph.in_edges(node, data=True))
        if not called and not data.get("name", "").startswith("_"):
            out.append(node)
    return sorted(out)


def churn_risk(cg: CodeGraph, limit: int = 20) -> list[dict]:
    """Files whose change would ripple furthest: transitive dependents in the import graph."""
    files = cg.file_graph()
    reverse = files.reverse(copy=True)
    rows = []
    for node in files.nodes:
        reach = len(nx.descendants(reverse, node))
        rows.append({"file": node, "dependents": files.in_degree(node),
                     "transitive_dependents": reach,
                     "lines": cg.graph.nodes[node].get("lines", 0)})
    rows.sort(key=lambda r: (r["transitive_dependents"], r["dependents"]), reverse=True)
    return rows[:limit]


def layers(cg: CodeGraph) -> dict[str, int]:
    """Longest path from an entry file; a rough architectural depth per file."""
    files = cg.file_graph()
    depth = {}
    try:
        order = list(nx.topological_sort(files))
    except nx.NetworkXUnfeasible:
        condensed = nx.condensation(files)
        order = []
        for group in nx.topological_sort(condensed):
            order.extend(condensed.nodes[group]["members"])
    for node in order:
        preds = [depth.get(p, 0) for p in files.predecessors(node)]
        depth[node] = max(preds, default=-1) + 1
    return depth


def summarize(cg: CodeGraph) -> dict:
    found_cycles = cycles(cg)
    return {
        "counts": cg.to_dict()["counts"],
        "clusters": len(clusters(cg)),
        "cycles": len(found_cycles),
        "largest_cycle": found_cycles[0] if found_cycles else [],
        "hotspots": hotspots(cg, 10),
        "churn_risk": churn_risk(cg, 10),
        "orphan_symbols": len(orphans(cg)),
    }
