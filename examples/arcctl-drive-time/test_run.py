"""Offline checks for run.py. Run: uv run --with pyproj python -m unittest examples/arcctl-drive-time/test_run.py"""

import importlib.util
import unittest
from pathlib import Path

from pyproj import Geod

spec = importlib.util.spec_from_file_location("run", Path(__file__).with_name("run.py"))
assert spec and spec.loader
run = importlib.util.module_from_spec(spec)
spec.loader.exec_module(run)

# Esri rings: outer clockwise, hole counterclockwise, [lon, lat], closed.
OUTER = [[-117.21, 34.04], [-117.21, 34.07], [-117.18, 34.07], [-117.18, 34.04], [-117.21, 34.04]]
HOLE = [[-117.20, 34.05], [-117.19, 34.05], [-117.19, 34.06], [-117.20, 34.06], [-117.20, 34.05]]


def unsigned_km2(ring):
    return abs(Geod(ellps="WGS84").polygon_area_perimeter(*zip(*ring))[0]) / 1e6


class AreaTest(unittest.TestCase):
    def test_hole_subtracts(self):
        self.assertAlmostEqual(run.area_km2([OUTER, HOLE]), unsigned_km2(OUTER) - unsigned_km2(HOLE), places=9)

    def test_winding_does_not_change_a_single_ring(self):
        self.assertAlmostEqual(run.area_km2([OUTER]), run.area_km2([OUTER[::-1]]), places=9)

    def test_known_magnitude(self):
        # A 0.03° box at 34° N is about 2.77 km × 3.33 km.
        self.assertAlmostEqual(run.area_km2([OUTER]), 9.22, delta=0.05)


class WebMapTest(unittest.TestCase):
    def test_layers_and_extent(self):
        point = {"x": -117.195, "y": 34.055}
        document, extent = run.web_map("380 New York Street", point, {"rings": [OUTER, HOLE]}, 1.23)
        polygon, marker = document["operationalLayers"]
        self.assertEqual(polygon["featureCollection"]["layers"][0]["featureSet"]["features"][0]["geometry"]["rings"],
                         [OUTER, HOLE])
        self.assertIn("1.23 km²", polygon["title"])
        self.assertEqual(marker["title"], "380 New York Street")
        self.assertEqual((extent["xmin"], extent["ymin"], extent["xmax"], extent["ymax"]),
                         (-117.21, 34.04, -117.18, 34.07))


if __name__ == "__main__":
    unittest.main()
