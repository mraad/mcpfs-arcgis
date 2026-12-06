# mcpfs project overview

mcpfs exposes Model Context Protocol (MCP) servers as a read-only Linux filesystem. MCP defines how clients discover and call tools or read resources from a server. With mcpfs, a shell script can call a tool by running a file on the mount.

arcctl is an MCP server for ArcGIS workflows. In this guide, mcpfs mounts arcctl and runs its `search_portal` tool.

## How mcpfs works

![A Linux host process uses FUSE. A Linux guest process uses virtio-fs. Both adapters use the same VFS to reach an MCP server over stdio or HTTP.](images/mount-paths.png)

The virtual filesystem (VFS) opens an MCP session with each server at mount time. It builds a catalog from what the servers advertise. The VFS uses the same catalog rules for both adapters.

| Path | What it provides |
| --- | --- |
| `tools/` | Executable Bash scripts for MCP tools. |
| `resources/` | Files for server-provided data. The VFS fetches data on open and can reuse cached data. |
| `skills/` | Skill instructions and supporting files, when the server supplies them. |
| `search` | A command that searches names and descriptions in the local catalog. |

A directory appears when the catalog has entries for it. Remount to refresh names and tool schemas. A named mount can expose multiple servers under separate directories and in merged views.

Linux FUSE serves a local mount. With virtio-fs, a host daemon serves the filesystem to a Linux guest through a vhost-user socket. The guest uses the `mcpfs` helper and Bash to run the mounted commands.

## What happens when you run a tool

![The mounted search_portal command sends JSON through ioctl. mcpfs calls arcctl over MCP. arcctl queries the ArcGIS portal. Results return through the same layers.](images/arcctl-tool-call.png)

The `mcpfs` helper converts the arguments to a JSON object. It sends the JSON to the daemon through Linux `ioctl` requests on the mounted tool file. The daemon uses the inode to identify the tool. It sends an MCP `tools/call` request to the server.

The tool script writes the result to standard output. If the server supplies structured content, the script prints it as JSON. A tool error returns a nonzero exit status.

The mount blocks filesystem writes. MCP tools can still change data on the server. A process that can run a mounted tool can use the server credentials available to the daemon or its child process. Use trusted servers. mcpfs is a developer demo.

## Example 1 — Mount arcctl over stdio

Run this example from the mcpfs repository root on Linux. You need Bash, access to `/dev/fuse`, and the `fusermount3` helper. Install arcctl on your `PATH`. Configure your ArcGIS portal and sign in with arcctl. Keep the ArcGIS router enabled. [arcctl quick start](../../arcctl/QUICKSTART.md)

1. Build mcpfs. See the [build requirements](../README.md#build).

   ```sh
   cargo build --workspace --locked --release
   ```

2. Create the mount directory.

   ```sh
   mkdir -p /tmp/arcctl-mcp
   ```

3. Mount arcctl.

   ```sh
   target/release/mcpfs-fusefs mount stdio:// /tmp/arcctl-mcp -- arcctl serve --transport stdio
   ```

   mcpfs starts arcctl as a child process. The mount command stays in the foreground.

4. In a second terminal, find the portal search tool.

   ```sh
   /tmp/arcctl-mcp/search --tools search_portal
   ```

5. Read the tool help.

   ```sh
   /tmp/arcctl-mcp/tools/search_portal --help
   ```

6. Search the portal for up to five web maps.

   ```sh
   /tmp/arcctl-mcp/tools/search_portal --pretty --q 'type:"Web Map"' --num=5
   ```

7. Unmount the filesystem.

   ```sh
   fusermount3 -u -- /tmp/arcctl-mcp
   ```

## Example 2 — Mount arcctl over HTTP

This example uses the same setup and mount directory. The HTTP server and the mount each run in a terminal.

1. Start arcctl on the local host.

   ```sh
   arcctl serve --transport http --host 127.0.0.1 --port 8888
   ```

2. In a second terminal at the mcpfs repository root, mount the HTTP endpoint.

   ```sh
   target/release/mcpfs-fusefs mount http://127.0.0.1:8888/mcp /tmp/arcctl-mcp
   ```

3. In a third terminal, pass the search arguments as a JSON object.

   ```sh
   /tmp/arcctl-mcp/tools/search_portal '{"q":"type:\"Web Map\"","num":5}'
   ```

4. Unmount the filesystem.

   ```sh
   fusermount3 -u -- /tmp/arcctl-mcp
   ```

5. Stop arcctl with Ctrl+C in the first terminal.

## References

- Mount options, cache behavior, and the tool invocation interface. [mcpfs README](../README.md)
- Local reference checkout for the example server. [../arcctl](../../arcctl/)
- Public reference for readers without the sibling checkout. [arcctl repository](https://github.com/EsriPS/arcctl)
