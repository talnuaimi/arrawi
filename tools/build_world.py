"""Build arrawi/charts/world.json, the plain outline of the world's countries that the map chart draws.

Source: Natural Earth, "Admin 0 - Countries" at 1:50m (public domain, naturalearthdata.com), as GeoJSON:
https://github.com/nvkelso/natural-earth-vector/blob/master/geojson/ne_50m_admin_0_countries.geojson

    python tools/build_world.py ne_50m_admin_0_countries.geojson

Kept for each country: its outline with the small bends taken out (enough for a map the size of a card, and for
a region such as the Gulf), a three-letter code, its English and Arabic names, and every other name the source gives it, so a column of
country names or codes can be matched. Nothing is added by hand here: other names people use go in words.yaml.
"""
import json
import os
import sys

FINE = 0.04                 # degrees: a bend smaller than this is left out of an outline
SMALL = 0.02                # a country smaller than this in both directions is kept as one small square


def simpler(points):
    """The same line with fewer points (Douglas and Peucker's way): a point stays only where the line bends by more than FINE."""
    keep, stack = {0, len(points) - 1}, [(0, len(points) - 1)]
    while stack:
        first, last = stack.pop()
        (x1, y1), (x2, y2) = points[first], points[last]
        length = ((x2 - x1) ** 2 + (y2 - y1) ** 2) ** 0.5
        far, at = 0.0, None
        for i in range(first + 1, last):
            x, y = points[i]
            away = abs((x2 - x1) * (y1 - y) - (x1 - x) * (y2 - y1)) / length if length else ((x - x1) ** 2 + (y - y1) ** 2) ** 0.5
            if away > far:
                far, at = away, i
        if at is not None and far > FINE:
            keep.add(at)
            stack += [(first, at), (at, last)]
    return [points[i] for i in sorted(keep)]


def ring(points, hole=False):
    half = len(points) // 2                                  # a closed ring is simplified as two lines, so it keeps its shape
    out = simpler(points[:half + 1])[:-1] + simpler(points[half:])
    out = [[round(lon, 2), round(lat, 2)] for lon, lat in out]
    if len({tuple(p) for p in out}) < 3:
        return None
    area = sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(out, out[1:] + out[:1]))
    if abs(area) < SMALL * SMALL:                            # squeezed flat, or too small to see
        return None
    return out if (area < 0) != hole else out[::-1]          # outlines run clockwise and holes the other way, as the drawing needs


def main(path):
    source = json.load(open(path, encoding="utf-8"))
    features = []
    for feature in source["features"]:
        p, geometry = feature["properties"], feature["geometry"]
        polygons = geometry["coordinates"] if geometry["type"] == "MultiPolygon" else [geometry["coordinates"]]
        kept = []
        for polygon in polygons:
            outer = ring(polygon[0])
            if outer:
                kept.append([outer] + [r for r in (ring(hole, hole=True) for hole in polygon[1:]) if r])
        if not kept:                                         # too small to see: one small square, so it can be found
            lon, lat = polygons[0][0][0]
            lon, lat = round(lon, 2), round(lat, 2)
            kept = [[[[lon, lat], [lon, lat + SMALL * 2], [lon + SMALL * 2, lat + SMALL * 2], [lon + SMALL * 2, lat], [lon, lat]]]]
        codes = [p.get(k) for k in ("ADM0_A3", "ISO_A3", "ISO_A3_EH", "ISO_A2", "ISO_A2_EH")]
        names = [p.get(k) for k in ("NAME", "NAME_LONG", "NAME_EN", "ADMIN", "FORMAL_EN", "NAME_CIAWF", "BRK_NAME", "NAME_SORT", "ABBREV", "NAME_ALT", "NAME_AR")]
        known = list(dict.fromkeys(str(n) for n in codes + names if n and str(n) != "-99"))
        features.append({"type": "Feature", "id": p["ADM0_A3"],
                         "properties": {"id": p["ADM0_A3"], "name": p["NAME_EN"] or p["NAME"], "name_ar": p.get("NAME_AR") or p["NAME"], "names": known},
                         "geometry": {"type": "MultiPolygon", "coordinates": kept}})
    out = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "arrawi", "charts", "world.json")
    with open(out, "w", encoding="utf-8") as file:
        json.dump({"type": "FeatureCollection", "source": "Natural Earth, Admin 0 countries, 1:50m (public domain)", "features": features},
                  file, ensure_ascii=False, separators=(",", ":"))
    print(len(features), "countries,", os.path.getsize(out) // 1024, "KB")


if __name__ == "__main__":
    main(sys.argv[1])
