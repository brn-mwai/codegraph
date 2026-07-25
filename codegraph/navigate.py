"""Definition and reference lookup, the way an IDE or GitLab's code graph answers it.

Call edges alone miss mentions that are not calls: re-exports, type annotations, string
references. References here are text occurrences confirmed against the symbol index, which
is cheap and catches those.
"""

from __future__ import annotations

import re
from pathlib import Path

from .graph import CodeGraph
from .parse import SUFFIX_LANG, discover


def definitions(cg: CodeGraph, name: str) -> list[dict]:
    hits = []
    for node, data in cg.graph.nodes(data=True):
        if data.get("type") != "symbol":
            continue
        if data["name"] == name or node.endswith(f"::{name}"):
            hits.append({
                "symbol": node, "kind": data.get("kind"), "file": data.get("file"),
                "line": data.get("line"), "end_line": data.get("end_line"),
                "signature": data.get("signature"),
            })
    return sorted(hits, key=lambda h: (h["file"], h["line"]))


def references(cg: CodeGraph, name: str, limit: int = 200) -> list[dict]:
    """Text occurrences of the identifier, minus its own definition lines."""
    pattern = re.compile(rf"\b{re.escape(name)}\b")
    defined_at = {(d["file"], d["line"]) for d in definitions(cg, name)}
    found: list[dict] = []

    for path in discover(cg.root):
        if path.suffix not in SUFFIX_LANG:
            continue
        rel = str(path.relative_to(cg.root)).replace("\\", "/")
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        if name not in text:
            continue
        for number, line in enumerate(text.splitlines(), start=1):
            if not pattern.search(line):
                continue
            if (rel, number) in defined_at:
                continue
            found.append({"file": rel, "line": number, "text": line.strip()[:160],
                          "kind": _classify(line, name)})
            if len(found) >= limit:
                return found
    return found


def _classify(line: str, name: str) -> str:
    stripped = line.strip()
    if stripped.startswith(("import ", "from ", "export ")) or " import " in stripped:
        return "import"
    if re.search(rf"\b{re.escape(name)}\s*\(", line):
        return "call"
    if re.search(rf"(:|extends|implements)\s*{re.escape(name)}\b", line):
        return "type"
    return "mention"


def where_used(cg: CodeGraph, name: str) -> str:
    defs = definitions(cg, name)
    refs = references(cg, name)
    by_kind: dict[str, int] = {}
    by_file: dict[str, int] = {}
    for ref in refs:
        by_kind[ref["kind"]] = by_kind.get(ref["kind"], 0) + 1
        by_file[ref["file"]] = by_file.get(ref["file"], 0) + 1

    lines = [f"# {name}", ""]
    lines.append(f"## definitions ({len(defs)})")
    lines += [f"- {d['file']}:{d['line']}  {d['kind']}  {d['signature']}" for d in defs] or ["- none"]
    lines += ["", f"## references ({len(refs)})",
              "  " + ", ".join(f"{kind}: {count}" for kind, count in sorted(by_kind.items()))]
    lines.append("")
    for file in sorted(by_file, key=by_file.get, reverse=True)[:12]:
        lines.append(f"- {file} ({by_file[file]})")
        for ref in [r for r in refs if r["file"] == file][:3]:
            lines.append(f"    {ref['line']}: {ref['text']}")
    return "\n".join(lines)
