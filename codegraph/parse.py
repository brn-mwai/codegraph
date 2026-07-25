"""Tree-sitter extraction: definitions, imports and call sites, per file."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from tree_sitter import Query

try:
    from tree_sitter import QueryCursor
except ImportError:
    QueryCursor = None

from tree_sitter_language_pack import get_language, get_parser

SUFFIX_LANG = {
    ".py": "python",
    ".pyi": "python",
    ".js": "javascript",
    ".mjs": "javascript",
    ".cjs": "javascript",
    ".jsx": "javascript",
    ".ts": "typescript",
    ".tsx": "tsx",
    ".go": "go",
    ".rs": "rust",
}

SKIP_DIRS = {
    ".git", ".hg", ".svn", "node_modules", "dist", "build", ".next", ".turbo",
    "__pycache__", ".venv", "venv", "env", "target", ".mypy_cache", ".pytest_cache",
    "vendor", ".vercel", "_generated", "coverage", ".cache",
}

QUERIES = {
    "python": {
        "defs": """
            (function_definition name: (identifier) @name) @def
            (class_definition name: (identifier) @name) @def
        """,
        "imports": """
            (import_statement name: (dotted_name) @mod)
            (import_from_statement module_name: (dotted_name) @mod)
            (import_from_statement module_name: (relative_import) @mod)
        """,
        "calls": """
            (call function: (identifier) @callee)
            (call function: (attribute attribute: (identifier) @callee))
        """,
    },
    "javascript": {
        "defs": """
            (function_declaration name: (identifier) @name) @def
            (class_declaration name: (identifier) @name) @def
            (method_definition name: (property_identifier) @name) @def
            (variable_declarator name: (identifier) @name value: (arrow_function)) @def
            (variable_declarator name: (identifier) @name value: (function_expression)) @def
        """,
        "imports": """
            (import_statement source: (string) @mod)
            (call_expression function: (identifier) @req arguments: (arguments (string) @mod))
        """,
        "calls": """
            (call_expression function: (identifier) @callee)
            (call_expression function: (member_expression property: (property_identifier) @callee))
        """,
    },
    "go": {
        "defs": """
            (function_declaration name: (identifier) @name) @def
            (method_declaration name: (field_identifier) @name) @def
            (type_declaration (type_spec name: (type_identifier) @name)) @def
        """,
        "imports": """
            (import_spec path: (interpreted_string_literal) @mod)
        """,
        "calls": """
            (call_expression function: (identifier) @callee)
            (call_expression function: (selector_expression field: (field_identifier) @callee))
        """,
    },
    "rust": {
        "defs": """
            (function_item name: (identifier) @name) @def
            (struct_item name: (type_identifier) @name) @def
            (enum_item name: (type_identifier) @name) @def
            (trait_item name: (type_identifier) @name) @def
        """,
        "imports": """
            (use_declaration argument: (_) @mod)
        """,
        "calls": """
            (call_expression function: (identifier) @callee)
            (call_expression function: (field_expression field: (field_identifier) @callee))
        """,
    },
}
TS_EXTRA_DEFS = """
    (class_declaration name: (type_identifier) @name) @def
    (interface_declaration name: (type_identifier) @name) @def
    (type_alias_declaration name: (type_identifier) @name) @def
    (enum_declaration name: (identifier) @name) @def
    (abstract_class_declaration name: (type_identifier) @name) @def
"""

for _ts in ("typescript", "tsx"):
    QUERIES[_ts] = dict(QUERIES["javascript"])
    QUERIES[_ts]["defs"] = QUERIES["javascript"]["defs"] + TS_EXTRA_DEFS


@dataclass
class Definition:
    name: str
    kind: str
    line: int
    end_line: int
    signature: str


@dataclass
class FileFacts:
    path: str
    language: str
    lines: int
    definitions: list[Definition] = field(default_factory=list)
    imports: list[str] = field(default_factory=list)
    calls: list[tuple[str, int]] = field(default_factory=list)


_PARSERS: dict[str, object] = {}
_QUERY_CACHE: dict[tuple[str, str], object] = {}


def _parser(language: str):
    if language not in _PARSERS:
        _PARSERS[language] = get_parser(language)
    return _PARSERS[language]


def _split_patterns(source: str) -> list[str]:
    patterns, depth, start = [], 0, None
    for i, char in enumerate(source):
        if char == "(":
            if depth == 0:
                start = i
            depth += 1
        elif char == ")":
            depth -= 1
            if depth == 0 and start is not None:
                tail = source[i + 1:]
                extra = len(tail) - len(tail.lstrip(" \t"))
                suffix = tail[extra:].split("\n", 1)[0].strip()
                patterns.append(source[start:i + 1] + (f" {suffix}" if suffix.startswith("@") else ""))
                start = None
    return patterns


def _query(language: str, kind: str):
    key = (language, kind)
    if key in _QUERY_CACHE:
        return _QUERY_CACHE[key]
    grammar = get_language(language)
    # Grammars disagree on node names, so a pattern valid for JavaScript can be impossible
    # for TypeScript. Compile pattern by pattern and keep whatever this grammar accepts.
    usable = []
    for pattern in _split_patterns(QUERIES[language][kind]):
        try:
            Query(grammar, pattern)
        except Exception:
            continue
        usable.append(pattern)
    if not usable:
        raise ValueError(f"no usable {kind} patterns for {language}")
    _QUERY_CACHE[key] = Query(grammar, "\n".join(usable))
    return _QUERY_CACHE[key]


def _captures(query, node) -> dict[str, list]:
    # tree-sitter >=0.24 moved capture execution onto QueryCursor; older builds keep it on
    # the query itself, and both are still in the wild.
    if QueryCursor is not None:
        return QueryCursor(query).captures(node)
    result = query.captures(node)
    if isinstance(result, dict):
        return result
    grouped: dict[str, list] = {}
    for captured, label in result:
        grouped.setdefault(label, []).append(captured)
    return grouped


def _matches(query, node) -> list[dict[str, list]]:
    """Per-match captures. Grouped captures are not index-aligned across capture names, so
    pairing a definition with its own name requires match-level grouping."""
    if QueryCursor is not None:
        return [captures for _, captures in QueryCursor(query).matches(node)]
    return [captures for _, captures in query.matches(node)]


def _text(node, source: bytes) -> str:
    return source[node.start_byte:node.end_byte].decode("utf-8", "replace")


def _kind_for(node_type: str) -> str:
    if "class" in node_type:
        return "class"
    if "method" in node_type:
        return "method"
    if "struct" in node_type or "type_" in node_type:
        return "type"
    if "enum" in node_type:
        return "enum"
    if "trait" in node_type:
        return "trait"
    return "function"


def discover(root: Path, extra_skip: set[str] | None = None) -> list[Path]:
    skip = SKIP_DIRS | (extra_skip or set())
    found = []
    for path in root.rglob("*"):
        if not path.is_file() or path.suffix not in SUFFIX_LANG:
            continue
        if any(part in skip for part in path.relative_to(root).parts[:-1]):
            continue
        found.append(path)
    return sorted(found)


def parse_file(path: Path, root: Path) -> FileFacts | None:
    language = SUFFIX_LANG.get(path.suffix)
    if not language or language not in QUERIES:
        return None
    try:
        source = path.read_bytes()
    except OSError:
        return None

    tree = _parser(language).parse(source)
    rel = str(path.relative_to(root)).replace("\\", "/")
    facts = FileFacts(path=rel, language=language, lines=source.count(b"\n") + 1)

    for captures in _matches(_query(language, "defs"), tree.root_node):
        name_nodes = captures.get("name") or []
        if not name_nodes:
            continue
        name_node = name_nodes[0]
        body = (captures.get("def") or [name_node])[0]
        first_line = _text(body, source).splitlines()[0] if body.start_byte < len(source) else ""
        facts.definitions.append(Definition(
            name=_text(name_node, source),
            kind=_kind_for(body.type),
            line=name_node.start_point[0] + 1,
            end_line=body.end_point[0] + 1,
            signature=first_line.strip()[:160],
        ))

    for mod_node in _captures(_query(language, "imports"), tree.root_node).get("mod", []):
        facts.imports.append(_text(mod_node, source).strip("\"'`"))

    for callee in _captures(_query(language, "calls"), tree.root_node).get("callee", []):
        facts.calls.append((_text(callee, source), callee.start_point[0] + 1))

    return facts


def parse_repo(root: Path, extra_skip: set[str] | None = None) -> list[FileFacts]:
    facts = []
    for path in discover(root, extra_skip):
        parsed = parse_file(path, root)
        if parsed:
            facts.append(parsed)
    return facts
