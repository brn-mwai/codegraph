"""MCP server: the same graph, exposed as tools an agent can call mid-task."""

from __future__ import annotations

import json
from pathlib import Path

from mcp.server.fastmcp import FastMCP

from . import analyze, context, rules, view
from .graph import CodeGraph, build, load

DEFAULT_INDEX = "CODEGRAPH.json"


def serve(root: Path):
    app = FastMCP("codegraph")
    state: dict[str, CodeGraph | None] = {"graph": None}

    def graph() -> CodeGraph:
        if state["graph"] is None:
            index = root / DEFAULT_INDEX
            state["graph"] = load(index) if index.exists() else build(root)
        return state["graph"]

    @app.tool()
    def reindex() -> str:
        """Reparse the repository and refresh the graph. Call after large edits."""
        cg = build(root)
        cg.save(root / DEFAULT_INDEX)
        state["graph"] = cg
        return json.dumps(cg.to_dict()["counts"])

    @app.tool()
    def repo_map(budget_tokens: int = 2000, focus: str = "") -> str:
        """Ranked structural overview of the repo. Pass focus as a comma-separated file list
        to bias the ranking toward what you are working on."""
        files = [f.strip() for f in focus.split(",") if f.strip()]
        return context.repo_map(graph(), budget_tokens, files or None)

    @app.tool()
    def symbol_context(name: str, depth: int = 1, budget_tokens: int = 1500) -> str:
        """Definition, callers, callees and file siblings for one symbol."""
        return context.symbol_context(graph(), name, depth, budget_tokens)

    @app.tool()
    def impact(target: str, budget_tokens: int = 1200) -> str:
        """Blast radius of changing a file or symbol: direct and transitive dependents."""
        return context.impact(graph(), target, budget_tokens)

    @app.tool()
    def search_symbols(query: str, limit: int = 20) -> str:
        """Find symbols by name, ranked by structural importance."""
        return json.dumps(context.find_symbols(graph(), query, limit), indent=1)

    @app.tool()
    def hotspots(limit: int = 20) -> str:
        """Most-depended-upon symbols: where a change costs the most."""
        return json.dumps(analyze.hotspots(graph(), limit), indent=1)

    @app.tool()
    def cycles() -> str:
        """Import cycles between files."""
        return json.dumps(analyze.cycles(graph()), indent=1)

    @app.tool()
    def next_move(limit: int = 7) -> str:
        """The ranked next move for this repo, read off the graph: what to do, why, which
        files, payoff over effort. Call this instead of guessing where to start."""
        from . import advise as advisor

        return advisor.render(advisor.advise(graph(), root, limit), graph())

    @app.tool()
    def ontology() -> str:
        """The typed model of this repo: entity types, relation types, and the architectural
        role inferred for every module with the evidence behind it. Read this first to learn
        what kind of system you are working in."""
        from . import ontology as onto
        return onto.build(graph()).summary()

    @app.tool()
    def ontology_entity(entity_id: str, hops: int = 1) -> str:
        """Everything connected to one entity. Ids look like file:src/core/agent.ts,
        symbol:src/core/agent.ts::chat, module:src/core, or role:core."""
        from . import ontology as onto
        return json.dumps(onto.build(graph()).neighbourhood(entity_id, hops), indent=1)

    @app.tool()
    def definition(name: str) -> str:
        """Where a symbol is defined, with file, line and signature."""
        from . import navigate
        hits = navigate.definitions(graph(), name)
        return json.dumps(hits, indent=1) if hits else f"no definition of '{name}'"

    @app.tool()
    def references(name: str) -> str:
        """Everywhere a symbol is referenced, grouped by file and classified as
        call, import, type or mention."""
        from . import navigate
        return navigate.where_used(graph(), name)

    @app.tool()
    def flow() -> str:
        """How the platform is wired: role-to-role dependency flow plus a mermaid chart."""
        return view.mermaid(graph())

    @app.tool()
    def architecture_check() -> str:
        """Check the repo against codegraph.rules.json. Treat violations as build errors."""
        loaded = rules.load_rules(root)
        if not loaded:
            return f"no {rules.RULES_FILE}; run `codegraph rules --init` to create one"
        return rules.report(rules.check(graph(), loaded), loaded)

    app.run()
