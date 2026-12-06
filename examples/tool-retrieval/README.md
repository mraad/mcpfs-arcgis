# Tool retrieval on the arcctl catalog

This benchmark tests whether the retrieval ideas in RAG-MCP and MCP-Zero would help an agent find the right tool in a multi-server mcpfs mount. It runs offline. It needs no ArcGIS login, no container, and no language model.

## Run it

Run from the repository root with the sibling `../arcctl` checkout:

```sh
uv run --with sentence-transformers python examples/tool-retrieval/bench.py
```

The script reads the full tool descriptions from `arcctl serve` through MCP `tools/list`, which is what mcpfs sees. It reads each tool's router from `arcctl tool list --json`, adds the three tools of `../multi-server/dummy_server.py`, and scores the 42 tasks in `tasks.json`. The catalog is not saved in the repository. The first run downloads the embedding model, about 90 MB.

## Result (2026-12-06)

187 tools in 18 groups: 184 arcctl tools in 17 routers, plus the dummy server. There are 42 tasks. A task counts as found when any acceptable tool for it appears in the top *k*.

| Method | Recall@1 | Recall@5 | Recall@11 | No results |
| --- | --- | --- | --- | --- |
| mcpfs literal search | 0% | 0% | 0% | 42 |
| Keyword OR (per-word search) | 38% | 62% | 71% | 1 |
| BM25 | 48% | 76% | 79% | 1 |
| Embedding top-k (all-MiniLM-L6-v2), RAG-MCP style | 69% | 81% | 86% | 0 |
| MCP-Zero two-stage (router, then tool) | 67% | 81% | 88% | 0 |

Two runs gave identical numbers.

## What the methods are

- **mcpfs literal search** reproduces `vfs/src/search.rs`. It does a case-insensitive literal substring match over the path, name, and description, in tree order. A whole sentence almost never matches, so this row only shows that mcpfs `search` expects a keyword, not a request.
- **Keyword OR** is a generous stand-in for an agent that runs `search` once per keyword. Tools are ranked by how many query words they contain.
- **BM25** is standard keyword ranking with stop words removed.
- **Embedding top-k** follows RAG-MCP. It ranks tools by cosine similarity between the query and the tool's name plus description.
- **MCP-Zero two-stage** uses the paper's score, (s_server × s_tool) × max(s_server, s_tool). The arcctl router, or the dummy server, plays the server stage. A router's text is its name plus its tool names. MCP-Zero instead enriches server descriptions with an LLM summary.

## What it shows

- **Semantic retrieval clearly beats keyword search on this catalog.** Embedding top-1 finds 69% of the tasks, against 48% for BM25 and 38% for per-word substring search. At k = 11, MCP-Zero's two-stage score finds 88%.
- **The router stage helps a little at k = 11 and not at k = 1.** It recovered one more task (88% against 86%) and lost one at top 1 (67% against 69%). With 42 tasks, one task is 2.4 points, so this difference is within noise.
- **The misses that remain are GIS jargon.** All semantic methods missed "draw a one mile ring around each school" (`buffer_geometries`), "merge these parcels into one shape" (`union_geometries`), "does this point fall inside that polygon" (`query_geometry_relation`), "find web maps about wildfire" (`search_portal`), and "convert a mile marker … to a map location" (`measure_to_geometry`). MCP-Zero's real method has the model rewrite the request into its own `server:` and `tool:` fields. A model that knows GIS would likely write "buffer" or "union" there. This offline version cannot test that.

## Limits

- **Small, hand-written ground truth.** I wrote the 42 tasks after seeing the tool names. I tried to use user language rather than description wording, but bias is possible in either direction.
- **No model in the loop.** Both papers measure which tool the *model* chooses. This measures only whether retrieval puts the right tool in front of it. The model benchmark is the next step in `tasks/todo.md`.
- **One small embedding model.** MCP-Zero used OpenAI `text-embedding-3-large`. A larger local model may do better.
- **One catalog.** 187 tools is far below the thousands in both papers' stress tests.
