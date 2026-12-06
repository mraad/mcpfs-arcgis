# Social posts: A Five-Minute Drive Through an MCP Filesystem

Blog post: https://thunderheadxpler.blogspot.com/2026/12/a-five-minute-drive-through-mcp.html

## LinkedIn

How far can you drive in five minutes from the Esri campus in Redlands? About 9.06 km².

I got that number from a shell. mcpfs mounts MCP servers as a Linux filesystem, so each arcctl tool becomes an executable file. A Python script geocoded the address, solved a five-minute drive time, measured the polygon, and saved a private web map. Then it read the map back to check both layers.

The part I like: the polygon never entered the chat. The script captured the tool output, used every coordinate, and printed one line. The mount did not keep the geometry out of the model's context. The script did, by choosing what to print.

I also mounted a second MCP server next to arcctl and piped the drive-time polygon from one server's tool into the other's. The two area measurements agree within 0.03%.

The full walkthrough has the steps, a three-address batch, and what I learned:
https://thunderheadxpler.blogspot.com/2026/12/a-five-minute-drive-through-mcp.html

#ArcGIS #MCP #Python #GIS

## X

MCP tools as files: I mounted arcctl with mcpfs, ran a 5-minute drive time from the Esri Redlands campus (9.06 km²), and saved a web map from a Python script. The polygon never entered the chat.

https://thunderheadxpler.blogspot.com/2026/12/a-five-minute-drive-through-mcp.html

#ArcGIS #MCP
