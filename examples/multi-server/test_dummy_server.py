"""Check the dummy server over stdio. Run: uv run --with pyproj python -m unittest examples/multi-server/test_dummy_server.py"""

import json
import subprocess
import sys
import unittest
from pathlib import Path

from pyproj import Geod

SERVER = Path(__file__).with_name("dummy_server.py")
# A rough 3 km box near Redlands, CA, with a hole, in [lon, lat].
OUTER = [[-117.21, 34.04], [-117.18, 34.04], [-117.18, 34.07], [-117.21, 34.07], [-117.21, 34.04]]
HOLE = [[-117.20, 34.05], [-117.20, 34.06], [-117.19, 34.06], [-117.19, 34.05], [-117.20, 34.05]]


def rpc(*requests):
    lines = "".join(json.dumps({"jsonrpc": "2.0", **r}) + "\n" for r in requests)
    out = subprocess.run([sys.executable, str(SERVER)], input=lines, capture_output=True, text=True, check=True)
    return [json.loads(line) for line in out.stdout.splitlines()]


def tool(name, **arguments):
    return {"method": "tools/call", "params": {"name": name, "arguments": arguments}}


class DummyServerTest(unittest.TestCase):
    def test_handshake_and_listing(self):
        init, listing = rpc(
            {"id": 1, "method": "initialize", "params": {}},
            {"method": "notifications/initialized"},
            {"id": 2, "method": "tools/list", "params": {}},
        )
        self.assertEqual(init["result"]["serverInfo"]["name"], "dummy")
        names = [t["name"] for t in listing["result"]["tools"]]
        self.assertEqual(names, ["portal_info", "polygon_area", "slow_echo"])

    def test_polygon_area_matches_pyproj_within_half_percent(self):
        (reply,) = rpc({"id": 1, **tool("polygon_area", rings=[OUTER, HOLE])})
        got = reply["result"]["structuredContent"]["area_km2"]
        geod = Geod(ellps="WGS84")
        expected = abs(sum(geod.polygon_area_perimeter(*zip(*ring))[0] for ring in (OUTER, HOLE))) / 1e6
        self.assertAlmostEqual(got, expected, delta=expected * 0.005)
        self.assertLess(got, abs(geod.polygon_area_perimeter(*zip(*OUTER))[0]) / 1e6)  # hole subtracts

    def test_errors_and_slow_echo(self):
        bad, unknown, slow = rpc(
            {"id": 1, **tool("polygon_area")},
            {"id": 2, "method": "no/such", "params": {}},
            {"id": 3, **tool("slow_echo", seconds=0.1, text="hi")},
        )
        self.assertTrue(bad["result"]["isError"])
        self.assertEqual(unknown["error"]["code"], -32601)
        self.assertEqual(slow["result"]["structuredContent"]["text"], "hi")


if __name__ == "__main__":
    unittest.main()
