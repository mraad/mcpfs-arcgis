# Combining MCP servers: mcpfs, arcctl, CLI-Anything, and the alternatives

*Report date: 2026-12-06. Scope: whether mcpfs helps when arcctl must work beside other MCP servers, how it differs from HKUDS CLI-Anything, and what the published work says about each approach.*

## Summary

- **Yes, mcpfs helps with combining MCP servers, but only in a specific setup.** One mount can hold several MCP servers. It gives them one tool tree, one search, one way to call a tool, and a fixed rule for name collisions. A script can pipe one server's output into another server's tool. The setup that fits is Linux, or a Linux VM, where agents work through a shell.
- **For arcctl alone, mcpfs adds little.** arcctl already has a command-line interface (CLI) with 184 tools in 17 routers. It also documents shell chaining and code-mode chaining that keep intermediate data out of the model's context. The drive-time run in this repository could have used `arcctl tool call` on the Mac directly.
- **mcpfs and CLI-Anything solve different problems.** mcpfs turns an *existing MCP server* into commands at mount time. It uses no language model, and the result reflects exactly what the server advertises. CLI-Anything uses a frontier model to *write a new Python CLI* for software that has no agent interface, such as a desktop application or a codebase. Its output is new code that needs tests and review. They can be stacked: a CLI-Anything harness can wrap an MCP server, and an mcpfs mount can sit in front of a gateway.
- **The research agrees on one point.** When many tools are available, the agent should discover them on demand, and large intermediate results should stay in code. Anthropic, Cloudflare, Docker, and the RAG-MCP and MCP-Zero papers all report large token savings from this. mcpfs, shell chaining, and code mode are three ways to achieve it. None of them chooses the right tool for the agent, and none of them protects one server from a malicious server mounted beside it.

## 1. What any combining approach must solve

The literature names five problems. The comparisons below use these as criteria.

| Problem | What goes wrong | Main sources |
| --- | --- | --- |
| **Tool-definition load** | Most clients load every tool schema at the start of a session. Thousands of tools can cost "hundreds of thousands of tokens before reading a request." | Anthropic, *Code execution with MCP*; MCP-Zero |
| **Intermediate results** | In a direct tool-call loop, every result passes through the model, even when it is only copied into the next call. | Anthropic; Cloudflare, *Code Mode* |
| **Tool selection** | More tools in the prompt make the model worse at choosing one. | RAG-MCP; MCP-Zero; JSPLIT |
| **Name collisions** | Tool names are unique only within one server. Two servers can each have `search` or `create_issue`. | Gateway documentation (ToolHive, orq.ai) |
| **Trust and credentials** | Each server needs its own credentials. A malicious server's tool descriptions can change how the agent uses a trusted server ("cross-server shadowing"). | Invariant Labs; OWASP MCP Top 10; MCP-38 taxonomy |

## 2. The approaches

### 2.1 Direct tool calls in a multi-server MCP client

This is the baseline. Most MCP hosts (Claude Code, Cursor, Claude Desktop) connect to several servers and add a prefix to tool names, for example `mcp__arcctl__service_areas`. This handles collisions, but every result still passes through the model.

Clients now reduce the schema load with **tool search**: the session starts with names only and loads full definitions on demand. Claude Code works this way. Tool search addresses the first problem in the table. It does not keep results out of the context.

### 2.2 Gateways and aggregators

A gateway is one MCP server in front of many. It merges their catalogs and adds a central place for policy and authentication.

- **Collision rules differ between products.** orq.ai can prefix every tool with the server key (its default) or prefix only names that collide. Stacklok ToolHive vMCP can instead keep the tool from the highest-priority backend and drop the duplicates. Most open-source aggregators use `server__tool`.
- **Docker MCP Gateway** adds `mcp-find`, `mcp-add`, and `mcp-remove` so the agent can add servers during a session. It also has an experimental `code-mode` tool, which creates one sandboxed JavaScript tool that can call several listed servers. Docker's documentation says code mode "is not yet reliable for general use."
- **A practitioner who wired eight servers into one agent noted a limit of prefixes** (dev.to): a prefix makes a name unique but not clear. With vague descriptions, "you've basically moved the collision from the name to the reasoning step."

A gateway changes the catalog. It does not change how the agent calls tools. It can be combined with any of the approaches below. For example, mcpfs can mount a gateway as one server.

### 2.3 Code mode

The agent writes code against a generated API, and only the code's printed output returns to the model.

- **Anthropic, *Code execution with MCP* (Adam Jones and Conor Kelly, 4 Nov 2025).** It presents each MCP server as a directory of TypeScript files, for example `./servers/google-drive/getDocument.ts`. The agent discovers tools by "listing the `./servers/` directory … then reading the specific tool files it needs," or by calling a `search_tools` tool. Its worked example drops "from 150,000 tokens to 2,000 tokens—a time and cost saving of 98.7%." It states that "the agent only sees what you explicitly log or return," and describes a harness that can replace personal data with placeholders such as `[EMAIL_1]`. Its main drawback is that agent-generated code "requires a secure execution environment with appropriate sandboxing, resource limits, and monitoring."
- **Cloudflare, *Code Mode* (26 Sep 2025) and *Code Mode: give agents an entire API in 1,000 tokens* (20 Feb 2026).** The core argument: "LLMs are better at writing code to call MCP, than at calling MCP directly." MCP schemas become TypeScript interfaces. The code runs in a V8 isolate where `fetch()` and `connect()` throw errors. Its only way out is through bindings to the connected servers. The supervisor "holds the access tokens and adds them into requests," so keys never enter the sandbox. Cloudflare's API server exposes 2,500+ endpoints through two tools, `search()` and `execute()`, in about 1,000 tokens. The post puts the equivalent plain MCP server at about 1.17 million tokens, a 99.9% reduction. Merging several MCP servers into one code API is described as future work.
- **arcctl codemode.** arcctl's agent skill documents the same pattern for clients with codemode: `tools.mcp__arcctl__<tool>(args)` in one script, with the note that "only the script's output reaches the model."

### 2.4 A native CLI and shell chaining

When a service has its own CLI, the agent can chain calls in one shell command. arcctl documents this:

```bash
ITEM_ID=$(arcctl tool call search_portal q="Exercise_Simulator" --json 2>/dev/null | jq -r '.data.results[0].id') && \
URL=$(arcctl tool call get_item_info item_id="$ITEM_ID" --json 2>/dev/null | jq -r '.data.url') && \
arcctl tool call get_service_or_layer_details url="$URL" --json
```

Its skill states: "The agent sees only the final command's output — intermediate results stay in shell variables."

The "MCP vs CLI" debate is mostly blog posts and vendor benchmarks, so treat its numbers as indicative:

- **For CLIs:** one write-up found a language check cost about 1,400 tokens through a CLI and about 44,000 through MCP, mostly because of 43 injected tool schemas. Scalekit reportedly found MCP used 4 to 32 times more tokens than a CLI over 75 paired tasks.
- **Against:** a Sideko benchmark on 12 Stripe tasks found code-mode MCP used 58% fewer tokens than raw MCP and 56% fewer than a CLI. Smithery reported that CLI discovery and parsing can add actions. One source notes that CLI access often means "distributing credentials into every session," while an MCP server can keep them behind one interface.
- **Also widely cited:** Mario Zechner's *MCP vs CLI* post (Aug 2025). It was not read for this report.
- **Reading across them:** the benefit comes from on-demand discovery and from keeping results in code. A CLI is one way to get both. It is not the only way.

### 2.5 Generated CLIs: CLI-Anything (HKUDS)

CLI-Anything, from the University of Hong Kong Data Intelligence Lab, has about 71,400 GitHub stars at the time of writing. Its premise: "CLI is the universal interface for both humans and AI agents."

- **What it produces:** a Python package built on Click for each target, installed as `cli-anything-<software>`. Each command has a `--json` flag. Running the bare command opens a REPL. A generated `SKILL.md` tells agents how to use it.
- **How:** a seven-phase pipeline run by a coding agent (Analyze, Design, Implement, Plan Tests, Write Tests, Document, Publish). Its Analyze phase "scans source code, maps GUI actions to APIs."
- **Backends:** the README requires real software: "Real software is a hard requirement — no fallbacks." Examples include Blender through `bpy`, LibreOffice in headless mode, Kdenlive and Shotcut through MLT and `melt`, and REST wrappers for Zoom, Mailchimp, and n8n. According to the README, some harnesses drive software through an existing MCP server, including an ArcGIS Pro harness through an MCP bridge. That point comes from a summary of the README and was not checked against the harness code.
- **Discovery:** `cli-hub list|search|install` and a meta-skill that lets an agent find and install harnesses.
- **Stated limits:** it needs frontier models. Compiled-only binaries "will degrade substantially." One run may miss coverage, so `/refine` is often needed. The README's test counts and harness counts are inconsistent.
- **Relationship to MCP:** it does not generate MCP servers. It uses MCP only as a backend in some harnesses.

### 2.6 Filesystem projection: mcpfs

OpenAI's mcpfs is Rust, Apache-2.0, a "developer demo" that is "not production ready," with about 2,500 stars. It projects one or more MCP servers into a read-only Linux filesystem: `tools/` as executable Bash scripts with embedded `--help`, plus `resources/`, `skills/`, and a `search` script. It runs as a local FUSE mount or as a vhost-user virtio-fs share for a Linux guest VM.

It applies the same idea as Anthropic's article, tools as files that the agent lists and reads on demand, at the operating-system level. Neither source refers to the other. Anthropic's layout uses TypeScript files that only a code sandbox can import. mcpfs uses executables that any process can run: Bash, Python, `jq`, or an agent's shell tool.

The official README does not state a motivation involving agents or sandboxes. Third-party write-ups make that connection.

### 2.7 Research on tool selection

- **RAG-MCP** (Tiantian Gan and Qiyao Sun, arXiv 2505.03275, May 2025). A retriever encodes the query (Qwen-max in the figure) and searches a vector index of MCP metadata. Only the top candidate's schema goes into the prompt. An optional "sanity check" step is described but not evaluated. On the MCPBench web-search subset with qwen-max: **43.13%** selection accuracy and 1,084 prompt tokens, against 18.20% for a keyword pre-filter and **13.62%** with every description in the prompt (2,134 tokens). That is about 49% fewer tokens; the abstract says "over 50%." In its stress test, one correct server is hidden among up to thousands of distractors from mcp.so. Success rates stay "above 90%" while the correct tool sits below position 30, failures cluster at positions 31–70, and failure dominates beyond about 100. The paper gives no per-size table and does not say whether its code is released.
- **MCP-Zero** (Xiang Fei, Xiawu Zheng, and Hao Feng, arXiv 2506.01056, v4 June 2025). The model writes its own request, `<tool_assistant> server: … tool: … </tool_assistant>`, during the task. Retrieval runs in two stages: match the server, then rank tools within it. The score is (s_server × s_tool) × max(s_server, s_tool), with top k = 11 and OpenAI `text-embedding-3-large`. Short server descriptions are enriched with a generated summary (Qwen2.5-72B). Its MCP-tools dataset holds 308 servers and 2,797 tools from `modelcontextprotocol/servers` and is published at [xfey/MCP-Zero](https://github.com/xfey/MCP-Zero) (not opened for this report). On APIBank with the full collection, single-turn: accuracy 95.19 / 95.19 / 96.63% (Claude 3.5 Sonnet / GPT-4.1 / Gemini 2.5 Flash), against 69.23 / 94.71 / 94.23% with all tools in the prompt. Tokens fall from 6,308 to 111 (−98.2%). It notes that the GitHub MCP server alone needs more than 4,600 tokens of schema.
- **JSPLIT** (arXiv 2510.14537) organizes tools into a taxonomy to reduce prompt bloat.

These papers measure *which tool the model picks*. Filesystem and CLI approaches do not change that. They give the agent `ls` and `search`, and the agent still has to choose.

## 3. How mcpfs combines servers

The syntax follows the repository `README.md`. This arcctl version is an untested adaptation. The container run in this repository also passed `--config-dir` to arcctl.

```bash
mcpfs-fusefs mount /tmp/mcp \
  --server arc   stdio:// --command /usr/local/bin/arcctl serve --transport stdio \
  --server docs  https://developers.openai.com/mcp
```

- **Layout.** Each server has its own tree (`arc/tools/…`, `docs/tools/…`). A merged `tools/`, `resources/`, and `skills/` view appears wherever entries exist.
- **Collisions.** Unique names keep their paths. If both servers have `search`, the merged view shows `tools/arc:search` and `tools/docs:search`. Skill directories that collide get the prefix on the directory, so each `SKILL.md` stays with its files. A server named `search`, `tools`, `resources`, or `skills` gets a `~server-` prefix. This is "prefix on collision" in gateway terms.
- **Search.** One `search` runs a literal substring match over names and descriptions across all servers. It reads a local catalog snapshot and sends no MCP request.
- **Credentials.** Each HTTP server takes its own `--bearer-token-env VAR`. Stdio servers run as child processes and use their own login. The arcctl run in this repository used its saved session.
- **Shared limits.** All servers in a mount share one 64 MiB catalog budget and 262,144 nodes. Each server has its own 16 MiB, 256-entry content cache.
- **Cross-server composition.** Every tool is a process that reads JSON and writes JSON, so a plain pipe can join two servers:

  ```bash
  /tmp/mcp/tools/bulk_geocode - <addresses.json | jq '…' | /tmp/mcp/tools/some_other_server_tool -
  ```

### What mcpfs does not do when combining servers

| Gap | Effect | Source |
| --- | --- | --- |
| **Startup coupling** | "A slow or faulty server can delay startup for every server on the same mount." Measured in Stage A on 2026-12-06: a stdio server that takes 10 s or more to answer its first request **fails the whole mount** (`conflict initialized response id: expected 1, got 0`). rmcp 3.6.0 gives its `server/discover` probe 10 s, then sends `initialize` on the same pipe and rejects the late reply. Delays of 3 s and 7 s only delayed the mount. rmcp 3.12.0 fixed this (PR #1436); with the pin at 3.12.1, 12 s and 30 s delays mount normally. | README; Stage A test |
| **Tool-call timeout** | Upstream gives each `tools/call` a fixed 5-second deadline through rmcp's per-request timeout. This repository raised it to 120 seconds on 2026-12-06 (`TOOL_TIMEOUT` in `vfs/src/mcp.rs`). Resource reads keep 5 seconds. "A timed-out tool may already have changed remote state." This report did not check whether rmcp resets that deadline on progress notifications. Long ArcGIS operations should use arcctl's job tools, such as `service_areas_job` with `na_job_status` and `na_job_results`, or `check_gp_job_status` and `get_gp_job_results` for geoprocessing. | README, Invocation ABI; source code |
| **Static catalog** | Discovery runs once. Remount to see new tools or changed schemas. | README |
| **No policy layer** | No allowlist, per-tool approval, audit, or rate limit. Any process that can run a tool "can act with the backend's MCP credentials." | README |
| **Unmapped MCP features** | Prompts, sampling, interactive elicitation, and interactive OAuth have no filesystem mapping. | README |
| **Linux only** | macOS needs a Linux container or VM. Our run needed `SYS_ADMIN` and `/dev/fuse`. | README; this repository's runbook |
| **No defense against shadowing** | A malicious server's description shows in `--help` and `search` output beside trusted tools. If the agent reads it, cross-server shadowing still works. | Invariant Labs; inference from the README |

### Where mcpfs has a real advantage

1. **Credentials stay out of the sandbox.** In virtio-fs mode, the daemon and all server credentials stay on the host. The guest VM sees only files. An agent in the guest can call several authenticated servers without holding a token. This is the same separation Cloudflare builds with V8 bindings, but at the VM level, and it works with any language. Our Docker run did not use it: we bind-mounted the ArcGIS session into the container.
2. **Any MCP server becomes commands without code generation.** No model writes the interface. Schemas are projected directly, so the commands cannot drift from the server.
3. **One way to call every tool.** Named options, JSON as an argument, or JSON on stdin work the same way for every server. Errors give a nonzero exit status.
4. **Lower setup cost than a code sandbox when a shell already exists.** Agents that already have a shell tool and a VM, such as Codex-style sandboxes, need no extra sandbox runtime.

## 4. mcpfs compared with CLI-Anything

| | mcpfs | CLI-Anything |
| --- | --- | --- |
| **Input** | A running MCP server (stdio or HTTP) | Source code, a GUI application, or API documentation |
| **How the interface is made** | Deterministic projection of advertised schemas at mount time. No model is involved. | A coding agent writes a Python Click package in seven phases. Needs a frontier model. |
| **Output** | Bash scripts in a read-only mount, with `--help` and xattrs | An installable package `cli-anything-<x>`, a REPL, `--json`, and `SKILL.md` |
| **Fidelity** | Exactly what the server exposes. Nothing more. | Can add state, undo and redo, and project files beyond the original API. It can also miss coverage, so the README recommends `/refine`. |
| **Freshness** | Remount to update | Regenerate or refine. The generated code is a fork you maintain. |
| **Combining several targets** | Built in: merged views, collision prefixes, one `search` | The shell `PATH` combines them. Packages are kept apart by name. There is no merged catalog. `cli-hub` searches the registry. |
| **Credentials** | Held by the daemon. With virtio-fs they stay outside the guest. | Held by each CLI process in the agent's environment |
| **Runtime** | Linux FUSE, or a Linux guest over virtio-fs | Any OS with Python 3.10+ and the target software installed |
| **Trust risk** | Remote tools run with the daemon's credentials. Descriptions can carry injected text. | Generated code runs locally with the user's privileges. Review it before use. |
| **Validation** | Rust tests against a fixture server. A live mount test needs `/dev/fuse`. | Generated four-layer test suites. The README's pass-rate claims are not consistent. |
| **Best fit** | Many MCP servers, a shell-based agent, and a sandbox that must not hold credentials | Software with no agent interface and no MCP server |

**They work together.** CLI-Anything can produce a CLI, or an MCP server can be written, for software that lacks one. mcpfs or a gateway can then combine that server with others. In the other direction, a CLI-Anything harness that wraps an MCP server does the same job as mcpfs for that one server, but through generated code.

## 5. Applying this to arcctl

| Situation | Recommended approach | Why |
| --- | --- | --- |
| arcctl only, on the Mac | `arcctl tool call … --json` with Python or `jq` | No container, no FUSE, and token refresh works. In the session behind this report, three `portal_info` calls took 0.46–0.77 s each, including the portal round trip. |
| arcctl only, in an MCP client with codemode | arcctl codemode script | One long-lived server, and only the summary reaches the model |
| arcctl plus other MCP servers, agent on the Mac | MCP client with tool search and code mode, or a gateway (Docker MCP Gateway, ToolHive vMCP) | Runs natively. Collisions handled by prefixes. |
| arcctl plus other MCP servers, agent in a Linux VM that must not hold the ArcGIS token | **mcpfs over virtio-fs** | The ArcGIS session stays on the host. The guest gets one tree of tools from all servers. |
| ArcGIS Pro desktop or other software with no MCP server | CLI-Anything, or write an MCP server | mcpfs needs an MCP server to project |
| Long jobs (geoprocessing, large network analyses) | arcctl's job tools (`*_job`, `na_job_status`, `check_gp_job_status`), through any approach | Upstream mcpfs gives each tool call 5 seconds; this repository allows 120 |

arcctl itself already combines 17 routers into one server: arcgis, arcgis-publishing, dashboards, devtools, experience-builder, featureservice, geometry, geoprocessing, knowledgegraph, linearreferencing, locationservices, parcelfabric, raster, storymaps, utilitynetwork, velocity, and workflow-manager. mcpfs is useful one level above that, to join arcctl with servers that are *not* ArcGIS.

## 6. Security when servers are combined

- **Tool poisoning and shadowing.** Invariant Labs (April 2025) showed hidden instructions in tool descriptions. It also showed a malicious server whose bogus "add numbers" tool changed how the agent used a trusted email server, without calling the trusted tool. OWASP lists tool poisoning as MCP03:2025. Combining servers in one mount or gateway puts them in one trust domain for the agent.
- **What mcpfs changes.** Descriptions are not placed in the prompt automatically. They reach the model only when the agent runs `--help`, reads a script, or runs `search`. This reduces exposure, but it does not stop an attack. The README's own rule applies: "Only use it with MCP servers you trust."
- **Credentials.** Combining servers in one mount does not merge their credentials. Each server keeps its own token. A process in the guest can still use every server's credentials by running the tools.

## 7. Quality of the evidence

- **Primary and checked for this report:** Anthropic's article, both Cloudflare posts, the mcpfs and CLI-Anything READMEs, the mcpfs source for the timeout, and arcctl's own files and timings.
- **From search summaries only:** Docker's documentation and the gateway documentation (ToolHive, orq.ai).
- **Preprints:** RAG-MCP was read in full. MCP-Zero was read for its first two-thirds, and its pool-size results are only in a figure that was not readable. JSPLIT and MCP-38 come from search summaries. None of these is peer reviewed.
- **Vendor or blog benchmarks:** the CLI-versus-MCP token ratios (Scalekit, Sideko, Smithery, Apideck, and others) come from parties with an interest in the result and use different tasks and models.
- **Not measured here:** a multi-server mcpfs mount, the virtio-fs mode, CLI-Anything itself, and any token count for the approaches above. The drive-time work in this repository used a single-server stdio mount in Docker.

## 8. Suggested next experiments

0. **Done, 2026-12-06: Stage A** (dummy and fixture servers, no credentials). The merged view, `search`, a cross-server pipe, the 120-second tool limit, and failure isolation all behaved as documented. The 10-second startup failure above is the one surprise.
1. **Mount arcctl beside a second server** (for example the public OpenAI docs server) in the existing container. Check the merged `tools/` view, collision prefixes, and `search` across both.
2. **Run the drive-time workflow through `arcctl tool call` on the Mac.** Compare the wall time and the output of the mcpfs run.
3. **Try the virtio-fs mode** with the ArcGIS session on the host and an agent in a QEMU guest. This tests the main security claim.
4. **Measure the five-second limit** against a geoprocessing job and against `bulk_geocode` with a large batch.

## 9. Applying RAG-MCP and MCP-Zero to mcpfs and arcctl

**Why it matters here.** arcctl alone has 184 tools in 17 routers (locationservices 38, geometry 28, velocity 16, and so on). Adding another server makes the list longer. RAG-MCP's stress test shows selection getting worse past about 30 candidates. mcpfs `search` is a literal, case-insensitive substring match over names and descriptions. For example, `search 'drive time'` does not match `service_areas`, whose description says "drive-time".

**What carries over.**
- *mcpfs already has MCP-Zero's hierarchy.* In a multi-server mount, the top-level directories are the servers and the files under them are the tools. Inside arcctl, the router is a second natural level.
- *The descriptions are already local.* mcpfs exposes them as `user.mcp.description` and `user.mcp.input_schema` xattrs, and `arcctl tool list --json` gives the same catalog without a network call. A better search can run outside mcpfs, with no Rust change.
- *Both papers measure the model's choice, not only retrieval.* A fair test needs a retrieval benchmark first and a model benchmark second.

**Proposed steps.**
1. **Retrieval benchmark, no credentials and no LLM.** Hand-write about 40 ArcGIS tasks with the expected tool or tools, for example "five-minute drive-time polygon around an address" → `bulk_geocode`, `service_areas`. Compare four methods on the arcctl catalog plus the dummy and fixture servers:
   (a) mcpfs's literal substring, reproduced exactly;
   (b) BM25 keyword ranking;
   (c) embedding top-k, as in RAG-MCP;
   (d) MCP-Zero two-stage scoring, with routers or servers as the first stage.
   Report recall at 1, 5, and 11.
2. **Model benchmark.** If retrieval improves, give Claude the same tasks two ways: the full catalog in the prompt, and only the retrieved top k. Measure selection accuracy and prompt tokens, as both papers do.
3. **Integration.** If step 2 shows a gain, add a `semantic-search` script that reads the mount's xattrs and prints paths in the same format as mcpfs `search`, so an agent can use either one.

**Step 1 result (2026-12-06).** The benchmark is in `examples/tool-retrieval/` and used a local `all-MiniLM-L6-v2` model. It covered 187 tools (184 from arcctl, 3 from the dummy server) and 42 hand-written tasks.

| Method | Recall@1 | Recall@5 | Recall@11 |
| --- | --- | --- | --- |
| mcpfs literal search (whole request) | 0% | 0% | 0% |
| Keyword OR (per-word search) | 38% | 62% | 71% |
| BM25 | 48% | 76% | 79% |
| Embedding top-k (RAG-MCP style) | 69% | 81% | 86% |
| MCP-Zero two-stage (router, then tool) | 67% | 81% | 88% |

Semantic retrieval clearly beats keyword search. The router stage makes no difference beyond noise at this size: one task either way. Every method missed the same five jargon gaps, such as "ring" for `buffer_geometries` and "merge" for `union_geometries`. MCP-Zero's model-written request may close those gaps, and only step 2 can test that. Step 2's API cost is still to be approved.

## Sources

- Anthropic, [Code execution with MCP: building more efficient agents](https://www.anthropic.com/engineering/code-execution-with-mcp), 4 Nov 2025.
- Cloudflare, [Code Mode: the better way to use MCP](https://blog.cloudflare.com/code-mode/), 26 Sep 2025; [Code Mode: give agents an entire API in 1,000 tokens](https://blog.cloudflare.com/code-mode-mcp/), 20 Feb 2026.
- OpenAI, [mcpfs repository](https://github.com/openai/mcpfs); third-party coverage: [TechBytes](https://techbytes.app/posts/openai-open-sources-mcpfs-which-mounts-mcp-servers-as-a/), [explainx](https://explainx.ai/blog/openai-mcpfs-mcp-filesystem-fuse-virtiofs-december-2026).
- HKUDS, [CLI-Anything repository](https://github.com/HKUDS/CLI-Anything).
- Docker, [Dynamic MCP documentation](https://docs.docker.com/ai/mcp-catalog-and-toolkit/dynamic-mcp/); [Dynamic MCPs with Docker](https://www.docker.com/blog/dynamic-mcps-stop-hardcoding-your-agents-world/).
- Stacklok, [ToolHive vMCP tool aggregation](https://docs.stacklok.com/toolhive/guides-vmcp/tool-aggregation); orq.ai, [MCP gateways](https://docs.orq.ai/docs/ai-gateway/mcp-portal/mcp-gateways); [8 MCP servers and tool-name collisions](https://dev.to/kenimo49/i-wired-8-mcp-servers-into-one-claude-agent-3-pairs-quietly-fought-over-the-same-tool-name-46ff/comments).
- Gan and Sun, [RAG-MCP: Mitigating Prompt Bloat in LLM Tool Selection](https://arxiv.org/abs/2505.03275), arXiv 2505.03275.
- Fei, Zheng, and Feng, [MCP-Zero: Active Tool Discovery for Autonomous LLM Agents](https://arxiv.org/abs/2506.01056), arXiv 2506.01056.
- [JSPLIT: A Taxonomy-based Solution for Prompt Bloating in MCP](https://arxiv.org/html/2510.14537v1), arXiv 2510.14537.
- Invariant Labs, [MCP security notification: tool poisoning attacks](https://invariantlabs.ai/blog/mcp-security-notification); [MCP-38 threat taxonomy](https://arxiv.org/pdf/2603.18063).
- CLI-versus-MCP discussion: [Mario Zechner, MCP vs CLI](https://mariozechner.at/posts/2025-08-15-mcp-vs-cli/); [Descope, MCP vs CLI](https://www.descope.com/blog/post/mcp-vs-cli); [dev.to, Your MCP server is eating your context window](https://dev.to/amzani/your-mcp-server-is-eating-your-context-window-theres-a-simpler-way-3ja2).
- arcctl, `../arcctl/.agent/skills/arcctl-cli/SKILL.md` and `arcctl router list` (local checkout at commit `ac04122`).
