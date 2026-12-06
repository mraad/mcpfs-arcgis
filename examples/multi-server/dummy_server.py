"""A dummy stdio MCP server to mount beside arcctl in a multi-server mcpfs test.

Tools:
  portal_info   Same name as an arcctl tool, to test collision prefixes in the merged tools/ view.
  polygon_area  Takes polygon rings (for example from arcctl service_areas) to test a cross-server pipe.
  slow_echo     Waits a number of seconds before it replies, to test the mcpfs tool-call deadline.

Standard library only. Run: python3 dummy_server.py
"""

import json
import math
import sys
import time

CACHE = {"resultType": "complete", "ttlMs": 0, "cacheScope": "private"}
CAPS = {"tools": {}}
EARTH_RADIUS_M = 6_371_008.8  # mean radius; spherical, so expect a small difference from pyproj's WGS 84 result

TOOLS = [
    {
        "name": "portal_info",
        "description": "Dummy server identity. Shares its name, and its one optional field, with an arcctl tool.",
        "inputSchema": {"type": "object", "properties": {"token": {"type": "string", "description": "Ignored."}}},
    },
    {
        "name": "polygon_area",
        "description": "Spherical area in km² of polygon rings given as [[lon, lat], ...] arrays.",
        "inputSchema": {
            "type": "object",
            "properties": {"rings": {"type": "array", "items": {"type": "array"}}},
            "required": ["rings"],
        },
    },
    {
        "name": "slow_echo",
        "description": "Wait the given number of seconds, then return the text.",
        "inputSchema": {
            "type": "object",
            "properties": {"seconds": {"type": "number"}, "text": {"type": "string"}},
            "required": ["seconds"],
        },
    },
]


def ring_area_m2(ring):
    """Signed spherical area of one ring (Chamberlain and Duquette, 2007)."""
    total = 0.0
    for (lon1, lat1), (lon2, lat2) in zip(ring, ring[1:] + ring[:1]):
        total += math.radians(lon2 - lon1) * (2 + math.sin(math.radians(lat1)) + math.sin(math.radians(lat2)))
    return total * EARTH_RADIUS_M**2 / 2


def call(name, args):
    if name == "portal_info":
        return {"server": "dummy"}
    if name == "polygon_area":
        rings = [[vertex[:2] for vertex in ring] for ring in args["rings"]]
        return {"area_km2": abs(sum(map(ring_area_m2, rings))) / 1_000_000, "rings": len(rings)}
    if name == "slow_echo":
        time.sleep(float(args["seconds"]))
        return {"text": args.get("text", ""), "waited_s": args["seconds"]}
    raise KeyError(f"unknown tool {name}")


def dispatch(method, params):
    if method == "server/discover":
        return {**CACHE, "supportedVersions": ["2026-07-28"], "capabilities": CAPS}
    if method == "initialize":
        return {"protocolVersion": "2025-11-25", "capabilities": CAPS, "serverInfo": {"name": "dummy", "version": "1"}}
    if method == "tools/list":
        return {**CACHE, "tools": TOOLS}
    if method == "tools/call":
        try:
            data = call(params["name"], params.get("arguments") or {})
        except (KeyError, TypeError, ValueError) as exc:
            return {"resultType": "complete", "isError": True, "content": [{"type": "text", "text": str(exc)}]}
        return {"resultType": "complete", "structuredContent": data, "content": [{"type": "text", "text": json.dumps(data)}]}
    if method == "ping":
        return {}
    raise KeyError(method)


def main():
    for line in sys.stdin:
        request = json.loads(line)
        if "id" not in request:  # notification
            continue
        reply = {"jsonrpc": "2.0", "id": request["id"]}
        try:
            reply["result"] = dispatch(request["method"], request.get("params") or {})
        except KeyError as exc:
            reply["error"] = {"code": -32601, "message": f"method not found: {exc}"}
        print(json.dumps(reply), flush=True)


if __name__ == "__main__":
    main()
