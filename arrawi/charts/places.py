"""Finding a city or a country by its name, for the map.

Countries come from arrawi/charts/world.json and cities from arrawi/charts/cities.json, both from Natural Earth (public
domain) and both in English and Arabic. The names people use that the source does not list, and a few cities it does not
have, are in arrawi/words.yaml. Only cities: a district, a street or a post code is not found by name.

Two cities can have one name. The country beside it settles which ("London, Canada", or a column of countries in the
result); without one the larger city is taken, and the map says which one it drew.
"""
import collections
import functools
import json
import os
import re
import unicodedata

from .. import words

HERE = os.path.dirname(__file__)
PLAIN_LETTERS = str.maketrans("ıłøđİŁØĐ", "ilodILOD")          # letters that no accent can be taken off
City = collections.namedtuple("City", "name name_ar country lon lat people")


def plain(name):
    """A name as it is compared: no capitals, accents, dots or "the"; the Arabic alef written one way."""
    text = unicodedata.normalize("NFKD", str(name).translate(PLAIN_LETTERS)).lower()
    text = "".join(letter for letter in text if not unicodedata.combining(letter))
    for letter in "أإآ":
        text = text.replace(letter, "ا")
    text = re.sub(r"[^\w\s]", "", text.replace("&", " and ").replace("-", " "))
    return re.sub(r"\s+", " ", re.sub(r"^(the|ال)\s+", "", text.strip())).strip()


@functools.lru_cache(maxsize=1)
def world():
    """The countries' outlines, and every name and code each one is known by."""
    with open(os.path.join(HERE, "world.json"), encoding="utf-8") as file:
        features = json.load(file)["features"]
    names = {}
    for codes in (True, False):                              # every country's codes first: BH is Bahrain, not a short way to write another
        for feature in features:
            for name in feature["properties"]["names"]:
                if bool(re.fullmatch(r"[A-Z]{2,3}", name)) == codes:
                    names.setdefault(plain(name), feature["id"])
    for code, others in (words.WORDS.get("country_other_names") or {}).items():       # the names people use that the source does not list
        for name in others:
            names[plain(name)] = code
    for feature in features:                                 # a country's own code and main names win over another's other name
        for name in (feature["id"], feature["properties"]["name"], feature["properties"]["name_ar"]):
            names[plain(name)] = feature["id"]
    return features, names


def no_value(name):
    """Whether a cell says that it has no value ("N/A", "unknown"). See no_value_words in arrawi/words.yaml."""
    return re.sub(r"\s*([/.])\s*", r"\1", str(name).strip().lower()) in words.NO_VALUE


def country_of(name):
    """The three-letter code of a country, from its name or code in English or Arabic; None when it is not one. NA alone
    is Namibia's code; written any other way (N/A, n.a., na) it says that there is no value. See countries_of."""
    if not isinstance(name, str) or not name.strip() or ((no_value(name) or plain(name) == "na") and name.strip() != "NA"):
        return None
    return world()[1].get(plain(name))


def countries_of(values):
    """The code of each country in a column, as a list. NA is Namibia only where the other cells are two-letter codes as
    well; in a column of names it says that there is no value."""
    names = [str(value).strip() if isinstance(value, str) else "" for value in values]
    others = {name for name in names if name and not no_value(name)}
    in_codes = sum(bool(re.fullmatch(r"[A-Z]{2,3}", name)) for name in others) * 2 > len(others)
    return [None if name == "NA" and not in_codes else country_of(name) for name in names]


def country_name(code, lang="en"):
    for feature in world()[0]:
        if feature["id"] == code:
            return feature["properties"]["name_ar" if lang == "ar" else "name"]
    return code


def _exact(name):
    return re.sub(r"\bst\b", "saint", plain(name)).replace("ة", "ه").replace("ى", "ي")


def _loose(name, city_word=False):
    """The name without what is often left out or written another way: spaces, "Al" and "El" at its start, محافظة or مدينة
    before it. city_word: without "City" at its end too ("Sharjah City"). Tried only when the name itself is not in the list."""
    listed = words.WORDS.get("city_name_words") or {}
    text = _exact(name)
    before, after = ([_exact(word) for word in listed.get(side) or ()] for side in ("before", "after"))
    while True:
        cut = next((text[len(word) + 1:] for word in before if text.startswith(word + " ")), None)
        if cut is None and city_word:
            cut = next((text[:-len(word) - 1] for word in after if text.endswith(" " + word)), None)
        if not cut:
            return text.replace(" ", "")
        text = cut.strip()


@functools.lru_cache(maxsize=1)
def cities():
    """(every city, {a name as it is compared: its cities}, the same for the looser reading of a name, the same for the
    names of large cities in other European languages)."""
    with open(os.path.join(HERE, "cities.json"), encoding="utf-8") as file:
        listed = json.load(file)["cities"]
    for entry in words.WORDS.get("cities_added") or ():
        listed.append([entry["name"], entry["name_ar"], entry["country"], entry["longitude"], entry["latitude"], entry.get("people", 0),
                       entry.get("names") or [], []])
    every, exact, loose, translated = [], {}, {}, {}

    def add(name, city):
        for index, key in ((exact, _exact(name)), (loose, _loose(name))):
            if key and city not in index.setdefault(key, []):
                index[key].append(city)
    for name, name_ar, country, lon, lat, people, others, abroad in listed:
        city = City(name, name_ar, country, float(lon), float(lat), people)
        every.append(city)
        for known in (name, name_ar, *others):
            add(known, city)
        for known in abroad:
            translated.setdefault(_exact(known), []).append(city)
    for known, others in (words.WORDS.get("city_other_names") or {}).items():
        if _exact(known) not in exact:                       # a name no city has: nothing to add it to
            continue
        city = max(exact[_exact(known)], key=lambda c: c.people)
        for name in others:
            add(name, city)
    return every, exact, loose, translated


def _best(found):
    """(the largest of the cities, how many different cities they are): one city can be listed for two countries."""
    largest = max(found, key=lambda city: city.people)
    return largest, 1 + sum(abs(city.lon - largest.lon) > 1 or abs(city.lat - largest.lat) > 1 for city in found)


def find_city(name, country=None):
    """(the city, how many cities have that name) or (None, 0). country: a three-letter code, when it is known."""
    if not isinstance(name, str) or not name.strip() or (no_value(name) and name.strip() != "Nan"):     # a town in Thailand
        return None, 0
    parts = [part.strip() for part in re.split(r"[,،()]| [-–] ", name) if part.strip()]
    if len(parts) > 1 and country_of(parts[-1]):             # "London, Canada"
        name, country = ", ".join(parts[:-1]), country_of(parts[-1])
    _, exact, loose, translated = cities()
    for index, key in ((exact, _exact(name)), (loose, _loose(name)), (loose, _loose(name, city_word=True)),
                       (translated, _exact(name))):                    # last: Augusta is in Georgia, though Augsburg is Augusta in Italian
        found = [city for city in index.get(key, []) if country is None or city.country == country]
        if found:
            return _best(found)
    return None, 0


def share_found(values):
    """(the share of the names that are cities, the share that are countries), to tell what a column holds."""
    names = [name for name in dict.fromkeys(str(v) for v in values if isinstance(v, str) and v.strip()) if name == "NA" or not no_value(name)][:500]
    if not names:
        return 0.0, 0.0
    return sum(find_city(n)[0] is not None for n in names) / len(names), sum(code is not None for code in countries_of(names)) / len(names)
