"""codegraph CLI: index once, then map / query / check / view the same graph."""

from __future__ import annotations

import argparse
import json
import os
import sys
import webbrowser
from pathlib import Path

from . import advise, analyze, context, knowledge, navigate, ontology, rules, view
from .graph import CodeGraph, build, load

DEFAULT_INDEX = "CODEGRAPH.json"


def _graph(args) -> CodeGraph:
    root = Path(args.repo).resolve()
    index = root / DEFAULT_INDEX
    if not args.fresh and index.exists():
        return load(index)
    cg = build(root)
    cg.save(index)
    return cg


def cmd_index(args) -> int:
    root = Path(args.repo).resolve()
    cg = build(root)
    out = Path(args.out) if args.out else root / DEFAULT_INDEX
    cg.save(out)
    counts = cg.to_dict()["counts"]
    print(f"indexed {root}")
    print(f"  files   {counts['files']}\n  symbols {counts['symbols']}")
    print(f"  imports {counts['imports']} ({counts['unresolved_imports']} unresolved in-repo, "
          f"{counts.get('external_imports', 0)} external packages)")
    print(f"  calls   {counts['calls']} ({counts['ambiguous_calls']} ambiguous)")
    print(f"  wrote   {out}")
    return 0


def cmd_map(args) -> int:
    print(context.repo_map(_graph(args), args.budget, args.focus))
    return 0


def cmd_symbol(args) -> int:
    print(context.symbol_context(_graph(args), args.name, args.depth, args.budget))
    return 0


def cmd_impact(args) -> int:
    print(context.impact(_graph(args), args.target, args.budget))
    return 0


def cmd_search(args) -> int:
    hits = context.find_symbols(_graph(args), args.query, args.limit)
    for hit in hits:
        print(f"{hit['rank']:.5f}  {hit['kind']:<8} {hit['symbol']}  L{hit['line']}")
    if not hits:
        print("no matches")
    return 0


def cmd_stats(args) -> int:
    print(json.dumps(analyze.summarize(_graph(args)), indent=2))
    return 0


def cmd_rules(args) -> int:
    root = Path(args.repo).resolve()
    if args.init:
        print(f"wrote {rules.write_template(root)}")
        return 0
    loaded = rules.load_rules(root)
    if not loaded:
        print(f"no {rules.RULES_FILE} in {root}. run: codegraph rules --init")
        return 1
    violations = rules.check(_graph(args), loaded)
    print(rules.report(violations, loaded))
    return 1 if violations and args.strict else 0


def cmd_advise(args) -> int:
    root = Path(args.repo).resolve()
    moves = advise.advise(_graph(args), root, args.limit)
    print(advise.to_json(moves) if args.json else advise.render(moves, _graph(args)))
    return 0


def cmd_ontology(args) -> int:
    cg = _graph(args)
    model = ontology.build(cg)
    if args.json:
        print(json.dumps(model.to_dict(), indent=1))
        return 0
    json_path, md_path = ontology.save(model, Path(args.repo).resolve())
    print(model.summary())
    print(f"\nwrote {json_path}\nwrote {md_path}")
    return 0


def cmd_knowledge(args) -> int:
    roots = [Path(r).resolve() for r in (args.roots or [args.repo])]
    missing = [r for r in roots if not r.exists()]
    if missing:
        print("no such path: " + ", ".join(str(m) for m in missing))
        return 1
    kg = knowledge.build(roots)
    if args.json:
        print(json.dumps(kg.to_dict(), indent=1))
        return 0
    print(kg.report())
    if args.out:
        print(f"\nwrote {kg.save(Path(args.out))}")
    return 0


def cmd_def(args) -> int:
    hits = navigate.definitions(_graph(args), args.name)
    for hit in hits:
        print(f"{hit['file']}:{hit['line']}  {hit['kind']:<9} {hit['signature']}")
    if not hits:
        print(f"no definition of '{args.name}'")
    return 0


def cmd_refs(args) -> int:
    print(navigate.where_used(_graph(args), args.name))
    return 0


def cmd_flow(args) -> int:
    cg = _graph(args)
    text = view.mermaid(cg)
    out = Path(args.out) if args.out else Path(args.repo).resolve() / "CODEGRAPH-FLOW.md"
    model = view.build_flow(cg, cg.file_graph())
    body = ["# platform flow", "",
            "| role | files | lines | representative files |",
            "|------|-------|-------|----------------------|"]
    body += [f"| {n['label']} | {n['files']} | {n['lines']} | "
             f"{', '.join(Path(f).name for f in n['top'][:3])} |" for n in model["nodes"]]
    body += ["", text, ""]
    report = "\n".join(body)
    out.write_text(report, encoding="utf-8")
    print(report)
    print(f"wrote {out}")
    return 0


def cmd_view(args) -> int:
    root = Path(args.repo).resolve()
    if args.serve:
        from .server import serve_view
        serve_view(root, args.port, not args.no_open)
        return 0
    out = Path(args.out) if args.out else root / "CODEGRAPH.html"
    view.render(_graph(args), out)
    print(f"wrote {out}")
    if not args.no_open:
        webbrowser.open(out.as_uri())
    return 0


def cmd_tui(args) -> int:
    from .tui import run_tui
    run_tui(Path(args.repo).resolve())
    return 0


def cmd_serve(args) -> int:
    from .mcp_server import serve
    # Zed and Claude Code spawn MCP servers in the project directory and pass no arguments,
    # so the env var wins, then --repo, then cwd.
    root = Path(os.environ.get("CODEGRAPH_ROOT") or args.repo).resolve()
    serve(root)
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="codegraph", description=__doc__)
    parser.add_argument("--repo", default=".", help="repository root (default: cwd)")
    parser.add_argument("--fresh", action="store_true", help="reparse instead of using the saved index")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("index", help="parse the repo and write the graph index")
    p.add_argument("--out")
    p.set_defaults(func=cmd_index)

    p = sub.add_parser("map", help="ranked structural overview for an LLM prompt")
    p.add_argument("--budget", type=int, default=2000)
    p.add_argument("--focus", nargs="*", help="files to bias the ranking toward")
    p.set_defaults(func=cmd_map)

    p = sub.add_parser("symbol", help="context pack for one symbol")
    p.add_argument("name")
    p.add_argument("--depth", type=int, default=1)
    p.add_argument("--budget", type=int, default=1500)
    p.set_defaults(func=cmd_symbol)

    p = sub.add_parser("impact", help="what breaks if this file or symbol changes")
    p.add_argument("target")
    p.add_argument("--budget", type=int, default=1200)
    p.set_defaults(func=cmd_impact)

    p = sub.add_parser("search", help="rank-ordered symbol search")
    p.add_argument("query")
    p.add_argument("--limit", type=int, default=20)
    p.set_defaults(func=cmd_search)

    p = sub.add_parser("stats", help="hotspots, cycles, churn risk as JSON")
    p.set_defaults(func=cmd_stats)

    p = sub.add_parser("rules", help="check the architecture contract")
    p.add_argument("--init", action="store_true", help="write a starter rules file")
    p.add_argument("--strict", action="store_true", help="exit non-zero on violations")
    p.set_defaults(func=cmd_rules)

    p = sub.add_parser("advise", help="the ranked next move, read off the graph")
    p.add_argument("--limit", type=int, default=7)
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_advise)

    p = sub.add_parser("ontology", help="typed entities and relations with inferred roles")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_ontology)

    p = sub.add_parser("knowledge", help="link graph over a markdown vault ([[wikilinks]])")
    p.add_argument("--roots", nargs="*", help="vault directories (default: --repo)")
    p.add_argument("--json", action="store_true")
    p.add_argument("--out", help="write the graph index to this path")
    p.set_defaults(func=cmd_knowledge)

    p = sub.add_parser("def", help="where a symbol is defined")
    p.add_argument("name")
    p.set_defaults(func=cmd_def)

    p = sub.add_parser("refs", help="everywhere a symbol is referenced")
    p.add_argument("name")
    p.set_defaults(func=cmd_refs)

    p = sub.add_parser("flow", help="platform flow chart (mermaid) between architectural roles")
    p.add_argument("--out")
    p.set_defaults(func=cmd_flow)

    p = sub.add_parser("view", help="render the interactive network page")
    p.add_argument("--out")
    p.add_argument("--no-open", action="store_true")
    p.add_argument("--serve", action="store_true",
                   help="serve it locally so double-clicking a node opens the file in Zed")
    p.add_argument("--port", type=int, default=7777)
    p.set_defaults(func=cmd_view)

    p = sub.add_parser("tui", help="terminal UI, runs inside Zed's terminal")
    p.set_defaults(func=cmd_tui)

    p = sub.add_parser("serve", help="run as an MCP server over stdio")
    p.set_defaults(func=cmd_serve)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
