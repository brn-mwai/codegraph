"""Architecture rules as a fitness function: a machine-checkable contract the agent follows."""

from __future__ import annotations

import fnmatch
import json
from pathlib import Path

import networkx as nx

from .graph import CodeGraph

RULES_FILE = "codegraph.rules.json"

TEMPLATE = {
    "layers": {
        "app": ["src/app/**", "app/**", "pages/**"],
        "domain": ["src/core/**", "src/domain/**", "src/services/**"],
        "infra": ["src/infra/**", "src/db/**", "src/integrations/**"],
    },
    "allow": {"app": ["domain", "infra"], "domain": ["infra"], "infra": []},
    "forbid_cycles": True,
    "max_file_lines": 500,
    "max_fan_out": 25,
    "roles": {
        "entry": ["main.", "index.", "cli/", "bin/", "__main__"],
        "interface": ["channels/", "adapter", "routes", "api/", "controllers", "gateway"],
        "core": ["core/", "domain/", "services/", "agents/", "engine"],
        "integration": ["integrations/", "clients/", "providers/", "ai/", "sdk"],
        "data": ["db/", "store", "repo", "schema", "models/", "migrations"],
        "support": ["utils", "helpers", "lib/", "config", "types", "infra/"],
    },
}


def load_rules(root: Path) -> dict | None:
    path = Path(root) / RULES_FILE
    if not path.exists():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def write_template(root: Path) -> Path:
    path = Path(root) / RULES_FILE
    path.write_text(json.dumps(TEMPLATE, indent=2), encoding="utf-8")
    return path


def layer_of(path: str, layers: dict[str, list[str]]) -> str | None:
    for layer, patterns in layers.items():
        if any(fnmatch.fnmatch(path, pattern) for pattern in patterns):
            return layer
    return None


def check(cg: CodeGraph, rules: dict) -> list[dict]:
    violations: list[dict] = []
    layers = rules.get("layers", {})
    allow = rules.get("allow", {})
    files = cg.file_graph()

    if layers and allow:
        for source, target, data in files.edges(data=True):
            src_layer, dst_layer = layer_of(source, layers), layer_of(target, layers)
            if not src_layer or not dst_layer or src_layer == dst_layer:
                continue
            if dst_layer not in allow.get(src_layer, []):
                violations.append({
                    "rule": "layer", "severity": "high",
                    "detail": f"{src_layer} -> {dst_layer} is not allowed",
                    "from": source, "to": target, "edge": data.get("type", "imports"),
                })

    if rules.get("forbid_cycles"):
        for cycle in nx.simple_cycles(files):
            if len(cycle) > 1:
                violations.append({
                    "rule": "cycle", "severity": "high",
                    "detail": " -> ".join(cycle + [cycle[0]]),
                    "from": cycle[0], "to": cycle[-1], "edge": "import cycle",
                })
            if sum(1 for v in violations if v["rule"] == "cycle") >= 25:
                break

    max_lines = rules.get("max_file_lines")
    if max_lines:
        for node, data in cg.graph.nodes(data=True):
            if data.get("type") == "file" and data.get("lines", 0) > max_lines:
                violations.append({
                    "rule": "file_size", "severity": "medium",
                    "detail": f"{data['lines']} lines exceeds {max_lines}",
                    "from": node, "to": "", "edge": "",
                })

    max_fan_out = rules.get("max_fan_out")
    if max_fan_out:
        for node in files.nodes:
            fan_out = files.out_degree(node)
            if fan_out > max_fan_out:
                violations.append({
                    "rule": "fan_out", "severity": "medium",
                    "detail": f"imports {fan_out} modules, limit {max_fan_out}",
                    "from": node, "to": "", "edge": "",
                })

    order = {"high": 0, "medium": 1, "low": 2}
    violations.sort(key=lambda v: (order.get(v["severity"], 3), v["rule"], v["from"]))
    return violations


def report(violations: list[dict], rules: dict) -> str:
    if not violations:
        return "# architecture check\n\nPASS - no violations."
    lines = [f"# architecture check\n\nFAIL - {len(violations)} violations.\n"]
    current = None
    for violation in violations:
        if violation["rule"] != current:
            current = violation["rule"]
            lines.append(f"\n## {current}")
        where = violation["from"] + (f" -> {violation['to']}" if violation["to"] else "")
        lines.append(f"- [{violation['severity']}] {where}: {violation['detail']}")
    lines.append("\n## contract")
    for layer, allowed in (rules.get("allow") or {}).items():
        lines.append(f"- `{layer}` may import: {', '.join(allowed) or '(nothing)'}")
    return "\n".join(lines)
