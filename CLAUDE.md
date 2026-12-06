# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

mcpfs exposes MCP servers as a read-only Linux filesystem: `tools/` (executable Bash scripts), `resources/`, `skills/`, and a `search` script. It is served either as a local FUSE mount or to a Linux guest over vhost-user virtio-fs. It is a developer demo, Linux-only; `README.md` is the authoritative user-facing spec (naming rules, limits, cache behavior, ioctl ABI) — keep it in sync when behavior changes.

The dev host is macOS, so FUSE/virtio-fs binaries do not build or run natively here. Build and test inside a Linux container or VM (`examples/arcctl-drive-time/` shows the Docker setup with `/dev/fuse`).

## Commands

Run from the repo root (Rust 2024 edition, workspace; TLS needs a C compiler, `pkg-config`, OpenSSL headers):

```sh
cargo build --workspace --locked --release
cargo test --workspace --locked                      # tests spawn tests/mcp_server.py, so python3 is required
cargo test --locked -p mcpfs-vfs <test_name>         # single test in one crate
cargo fmt --all -- --check
cargo clippy --workspace --all-targets --locked -- -D warnings
cargo test --locked -p mcpfs-fusefs --test linux_mount -- --ignored   # live FUSE test; needs /dev/fuse + fusermount3
```

`scripts/mount`, `scripts/unmount`, `scripts/demo` wrap `cargo run -p mcpfs-fusefs -- mount …`, `fusermount3 -u`, and `examples/fuse-single/run.sh`. Example `run.sh` scripts source `examples/fuse.sh` or `examples/qemu.sh`, which source `examples/build.sh` (builds a binary, locates the Python fixture server).

## Architecture

Five crates; adapters are thin, all semantics live in `mcpfs-vfs`:

- **`vfs/` (`mcpfs-vfs`)** — the core. `session.rs` parses mount args (`parse_mount`: single-server vs. repeated `--server NAME URI`) and owns per-server MCP sessions; `mcp.rs` is the MCP client logic (discovery with pagination, skills extension, resource reads, tool calls, subscriptions); `http.rs`/`stdio.rs` are transports (via `rmcp`). `tree.rs` projects the catalog into inodes and paths (URI→path encoding, merged multi-server views, collision prefixes). `cache.rs` is the per-server content cache; `catalog_budget.rs` enforces the 64 MiB / 262,144-node discovery budget. `tool.rs` + `tool/help.rs` generate each tool's Bash script from `tool.sh` (help is embedded as `#` comment lines read back by the script itself). `search.rs` builds the local search index. `lib.rs` exposes the `Vfs` type and `FsError`/`Attr`/`FileKind` used by both adapters.
- **`ioctl/` (`mcpfs-ioctl`)** — the tool-invocation ABI shared by both adapters (APPEND/RUN/NEXT ioctls on the opened tool file, framed 4 KiB chunks), xattr listing, and `FsError`→errno mapping. Also the client side (`invoke_cli`) used by the helper.
- **`src/` (`mcpfs`)** — the guest/local helper binary. Generated scripts call `mcpfs invoke TOOL_PATH …` / `mcpfs search …`; the helper encodes args as JSON and talks to the daemon via ioctls. The script hardcodes the helper's path, so it must stay at its original path while mounted.
- **`fusefs/` (`mcpfs-fusefs`)** — FUSE adapter (`fs.rs`) and `mount` CLI.
- **`virtiofs/` (`mcpfs-virtiofs`)** — vhost-user backend: `transport.rs` handles queues/shared memory, `fs.rs` maps requests to the VFS, and enforces per-connection limits (open files, deferred opens, byte budgets → `EAGAIN`/`EMFILE`/`ENOSPC`). `virtiofs/tests/vhost_user.rs` exercises real vhost-user queues without a VM.

Flow for a tool call: script parses options in Bash → helper builds JSON → ioctls on the script fd → daemon picks the tool by inode → MCP `tools/call` → result framed back → script prints it. MCP requests run off the FS dispatcher, so listings and reads proceed while a call is pending.

## Conventions

- `tests/mcp_server.py` is the single Python fixture MCP server used by Rust tests and examples; extend it when a test needs new server behavior. `fusefs/tests/mounted.py` runs assertions against a live mount.
- Unit tests live in sibling `tests.rs` modules (e.g. `vfs/src/tool/tests.rs`, `vfs/src/cache/tests.rs`) or inline `mod tests`.
- `rmcp` is pinned to an exact version (`=3.12.1`; upstream shipped `=3.6.0`, bumped 2026-12-06 to fix a slow-start handshake failure) in the workspace `Cargo.toml`; always build with `--locked`.
- `docs/overview.md`, `examples/arcctl-drive-time/`, and `posts/` are user additions (arcctl/ArcGIS demo, blog post) on top of the upstream release; they are documentation, not code paths.
