"""Create one private ArcGIS Web Map using an active mcpfs mount."""

import json
import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote, urlencode, urlsplit
from urllib.request import Request, urlopen

from pyproj import Geod

PORTAL = os.environ.get("ARCGIS_PORTAL_URL", "https://your-org.maps.arcgis.com").rstrip("/")
WGS84 = {"wkid": 4326}


def portal_request(path, token, **fields):
    body = urlencode({"f": "json", "token": token, **fields}).encode()
    request = Request(f"{PORTAL}/sharing/rest/{path}", data=body)
    with urlopen(request, timeout=75) as response:
        result = json.load(response)
    if "error" in result:
        raise RuntimeError(result["error"]["message"])
    return result


def mounted_tool(name, **fields):
    command = ["docker", "exec", "-i", "mcpfs-map", f"/mnt/arcctl/tools/{name}", "-"]
    result = subprocess.run(command, input=json.dumps(fields), capture_output=True, text=True)
    if result.returncode:
        raise RuntimeError(f"{name} failed with exit status {result.returncode}")
    return json.loads(result.stdout)["data"]


def service_url(helper):
    url = helper["url"]
    parts = urlsplit(url)
    if parts.scheme != "https" or not (parts.hostname or "").endswith(".arcgis.com"):
        raise ValueError("Expected an HTTPS ArcGIS Online service URL")
    return url


def area_km2(rings):
    ellipsoid = Geod(ellps="WGS84")
    total = 0.0
    for ring in rings:
        longitude, latitude = zip(*(vertex[:2] for vertex in ring))
        signed_area, _ = ellipsoid.polygon_area_perimeter(longitude, latitude)
        total += signed_area
    return abs(total) / 1_000_000


def layer(kind, title, geometry, symbol):
    geometry_type = f"esriGeometry{kind}"
    definition = {
        "name": title, "geometryType": geometry_type, "objectIdField": "OID",
        "fields": [{"name": "OID", "alias": "OID", "type": "esriFieldTypeOID"}],
        "drawingInfo": {"renderer": {"type": "simple", "symbol": symbol}},
    }
    features = {
        "geometryType": geometry_type, "spatialReference": WGS84,
        "features": [{"attributes": {"OID": 1}, "geometry": geometry}],
    }
    return {
        "id": kind, "title": title, "visibility": True, "opacity": 0.8,
        "layerType": "ArcGISFeatureLayer",
        "featureCollection": {"layers": [{"layerDefinition": definition, "featureSet": features}]},
    }


def web_map(address, point, polygon, area):
    vertices = [vertex for ring in polygon["rings"] for vertex in ring]
    xs, ys = zip(*(vertex[:2] for vertex in vertices))
    extent = dict(xmin=min(xs), ymin=min(ys), xmax=max(xs), ymax=max(ys), spatialReference=WGS84)
    outline = {"type": "esriSLS", "style": "esriSLSSolid", "color": [20, 75, 125, 255], "width": 2}
    fill = {"type": "esriSFS", "style": "esriSFSSolid", "color": [70, 160, 220, 95], "outline": outline}
    marker = {"type": "esriSMS", "style": "esriSMSCircle", "size": 10, "color": [200, 65, 35, 255], "outline": outline}
    return {
        "version": "2.30", "authoringApp": "mcpfs", "spatialReference": {"wkid": 102100},
        "initialState": {"viewpoint": {"targetGeometry": extent}},
        "baseMap": {"title": "World Topographic Map", "baseMapLayers": [{
            "id": "topo", "layerType": "ArcGISTiledMapServiceLayer",
            "url": "https://services.arcgisonline.com/ArcGIS/rest/services/World_Topo_Map/MapServer",
        }]},
        "operationalLayers": [
            layer("Polygon", f"5-minute drive time ({area:.2f} km²)", polygon, fill),
            layer("Point", address, point, marker),
        ],
    }, extent


def main(address, city, region, postal):
    config = json.loads(Path("~/.arcctl/config.json").expanduser().read_text())
    session = config["session"]
    if session["portal"].rstrip("/") != PORTAL:
        raise ValueError("Log in to the portal named in this example")
    if datetime.fromisoformat(session["expires_at"]) <= datetime.now(timezone.utc):
        sys.exit("The ArcGIS session expired. Run `arcctl auth status` to refresh it, then rerun.")
    token = session["token"]
    helpers = portal_request("portals/self", token)["helperServices"]
    record = dict(Address=address, City=city, Region=region, Postal=postal)
    geocoded = mounted_tool("bulk_geocode", addresses=json.dumps([record]), for_storage=True,
                            url=service_url(helpers["geocode"][0]))
    candidate, = geocoded["locations"]
    if candidate["score"] < 95 or candidate["address"].split()[0] != address.split()[0] or postal not in candidate["address"]:
        raise ValueError("Address match failed the example's acceptance check")
    point = candidate["location"]
    result = mounted_tool("service_areas", facilities=f"{point['x']},{point['y']}",
                          breaks="5", travel_mode="Driving Time", url=service_url(helpers["serviceArea"]))
    polygons = result["saPolygons"]
    feature, = polygons["features"]
    polygon = feature["geometry"]
    sr = polygons.get("spatialReference") or polygon["spatialReference"]
    if sr["wkid"] != 4326 or feature["attributes"]["ToBreak"] != 5:
        raise ValueError("Expected a five-minute polygon in WGS 84 coordinates")
    area = area_km2(polygon["rings"])
    document, extent = web_map(address, point, polygon, area)
    owner = portal_request("community/self", token)["username"]
    saved = portal_request(
        f"content/users/{quote(owner, safe='')}/addItem", token, type="Web Map", title=f"{address} — 5-minute drive time",
        text=json.dumps(document), tags=f"drive time,{city}",
        extent=",".join(str(extent[key]) for key in ("xmin", "ymin", "xmax", "ymax")),
        snippet=f"Five-minute driving area, {area:.2f} square kilometers.",
    )
    item = saved["id"]
    print(f"{PORTAL}/apps/mapviewer/index.html?webmap={item}", flush=True)
    metadata = portal_request(f"content/items/{item}", token)
    data = portal_request(f"content/items/{item}/data", token)
    if metadata["access"] != "private" or data["operationalLayers"] != document["operationalLayers"]:
        raise RuntimeError(f"Inspect the saved item {item}. Verification failed.")
    print(f"{candidate['address']} | score {candidate['score']} | {area:.2f} km² | {area / 2.589988:.2f} mi²")


if __name__ == "__main__":
    if len(sys.argv) != 5:
        sys.exit("usage: run.py ADDRESS CITY REGION POSTAL")
    main(*sys.argv[1:])
