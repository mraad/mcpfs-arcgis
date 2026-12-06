"""Compare tool-retrieval methods on the arcctl catalog plus the dummy server.

Methods: mcpfs literal substring search (as mounted), keyword OR search, BM25,
embedding top-k (RAG-MCP style), and MCP-Zero two-stage server/tool scoring.

Run from the repository root:
  uv run --with sentence-transformers python examples/tool-retrieval/bench.py
"""

import json
import math
import re
import signal
import subprocess
import sys
from collections import Counter
from pathlib import Path

import numpy as np
from sentence_transformers import SentenceTransformer

HERE = Path(__file__).parent
ARCCTL = HERE.parents[2] / "arcctl" / "dist" / "arcctl"
MODEL = "sentence-transformers/all-MiniLM-L6-v2"
KS = (1, 5, 11)  # MCP-Zero uses top 11
STOP = set("a an and any are as at be by can do does for from how i in into is it its me my of on or our so that the these this to what when where which who with yet".split())

sys.path.insert(0, str(HERE.parent / "multi-server"))
from dummy_server import TOOLS as DUMMY_TOOLS  # noqa: E402


def arcctl_tools():
    """Full descriptions through MCP tools/list (what mcpfs sees), plus each tool's router."""
    proc = subprocess.Popen([str(ARCCTL), "serve", "--transport", "stdio"], stdin=subprocess.PIPE,
                            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
    assert proc.stdin and proc.stdout
    for message in ({"id": 1, "method": "initialize", "params": {"protocolVersion": "2025-11-25", "capabilities": {},
                     "clientInfo": {"name": "bench", "version": "1"}}},
                    {"method": "notifications/initialized"}, {"id": 2, "method": "tools/list", "params": {}}):
        proc.stdin.write(json.dumps({"jsonrpc": "2.0", **message}) + "\n")
    proc.stdin.flush()
    reply = {}
    signal.alarm(60)  # fail instead of hanging if arcctl never answers
    for line in proc.stdout:
        reply = json.loads(line)
        if reply.get("id") == 2:
            break
    signal.alarm(0)
    proc.stdin.close()
    proc.wait(timeout=10)
    assert reply.get("id") == 2, "arcctl closed stdout before answering tools/list"
    result = reply["result"]
    assert not result.get("nextCursor"), "paginate tools/list"
    listing = json.loads(subprocess.run([str(ARCCTL), "tool", "list", "--json"], capture_output=True, text=True,
                                        check=True).stdout)
    router = {tool["name"]: tool["router"] for tool in listing}
    return [{"server": "arc", "group": router[t["name"]], "name": t["name"], "description": t.get("description", "")}
            for t in result["tools"]]


def catalog():
    tools = arcctl_tools() + [{"server": "dummy", "group": "dummy", "name": t["name"], "description": t["description"]}
                              for t in DUMMY_TOOLS]
    for tool in tools:
        tool["id"] = f"{tool['server']}/{tool['name']}"
    names = Counter(tool["name"] for tool in tools)
    for tool in tools:  # merged-view path, with mcpfs's collision prefix
        tool["path"] = f"tools/{tool['server']}:{tool['name']}" if names[tool["name"]] > 1 else f"tools/{tool['name']}"
    return sorted(tools, key=lambda tool: tool["path"])


def words(text):
    return [w for w in re.findall(r"[a-z0-9]+", text.lower()) if w not in STOP]


def literal(query, tools):
    """mcpfs search: case-insensitive literal substring of path, name, and description, in tree order."""
    q = query.lower()
    return [t["id"] for t in tools if q in f"{t['path']}\n{t['name']}\n{t['description']}".lower()]


def keyword_or(query, tools):
    """Generous stand-in for an agent that runs mcpfs search once per keyword and counts hits."""
    terms = {w for w in words(query) if len(w) >= 3}
    scored = [(sum(w in f"{t['name']} {t['description']}".lower() for w in terms), t["id"]) for t in tools]
    return [i for s, i in sorted(scored, key=lambda x: -x[0]) if s > 0]


def bm25(query, tools, k1=1.5, b=0.75):
    docs = [words(t["name"].replace("_", " ") + " " + t["description"]) for t in tools]
    avg = sum(map(len, docs)) / len(docs)
    df = Counter(w for d in docs for w in set(d))
    n = len(docs)
    terms = words(query)
    scores = []
    for t, d in zip(tools, docs):
        tf = Counter(d)
        s = sum(math.log(1 + (n - df[w] + 0.5) / (df[w] + 0.5)) * tf[w] * (k1 + 1)
                / (tf[w] + k1 * (1 - b + b * len(d) / avg)) for w in terms if w in tf)
        scores.append((s, t["id"]))
    return [i for s, i in sorted(scores, key=lambda x: -x[0]) if s > 0]


class Embedder:
    def __init__(self, tools):
        self.model = SentenceTransformer(MODEL)
        self.tools = tools
        self.tool_vecs = self.encode([t["name"].replace("_", " ") + ": " + t["description"] for t in tools])
        groups = sorted({t["group"] for t in tools})
        # MCP-Zero enriches short server descriptions with an LLM summary; this stand-in uses the group's tool names.
        self.group_vecs = dict(zip(groups, self.encode(
            [f"{g}: " + ", ".join(t["name"].replace("_", " ") for t in tools if t["group"] == g) for g in groups])))

    def encode(self, texts):
        return np.asarray(self.model.encode(texts, normalize_embeddings=True))

    def dense(self, query):
        s = self.tool_vecs @ self.encode([query])[0]
        return [self.tools[i]["id"] for i in np.argsort(-s)]

    def mcp_zero(self, query):
        """Score = (s_server * s_tool) * max(s_server, s_tool), with the group as the server stage.
        shortcut: the same query fills both stages; MCP-Zero has the model write separate server and tool fields."""
        q = self.encode([query])[0]
        s_tool = np.clip(self.tool_vecs @ q, 0, None)
        s_group = np.array([max(float(self.group_vecs[t["group"]] @ q), 0.0) for t in self.tools])
        score = s_group * s_tool * np.maximum(s_group, s_tool)
        return [self.tools[i]["id"] for i in np.argsort(-score)]


def recall(ranked, expect, k):
    return any(i in expect for i in ranked[:k])


def main():
    tools = catalog()
    tasks = json.loads((HERE / "tasks.json").read_text())
    known = {t["id"] for t in tools}
    missing = {e for task in tasks for e in task["expect"]} - known
    assert not missing, f"ground truth names not in catalog: {missing}"
    emb = Embedder(tools)
    methods = {
        "mcpfs literal search": lambda q: literal(q, tools),
        "keyword OR (per-word search)": lambda q: keyword_or(q, tools),
        "BM25": lambda q: bm25(q, tools),
        f"embedding top-k ({MODEL.split('/')[-1]})": emb.dense,
        "MCP-Zero two-stage": emb.mcp_zero,
    }
    print(f"{len(tools)} tools in {len({t['group'] for t in tools})} groups, {len(tasks)} tasks\n")
    print("| Method | " + " | ".join(f"Recall@{k}" for k in KS) + " | No results |")
    print("| --- |" + " --- |" * (len(KS) + 1))
    misses = {}
    for label, rank in methods.items():
        ranked = [rank(task["query"]) for task in tasks]
        cells = [f"{sum(recall(r, set(t['expect']), k) for r, t in zip(ranked, tasks)) / len(tasks):.0%}" for k in KS]
        print(f"| {label} | " + " | ".join(cells) + f" | {sum(not r for r in ranked)} |")
        misses[label] = [t["query"] for r, t in zip(ranked, tasks) if not recall(r, set(t["expect"]), 11)]
    for label, queries in misses.items():
        print(f"\nMissed at k=11, {label} ({len(queries)}):")
        for q in queries:
            print(f"  - {q}")


if __name__ == "__main__":
    main()
