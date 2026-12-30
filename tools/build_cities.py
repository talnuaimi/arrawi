"""Build arrawi/charts/cities.json, the list of the world's larger cities that a map finds by name.

Source: Natural Earth, "Populated Places" at 1:10m (public domain, naturalearthdata.com), as GeoJSON:
https://github.com/nvkelso/natural-earth-vector/blob/master/geojson/ne_10m_populated_places.geojson

    python tools/build_cities.py ne_10m_populated_places.geojson

Kept for each city: its name and its Arabic name, the three-letter code of its country as in world.json, its longitude and
latitude, how many people live there (to tell the larger of two cities with one name), and the other names it goes by.
Research stations are left out.

The source has mistakes, and a wrong name puts a dot in the wrong place, so a name is kept only when it can be trusted:
 - the source's own NAME always is; its translations come from another database, which sometimes points at another place
   (Oujda is "Taza" there). WRONG lists the cities where that was seen, read one by one;
 - a second name that is also the name of a country or a province is dropped ("Texas", "Guanajuato" for Celaya);
 - the names of a whole urban area (LS_NAME, MEGANAME) are not used.
Cities the source does not have, and other names people use, go in words.yaml.
"""
import json
import os
import re
import sys
import unicodedata

CHARTS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "arrawi", "charts")


def plain(name):
    text = "".join(letter for letter in unicodedata.normalize("NFKD", str(name)).lower() if not unicodedata.combining(letter))
    return re.sub(r"[^\w]", "", text)



# The cities whose translations in the source belong to another place. False: the Arabic name is wrong as well.
WRONG = {"Tampico": True, "El Mansura": False, "Cuttack": True, "Oujda": True, "Hail": True, "Celaya": True, "Mazatlán": True, "Al Amarah": True,
         "Hangu": True, "Ninde": True, "Colón": True, "Mbanza-Ngungu": True, "Bose": False, "Coquimbo": True, "Tacuarembó": True, "Zyryanovsk": True,
         "Vallenar": True, "Kuta": False, "Dongola": False, "Aybak": False, "Aldama": True, "Ingeniero Guillermo N. Juarez": True, "Quissico": True}
LANGUAGES = ("NAME_DE", "NAME_ES", "NAME_FR", "NAME_IT", "NAME_NL", "NAME_PL", "NAME_PT", "NAME_TR")       # Roma, München, Sevilla
LARGE = 200_000                                              # their names in these languages are kept for cities of this many people


def main(path):
    with open(os.path.join(CHARTS, "world.json"), encoding="utf-8") as file:
        countries = [feature["properties"] for feature in json.load(file)["features"]]
    codes = {country["id"] for country in countries}
    by_name = {name: country["id"] for country in countries for name in country["names"]}
    with open(path, encoding="utf-8") as file:
        places = [feature["properties"] for feature in json.load(file)["features"]]
    regions = {plain(name) for name in by_name} | {plain(place["ADM1NAME"]) for place in places if place.get("ADM1NAME")}
    cities, kept = [], {}
    for place in sorted(places, key=lambda place: -place["POP_MAX"]):
        if "station" in place["FEATURECLA"].lower():
            continue
        own, trusted = place["NAME"].strip(), WRONG.get(place["NAME"])
        code = place["ADM0_A3"] if place["ADM0_A3"] in codes else by_name.get(place["ADM0NAME"], place["ADM0_A3"])
        english = (place.get("NAME_EN") or own).strip() if trusted is None else own
        arabic = (place.get("NAME_AR") or "").strip() if trusted is not False else ""
        found = [own, place.get("NAMEASCII")]
        for field in ("NAMEPAR", "NAMEALT"):
            found += [name for name in re.split(r"[|,()]", str(place.get(field) or "")) if not re.search(r"formerly|\d", name, re.I)]
        if trusted is None and place["POP_MAX"] >= LARGE:
            found += [place.get(field) for field in LANGUAGES]
        others = []
        for name in found:
            name = str(name or "").strip()
            alike = {plain(own), plain(english)}
            if len(name) < 3 or plain(name) in {plain(english), *map(plain, others)} or plain(name) in regions and plain(name) not in alike:
                continue
            others.append(name)
        spot = (code, plain(own))
        if any(abs(place["LONGITUDE"] - lon) < 1 and abs(place["LATITUDE"] - lat) < 1 for lon, lat in kept.get(spot, ())):
            continue                                         # the same city a second time
        kept.setdefault(spot, []).append((place["LONGITUDE"], place["LATITUDE"]))
        cities.append([english, arabic, code, round(place["LONGITUDE"], 2), round(place["LATITUDE"], 2), max(0, int(place["POP_MAX"])), others])
    cities.sort(key=lambda city: (-city[5], city[2], city[0]))
    out = os.path.join(CHARTS, "cities.json")
    with open(out, "w", encoding="utf-8") as file:
        file.write('{"source": "Natural Earth, Populated Places, 1:10m (public domain)",\n"cities": [\n')
        file.write(",\n".join(json.dumps(city, ensure_ascii=False, separators=(",", ":")) for city in cities) + "\n]}\n")
    print(len(cities), "cities,", os.path.getsize(out) // 1024, "KB")


if __name__ == "__main__":
    main(sys.argv[1])
