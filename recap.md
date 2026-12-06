# mcpfs and arcctl recap

mcpfs exposes Model Context Protocol (MCP) tools as executable files on a read-only Linux filesystem. arcctl provides the ArcGIS tools. A Python script can invoke a mounted tool, read its JSON response, and pass the result to the next step.

The project overview uses the sibling `../arcctl` checkout as a reference. It covers the filesystem layout, the tool invocation path, and examples for stdio and HTTP. [Project overview](docs/overview.md)

## What we verified

| Check | Result |
| --- | --- |
| Direct arcctl smoke test | Set `ARCGIS_PORTAL_URL` to public ArcGIS Online. The anonymous `portal_info` call returned HTTP 200. |
| Linux FUSE mount | Built `mcpfs-fusefs` in an OrbStack Linux container with access to `/dev/fuse`. Mounted arcctl over stdio, found `tools/portal_info` with the mounted catalog search, and ran it successfully. Verified the unmount. |
| App authentication | The organization portal issued a client-credentials token. Its routing service rejected the token with `Invalid Token`. |
| Saved user login | Ran `arcctl login` through the browser. A separate arcctl process reused the refreshable session with `ARCCTL_TOKEN` unset. The authenticated user lookup returned HTTP 200. |
| Authenticated drive-time test | Geocoded a private test address with a score of 100 out of 100. The mounted routing tool returned one five-minute Driving Time polygon. Its WGS 84 geodesic area was **7.78 km² (3.00 mi²)**. |
| Web map | Created a private ArcGIS Web Map. Read the saved item back and verified that it contained the address point and the polygon. Unmounted the filesystem after the test. |

## How the data moved

1. Run the mounted geocoder and capture its JSON response.
2. Pass the matched coordinates to the mounted routing tool.
3. Measure the returned polygon on the WGS 84 ellipsoid.
4. Build a Web Map document with the point and polygon.
5. Save the document through the ArcGIS portal API.
6. Read the portal item back to verify its layers and access level.

mcpfs gave the script executable tool files. The script captured standard output and passed the intermediate data directly between operations. The model received selected results such as the address match, area, and map link. Printing the full tool response into the chat would also send the polygon coordinates into its context.

## Documentation and draft

- The illustrated runbook covers login, container setup, the mount, the analysis, verification, and cleanup. It includes a data-flow figure. [Runbook](examples/arcctl-drive-time/README.md)
- The documented script uses pyproj for the area calculation. Its area calculation and map construction were checked against the recorded polygon. The runbook and the script were opened in Zed. [Python script](examples/arcctl-drive-time/run.py)
- **A Five-Minute Drive Through an MCP Filesystem** was published on Blogger on 2026-12-06 at https://thunderheadxpler.blogspot.com/2026/12/a-five-minute-drive-through-mcp.html, with labels **ArcGIS**, **MCP**, and **Python**. Earlier writing samples guided the voice. The post uses direct sentences, single-action steps, and two diagrams. [Local Blogger source](posts/mcpfs-five-minute-drive.html)
- The Blogger draft uses the public Esri campus at **380 New York Street, Redlands, California 92373**. It presents Redlands as a worked example. The draft excludes the earlier street address, credentials, and private map link. Blogger confirmed that the lessons and to-do sections were saved and the post retained draft status.

## Multi-server Stage A (2026-12-06)

The dummy server and the fixture server were mounted together, with no ArcGIS login. The merged `tools/` view, `search`, a pipe from one server's tool into the other's, the 120-second tool limit, and failure isolation all worked as documented. One surprise: a stdio server that takes 10 seconds or more to answer its first request makes the whole mount fail, because of how rmcp 3.6.0 falls back between handshakes. rmcp 3.12.0 fixed this upstream (PR #1436). After the pin moved to 3.12.1, 12-second and 30-second startups mounted normally. Details are in `docs/mcp-composition-report.md`.

## Multi-server Stage B (2026-12-06)

arcctl and the dummy server were mounted together. Both have a `portal_info` tool, and the merged view showed them as `tools/arc:portal_info` and `tools/dummy:portal_info`. A Redlands five-minute drive time from arcctl was piped straight into the dummy server's `polygon_area`, which measured 9.0621 km². pyproj on the same polygon gave 9.0596 km², and the earlier `run.py` result was 9.06 km². The Linux arcctl tarball used was older (v0.26.0, 151 tools) than the Mac binary (v0.30.0, 184 tools). The `../arcctl/dist` archives were then rebuilt at v0.30.0, and the Linux binary now lists the same 184 tools.

## Lesson learned

Capturing a mounted tool’s output gives the script control over what enters the conversation. The full geometry stays available for measurement and mapping. Reading the saved web map back also checks something the area calculation cannot check by itself. It confirms that the portal stored both layers.

## To-do

- [x] Run the five-minute drive-time analysis from the Redlands campus.
- [x] Record the measured Redlands area: **9.06 km² (3.50 mi²)**, match score 100.
- [ ] Inspect the address point and polygon in ArcGIS Map Viewer.
- [x] Try a batch of start points and report one row per address.

| Start point | Match score | Five-minute area |
| --- | --- | --- |
| 380 New York St, Redlands, CA 92373 | 100 | 9.06 km² (3.50 mi²) |
| 1325 Morris Dr, Chesterbrook, PA 19087 | 100 | 8.07 km² (3.12 mi²) |
| 3325 Springbank Ln, Charlotte, NC 28226 | 100 | 2.81 km² (1.09 mi²) |

All three items are private. The script verified the access level and both layers of each item. The filesystem was unmounted and the container stopped after the batch.

The Redlands rerun ran on 2026-12-06 over the stdio mount. `run.py` now takes the address, city, region, and postal code as arguments. ArcGIS matched **380 New York St, Redlands, California, 92373** with a score of 100. The five-minute Driving Time polygon measured **9.06 km² (3.50 mi²)**. The script saved a private Web Map item and verified its access level and both layers. On the same day, the Blogger draft got a "The Redlands result" section with the 9.06 km² area, and its two Redlands to-dos were removed. It is still a draft and its labels are unchanged. Later updates added a "Where the polygon went" data-flow subsection and an "A small batch" section with the three-row table, and removed the batch to-do. The HTTP mount example was documented without a live test.

Later on 2026-12-06, the post got a "Two servers in one mount" section. It covers the Stage B collision prefixes, the cross-server pipe (9.0621 km² against 9.0596 km² from pyproj), and the rmcp slow-start fix. The post was then published, and its to-do list was removed. LinkedIn and X text that links to it is in `posts/mcpfs-five-minute-drive-social.md`.
