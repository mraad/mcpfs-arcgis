# Create a five-minute drive-time web map with mcpfs

The map shows the area a driver can reach in five minutes from **380 New York Street, Redlands, California 92373**, the public Esri campus address. ArcGIS matched the address with a score of 100 out of 100. Its routing service returned one polygon. The geodesic area was **9.06 km²**, or **3.50 mi²**. The result applies to the road network and travel mode used for that run.

The script saves a private Web Map with the address point and the drive-time polygon, and prints its Map Viewer link. Sign in with an account that can open the item.

## Script and data flow

Read the [complete Python script](run.py). It runs on the host. Docker connects it to a Linux container named `mcpfs-map`. Inside that container, mcpfs starts arcctl as a child process. They exchange Model Context Protocol (MCP) messages over standard input and standard output. Linux FUSE exposes each arcctl tool as an executable file.

<img src="../../docs/images/drive-time-data-flow.png" alt="Mounted tools return JSON to Python. Python sends the web map to the portal and a short summary to the caller." width="520">

| Operation | Where it runs | Output |
| --- | --- | --- |
| Discover services | Python calls the portal’s `portals/self` endpoint over HTTPS. | URLs for the portal’s geocoder and service-area service |
| Locate the address | Python runs the mounted `bulk_geocode` tool with `for_storage=True`. | Matched address, score, and point coordinates |
| Solve the drive time | Python passes the point to the mounted `service_areas` tool. | A polygon for the five-minute break |
| Measure the polygon | Python uses PROJ through the pyproj library on the host. | Geodesic area on the WGS 84 ellipsoid |
| Save the map | Python calls the portal’s `addItem` endpoint over HTTPS. | Web Map item ID |
| Verify the map | Python reads the item metadata and item data over HTTPS. | Access level and saved layers |

### What reaches the chat

The following lines from the script capture the result of a mounted tool. The final dash tells the tool to read JSON from standard input.

```python
command = ["docker", "exec", "-i", "mcpfs-map", f"/mnt/arcctl/tools/{name}", "-"]
result = subprocess.run(command, input=json.dumps(fields), capture_output=True, text=True)
```

The polygon contains arrays of coordinates. Python reads these arrays from `result.stdout`. It passes them directly to the area calculation and the map builder. The model needs only the match, area, item URL, and verification status. Printing the full response would put the coordinates into the chat tool output. The mount makes selective output possible because a program controls each file invocation and its output.

The original run cached the address and polygon in a private temporary directory. This allowed the area calculation to resume without another routing request. The published script keeps these values in process memory. It also uses pyproj in place of the original macOS-specific call to the PROJ library. Both calculations gave the same area for the recorded polygon.

## Prepare the host

The procedure below uses the tested arrangement of an Apple Silicon host and a Linux ARM64 Docker container. The host needs Docker, Python 3, and uv. The Docker engine must support `/dev/fuse`. The build needs access to Debian packages and Rust crates.

Place the arcctl checkout beside the mcpfs checkout. The commands use the host binary at `../arcctl/dist/arcctl` and the Linux release archive at `../arcctl/dist/arcctl-linux-arm64.tar.gz`. The portal account needs access to stored geocoding, service-area routing, and item creation. [arcctl source and setup](https://github.com/EsriPS/arcctl)

Run the commands from the mcpfs repository root. Use the same shell for the preparation and mount commands.

1. Start the portal login with the registered OAuth client ID for your installation.

   ```sh
   ../arcctl/dist/arcctl login --portal https://your-org.maps.arcgis.com --client-id "$ARCGIS_CLIENT_ID"
   ```

2. Complete sign-in in the browser.

3. Check the saved session.

   ```sh
   ../arcctl/dist/arcctl login --status
   ```

   The status must show the expected portal and a valid session. This example expects the default configuration file at `~/.arcctl/config.json`. The container reads the `~/.arcctl` folder through a read-only bind mount. arcctl saves a refreshed session by replacing the file, so mount the folder, not the file: a mount of the single file keeps showing the old copy. Remove any other files from that folder that you do not want the container to read, such as an old `config.json.corrupt`. The host script reads the same file for portal REST requests and stops if the session has expired. The session token lasts about 30 minutes. Run `arcctl auth status` on the host to refresh it.

4. Create a temporary build directory.

   ```sh
   stage=$(mktemp -d)
   ```

5. Copy the committed mcpfs source into the build directory.

   ```sh
   git archive HEAD | tar -xf - -C "$stage"
   ```

6. Extract the Linux arcctl binary into the build directory.

   ```sh
   tar -xzf ../arcctl/dist/arcctl-linux-arm64.tar.gz -C "$stage" arcctl
   ```

## Start the mount

1. Start the Linux container.

   ```sh
   docker run -d --rm --name mcpfs-map --platform linux/arm64 \
     --device /dev/fuse --cap-add SYS_ADMIN --security-opt apparmor=unconfined \
     -v "$stage:/src:ro" -v "$HOME/.arcctl:/run/arcconf:ro" \
     -e CARGO_TARGET_DIR=/tmp/target -e ARCGIS_PORTAL_URL=https://your-org.maps.arcgis.com \
     -w /src rust:1-bookworm bash -ec '
       apt-get update -qq
       apt-get install -y -qq fuse3
       cargo build --locked --release -p mcpfs-fusefs
       mkdir -p /mnt/arcctl
       exec /tmp/target/release/mcpfs-fusefs mount stdio:// /mnt/arcctl \
         -- /src/arcctl --config-dir /run/arcconf serve --transport stdio
     '
   ```

   Docker grants the container the FUSE device and mount capability. The final command creates the filesystem at `/mnt/arcctl` inside the container.

2. Check that the routing tool is ready.

   ```sh
   docker exec mcpfs-map ls /mnt/arcctl/tools/service_areas
   ```

   The first build takes time. If the file is missing, inspect the build with `docker logs mcpfs-map`. Repeat the check after the mount starts.

## Run the analysis

1. Run the script on the host.

   ```sh
   uv run --with pyproj python examples/arcctl-drive-time/run.py "380 New York Street" Redlands CA 92373
   ```

   The arguments are the street address, city, region, and postal code. To run a batch, run the script one time for each address. Each run prints one result row.

   Each successful run creates a new portal item. Geocoding and routing can consume ArcGIS credits. The script prints the item URL as soon as the portal returns the item ID.

2. Open the printed URL in ArcGIS Map Viewer.

3. Check that the address marker appears inside the shaded polygon.

The script requests one break of five minutes with the **Driving Time** travel mode. It passes longitude first and latitude second. It supplies no departure time. The result describes reachability along the road network. A geodesic area calculation measures the returned boundary on the WGS 84 ellipsoid. The script sums signed ring areas so that holes subtract from the total. It converts square meters to square kilometers after the sum.

The map stores both geometries in feature collections inside the Web Map item. It uses the polygon bounds as its initial extent. The script reads the saved item data and checks both layers. It also checks that the item is private.

## Stop the mount

1. Unmount the filesystem.

   ```sh
   docker exec mcpfs-map fusermount3 -u /mnt/arcctl
   ```

2. If the container still runs, stop it.

   ```sh
   docker stop mcpfs-map
   ```

Docker removes the container when it exits. The portal retains the Web Map item.

## Diagnose a failed run

| Symptom | Check or action |
| --- | --- |
| The portal returns error 498 or `Invalid Token`. | Check the portal and expiry with `arcctl login --status`. Run `arcctl auth status` to refresh the session, or renew the user login if the refresh token has also expired. The container sees the new file through its folder mount. If mounted tools still fail, restart the container. |
| A mounted tool fails. | Check the daemon log with `docker logs mcpfs-map`. The script suppresses raw tool output. |
| The script rejects the polygon. | Check the service-area output for one five-minute feature and spatial reference 4326 before measuring it. |
| Verification fails after the script prints a URL. | Inspect that item in Map Viewer before another run. A retry can create a second item. |
