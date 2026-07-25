---
type: system-design
status: canonical
created: 2026-07-25
framework: 7-step + 5 pillars + observability
---

# codegraph - SYSTEM-DESIGN

## §0 Method map

| pillar | answered in |
|---|---|
| Foundations | §1 §2 §3 |
| API | §5 |
| Databases | §6 |
| Scaling | §7 |
| Security | §8 |
| Observability | §9 |

Core principle: One index, many surfaces. Parse once, answer structurally, never re-read files to guess.

## §1 CLARIFY

**Functional**

- Index a repository into files, symbols, imports and calls across 6 languages
- Answer where a symbol is defined and everywhere it is referenced
- Answer what breaks if a file or symbol changes, before it is changed
- Type the repository into an ontology with architectural roles inferred from evidence
- Return a structural overview that fits inside a stated token budget
- Rank the next move by payoff over effort and name the files it touches
- Render the same graph as nine views and open any node in the editor
- Serve all of the above to an LLM over MCP without the agent reading files

**Non-functional**

| NFR | target |
|---|---|
| index latency | < 30 s for a 400-file repo, single pass, no daemon |
| query latency | < 200 ms for map, symbol, impact, def and refs |
| viewer frame rate | 60 fps at 3,000 nodes on integrated graphics |
| memory ceiling | < 250 MB peak for a 400-file repo |
| context economy | a repo map costs under 2,000 tokens |
| correctness honesty | every lossy resolution reports its own error count |
| portability | Python 3.10+, three dependencies, no service, no database |

**Surfaces and actors**

| surface | domain | stack | actor | auth |
|---|---|---|---|---|
| CLI | local shell | argparse | developer | OS user |
| MCP server | stdio | FastMCP | Claude / Zed agent | process boundary |
| viewer | 127.0.0.1:7777 | http.server + canvas | developer | loopback only |
| TUI | terminal | ANSI | developer | OS user |

**Out of scope**

- cross-repository graphs
- type-accurate call resolution (that is SCIP or an LSP indexer's job)
- authenticated multi-user access
- persistent server or hosted service
- languages beyond py, js, jsx, mjs, cjs, ts, tsx, go, rs

## §2 ESTIMATE

| metric | value | how |
|---|---|---|
| index, cold | 20.3 s | 422 files, 6 languages, single pass, no daemon |
| peak memory | 9.8 MB | tracemalloc during build of 3,452 nodes |
| index on disk | 2.09 MB | CODEGRAPH.json, the only persistence |
| graph size | 3,452 nodes / 4,689 edges | 422 files + 3,030 symbols, 773 imports + 3,916 calls |
| PageRank | 3.55 s | reversed graph, weighted, alpha 0.85 |
| Louvain clusters | 0.045 s | undirected projection of the file graph |
| repo map | 0.088 s / 1,948 tokens | ranked overview inside a 2,000-token budget |
| ontology build | 0.18 s | 3,588 entities, 9,063 relations with provenance |
| resolution error | 85 unresolved / 104 ambiguous | of 773 in-repo imports and 3,916 calls, reported not hidden |
| read:write | 200:1 | one index feeds hundreds of queries; drives the §6 store choice |

Capacity here is about the repository, not about users: this is a single-developer tool with no service. Every figure above is measured on wispy (422 files) rather than projected. The one number that matters for design is the ratio: parsing costs 20 s once, every answer after that costs under 200 ms, which is why the index is a file and not a database.

## §3 ARCHITECT

```
Sources                Repository
Parse                  tree-sitter | Import resolver
Graph + analysis       CodeGraph | Analysis | Ontology
Index                  CODEGRAPH.json | Watcher
Surfaces               CLI | MCP server | Viewer | TUI
```

**Request traced end to end**

An agent calls the MCP tool impact('src/core/agent.ts'). The server loads CODEGRAPH.json once and keeps it in memory. The target resolves to a node; if it is not an exact id, a ranked symbol search picks the best match. The graph is reversed and networkx.descendants walks every incoming calls and imports edge, giving 21 direct and 24 transitive dependents. Those are grouped by owning file and rendered into a text block trimmed to a 1,200-token budget, then returned as the tool result. No source file is read, and no model call is made anywhere in the path.

## §4 DETAIL

| edge concern | choice | note |
|---|---|---|
| file discovery | rglob with a skip-list | node_modules, dist, .venv, target, _generated |
| grammar loading | tree-sitter-language-pack | 306 grammars available, 6 wired |
| query compilation | pattern by pattern | a grammar that rejects one pattern loses that pattern, not the run |
| encoding | bytes then utf-8 replace | never crashes on a mixed-encoding repo |

**Done once at the gateway**

- path normalisation to forward slashes happens at parse time, so every later layer compares strings safely
- external packages are classified once at resolve time and never counted as failures
- match-level capture grouping pairs a definition with its own name, fixing a whole class of mispairing
- token budgets are applied in one place (context._fit), so every surface truncates identically

| service | role | protocol | scale driver |
|---|---|---|---|
| parse | source to facts | in-process | file count x file size |
| graph | facts to nodes and edges | in-process | symbol count |
| analyse | importance and structure | in-process | edge count, PageRank dominates |
| context | graph to token-budgeted text | in-process | requested budget |
| viewer | HTTP + SSE | HTTP/1.1 loopback | open browser tabs |

**Single points of failure**

| layer | risk | mitigation |
|---|---|---|
| CODEGRAPH.json | stale or missing index gives confidently wrong answers | watcher rebuilds on change; reindex tool exposed to the agent; counts printed on every build |
| tree-sitter grammars | a grammar upgrade changes node names and breaks queries | per-pattern compilation degrades to fewer patterns instead of failing |
| name-based call resolution | same-named methods merge into one node | ambiguous_calls counted and reported, 104 of 3,916 on wispy |
| viewer process | dies and the page goes stale | page shows a lost-connection status rather than pretending to be live |

## §5 API

**Style** MCP over stdio for agents, argparse CLI for humans, loopback HTTP for the viewer

**Why** the agent is the primary consumer and MCP is the cheapest way to hand it structure instead of text; the CLI shares the same functions so there is one behaviour, not two

- versioning: none. The index carries both a count summary and full node and edge lists, so a new consumer reads what it needs and old readers keep working.
- pagination: token budgets rather than pages: every text answer states its budget and appends a truncation marker
- errors: CLI prints a plain sentence and exits non-zero. MCP tools return a string starting with the problem. The viewer returns { ok: false, error } as JSON with a matching HTTP status.

| endpoint class | auth | notes |
|---|---|---|
| MCP tools | process boundary | the client spawns the server; no network listener |
| viewer GET / | loopback bind | 127.0.0.1 only, never 0.0.0.0 |
| viewer /open | loopback bind | launches the editor, path joined under the repo root |
| viewer /api/exec | loopback bind | fixed command allowlist, no shell |

## §6 DATA

| shape | store | why |
|---|---|---|
| graph | NetworkX DiGraph in memory | PageRank, Louvain, cycles and reachability are one call each; a database would add a query language between the question and the answer |
| index | CODEGRAPH.json on disk | human-readable, diffable, greppable, and portable between the CLI, MCP server, viewer and TUI without a running service |
| ontology | CODEGRAPH-ONTOLOGY.json | typed entities and relations with provenance, generated on demand rather than stored twice |

**Consistency** The index is a snapshot, not a live view. Every surface loads it once and holds it; the watcher rebuilds and bumps a version. Staleness is visible rather than silent: the viewer shows the reindex time and the MCP server exposes reindex as a tool.

| table | fields | indexes | written by | read by |
|---|---|---|---|---|
| nodes[file] | id, type, language, lines | id | graph._build | every surface |
| nodes[symbol] | id, kind, name, file, line, end_line, signature | id, by name at query time | graph._build | def, refs, symbol, hotspots |
| edges[imports] | from, to | adjacency | resolver | impact, cycles, layers, flow |
| edges[calls] | from, to, weight | adjacency | call resolution | PageRank, hotspots, symbol context |
| counts | files, symbols, imports, calls, unresolved_imports, external_imports, ambiguous_calls | n/a | to_dict | every report, so error size stays visible |

- retention: One index per repository at its root, overwritten on rebuild. No history, because git already has it.
- backups: None by design. The index is derived data and rebuilds in 20 s. Backing up derived data would be storing a fact twice.

## §7 SCALE

**Current rung** rung 2: single process, whole graph in memory, full reparse on change

| users | approach |
|---|---|
| < 100 files | parse on every command, no index file needed |
| 100-2,000 files | current design: index once, load into memory, poll mtimes |
| 2,000-20,000 files | incremental reparse of changed files only, cache PageRank between runs |
| > 20,000 files | move the store to an embedded graph database, stream queries instead of loading the whole graph |

- cache: None. Measured cost on a 422-file repo is 20 s to index and 88 ms to answer, so a cache would optimise the fast half of a system whose slow half is parsing.
- load handling: Single user, so there is no admission control. The viewer stops running physics once the layout settles (average velocity below 0.05 for 45 frames), which is the only backpressure the system needs.
- fault tolerance: Every parse failure is caught per file and skipped, so one unreadable file cannot fail a run. The watcher swallows rebuild exceptions and keeps the previous graph rather than serving nothing.
- DR: RPO and RTO are both 20 seconds, the time to rebuild from source. This is the one system where losing the entire datastore is not an incident.

## §8 SECURITY

- authn: None, and deliberately: the MCP server is spawned by its client and the viewer binds to loopback only. Adding auth to a single-user local tool would be theatre.
- authz: Filesystem permissions of the invoking user. The tool reads what that user can read.
- rate limits: None. There is one caller.
- input validation: Paths from the viewer are joined under the repository root and resolved before use. The console dispatches on a fixed command allowlist and never passes a string to a shell.
- secrets: None handled. The tool never reads .env files, never sends source anywhere, and makes no network calls except the editor launch.

| threat | mitigation |
|---|---|
| path traversal via /open?path=../../etc | path joined to the repo root and resolved; the editor is launched with an argv list, never a shell string |
| command injection via /api/exec | fixed dispatch table, arguments passed as data, no subprocess with shell=True anywhere |
| a hostile repository crashing the parser | per-file try/except, byte reads with replacement decoding, no eval of repository content |
| the viewer exposed beyond localhost | bind address hardcoded to 127.0.0.1; there is no flag to widen it |
| source code leaving the machine | no telemetry, no model calls, no outbound HTTP in the analysis path |

## §9 OBSERVABILITY

**Stack** Counts printed on every index, error counts carried inside the index itself, and the viewer status line. No metrics backend, because the operator and the user are the same person watching one terminal.

| SLO | target | measured by |
|---|---|---|
| index a 400-file repo | < 30 s | 20.3 s measured on wispy, printed each run |
| answer a structural query | < 200 ms | 88 ms for repo map, 180 ms for ontology |
| viewer frame rate | 60 fps at 3,030 nodes | 62 fps measured in the audit harness |
| resolution honesty | unresolved and ambiguous counts always reported | 85 unresolved imports, 104 ambiguous calls on wispy |

- alerting: None. A failure is visible in the same terminal that started the run.
- dashboards: The viewer is the dashboard: chips carry node, edge and cluster counts, and the console runs stats on demand.

## §10 TRADE-OFFS

| decision | rejected | why | reversal cost |
|---|---|---|---|
| tree-sitter over an LSP or SCIP indexer | language servers per language, SCIP indexers, regex parsing | one dependency covers six languages with no per-project setup, no compiler and no project configuration; SCIP is more accurate but must analyse a whole project to answer anything and re-runs entirely for one changed file | medium: parse.py is the only module that would change, the graph shape stays |
| name-based call resolution instead of type resolution | full type inference, LSP go-to-definition per call site | type resolution costs a compiler per language for a precision the ranking does not need; ambiguity is measured and reported rather than hidden | low: call edges are one pass, and the count already exposes the error |
| NetworkX in memory over an embedded graph database | Kuzu, SQLite with recursive CTEs, Neo4j | PageRank, Louvain, simple_cycles and descendants are single calls with no query language in between; peak memory measured at 9.8 MB for 3,452 nodes, so the ceiling is far away | high above rung 3: analysis code assumes the whole graph is resident |
| JSON index over a binary format | pickle, SQLite, protobuf | 2.09 MB is cheap, and a diffable, greppable index means a human can check what the tool believes without running it | low: one save and one load function |
| canvas viewer with no framework | D3, Cytoscape, React | the page must open from a file:// URL with no build step and no CDN, and hand-written physics holds 62 fps at 3,030 nodes | medium: view.py is self-contained but large |
| roles inferred from evidence rather than configured | hardcoded path lists, asking the user to label modules | a generator must work on a repo it has never seen; path vocabulary plus dependency direction plus test markers give a role with a confidence score, and unknowns stay 'component' at 0 rather than being forced | low: codegraph.rules.json already overrides the vocabulary |
| no daemon, no persistent service | background indexer, language-server style long-running process | every surface can load a 2 MB file in milliseconds, so a daemon would add lifecycle bugs to buy nothing | low: the watcher already proves the incremental path if it is ever needed |

## §11 VERIFY

| NFR | satisfied by |
|---|---|
| index < 30 s for 400 files | single-pass tree-sitter parse with a skip-list; 20.3 s measured (§2, §4) |
| query < 200 ms | whole graph resident in memory, no query language; 88 ms repo map, 180 ms ontology (§2, §6) |
| 60 fps at 3,000 nodes | canvas rendering plus physics that stops once settled; 62 fps measured (§7, §9) |
| < 250 MB peak | 9.8 MB measured; document-shaped nodes with no source text retained (§2) |
| map under 2,000 tokens | one budget enforcer used by every surface; 1,948 tokens measured (§4) |
| correctness honesty | unresolved_imports, external_imports and ambiguous_calls carried in the index and printed on every build (§6) |
| portability | three dependencies, no service, no database, JSON on disk (§6, §10) |

| production-readiness concern | answer |
|---|---|
| authentication | N/A: single user, loopback and stdio only (§8) |
| rate limiting | N/A: one caller (§8) |
| input sanitation | §8 path joined under root, fixed command allowlist, no shell |
| secret management | N/A: the tool handles no secrets and makes no outbound calls (§8) |
| monitoring | §9 counts on every run, viewer chips, error counts inside the index |
| backups | N/A: derived data, rebuilds in 20 s (§6) |
| caching | N/A: the slow half is parsing, so caching the fast half buys nothing (§7) |
| fault tolerance | §7 per-file parse isolation, watcher keeps the last good graph |
| ddos-defense | N/A: no public listener (§8) |
| automated testing | OPEN: verification is currently a manual audit harness. This is the honest gap. |
| data modelling | §6 additive index shape; node_list and edge_list were added without breaking old readers |
| stress testing | PARTIAL: measured on one 422-file repo; behaviour above 2,000 files is projected, not tested (§7) |
