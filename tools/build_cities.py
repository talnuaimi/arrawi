"""Build arrawi/charts/cities.json, the list of the world's larger cities that a map finds by name.

Source: Natural Earth, "Populated Places" at 1:10m (public domain, naturalearthdata.com), as GeoJSON:
https://github.com/nvkelso/natural-earth-vector/blob/master/geojson/ne_10m_populated_places.geojson

    python tools/build_cities.py ne_10m_populated_places.geojson

Kept for each city: its English and Arabic names, the three-letter code of its country as in world.json, its longitude and
latitude, how many people live there (to tell the larger of two cities with one name), and every other name the source
gives it. Research stations are left out. Nothing is added by hand here: cities the source does not have, and other names
people use, go in words.yaml.
"""
import json
import os
import re
import sys

CHARTS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "arrawi", "charts")


def others(place, taken):
    found = []
    for field in ("NAME_EN", "NAME", "NAMEASCII", "NAMEPAR", "NAMEALT", "LS_NAME", "MEGANAME"):
        for name in re.split(r"[|,()]", str(place.get(field) or "")):
            name = name.strip()
            if len(name) > 1 and name not in taken and name not in found:
                found.append(name)
    return found


def main(path):
    with open(os.path.join(CHARTS, "world.json"), encoding="utf-8") as file:
        countries = [feature["properties"] for feature in json.load(file)["features"]]
    codes = {country["id"] for country in countries}
    by_name = {name: country["id"] for country in countries for name in country["names"]}
    with open(path, encoding="utf-8") as file:
        places = [feature["properties"] for feature in json.load(file)["features"]]
    cities = []
    for place in places:
        if "station" in place["FEATURECLA"].lower():
            continue
        code = place["ADM0_A3"] if place["ADM0_A3"] in codes else by_name.get(place["ADM0NAME"], place["ADM0_A3"])
        name, arabic = (place.get("NAME_EN") or place["NAME"]).strip(), (place.get("NAME_AR") or "").strip()
        cities.append([name, arabic, code, round(place["LONGITUDE"], 2), round(place["LATITUDE"], 2), max(0, int(place["POP_MAX"])),
                       others(place, (name, arabic))])
    cities.sort(key=lambda city: (-city[5], city[2], city[0]))
    out = os.path.join(CHARTS, "cities.json")
    with open(out, "w", encoding="utf-8") as file:
        file.write('{"source": "Natural Earth, Populated Places, 1:10m (public domain)",\n"cities": [\n')
        file.write(",\n".join(json.dumps(city, ensure_ascii=False, separators=(",", ":")) for city in cities) + "\n]}\n")
    print(len(cities), "cities,", os.path.getsize(out) // 1024, "KB")


if __name__ == "__main__":
    main(sys.argv[1])
