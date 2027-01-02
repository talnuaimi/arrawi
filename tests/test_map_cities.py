"""A map finds cities by their names, in English and Arabic, and says what it did not find and which of two it drew."""
import json

import pandas as pd
import pytest

import arrawi
from arrawi.charts import draw
from arrawi.charts.places import cities, country_of, find_city
from arrawi.charts.plan import ChartProblem
from arrawi.words import WORDS


def where(name, country=None):
    city, _ = find_city(name, country)
    return (city.name, city.country) if city else None


@pytest.mark.parametrize("name,expected", [
    ("Dubai", "Dubai"), ("دبي", "Dubai"), ("DUBAI", "Dubai"), ("أبوظبي", "Abu Dhabi"), ("ابو ظبي", "Abu Dhabi"), ("Al-Ain", "Al Ain"), ("Ajman", "Ajman"),
    ("Ras Al Khaimah", "Ras al-Khaimah"), ("الدوحه", "Doha"), ("Khobar", "Al Khobar"), ("مكة", "Mecca"), ("Kuwait", "Kuwait City"),
    ("Sao Paulo", "São Paulo"), ("Zürich", "Zürich"), ("Washington DC", "Washington"), ("مدينة الشارقة", "Sharjah")])
def test_a_city_is_found_however_it_is_written(name, expected):
    assert where(name)[0] == expected


@pytest.mark.parametrize("name", ["Deira", "", " ", None, 5, "12345", "Al", "City", ","])
def test_what_is_not_a_city_is_not_guessed(name):
    assert find_city(name) == (None, 0)


def test_two_cities_with_one_name():
    assert where("London") == ("London", "GBR") and find_city("London")[1] > 1
    assert where("London, Canada") == where("لندن، كندا") == where("London", "CAN") == ("London", "CAN")
    assert where("Dubai", "FRA") is None


def test_the_list_is_whole():
    every, exact, _, _ = cities()
    assert len(every) > 7000 and all(-180 <= c.lon <= 180 and -90 <= c.lat <= 90 and c.name for c in every)
    assert sum(not c.name_ar for c in every) <= 20                                        # those whose Arabic name in the source is another place's
    from arrawi.charts.places import _exact
    assert all(_exact(name) in exact for name in WORDS["city_other_names"])
    assert all(country_of(entry["country"]) == entry["country"] for entry in WORDS["cities_added"])


CITIES = pd.DataFrame({"city": ["Dubai", "Sharjah", "Deira"], "sales": [90, 40, 7]})


def dots(chart):
    return {row["size"]: (row["lon"], row["lat"]) for row in chart.specification["layer"][1]["data"]["values"]}


def names(chart):
    return [layer["data"]["values"][0]["name"] for layer in chart.specification["layer"][2:]]


def test_a_map_of_cities():
    chart = draw(CITIES, "map")
    assert dots(chart) == {90: (55.28, 25.23), 40: (55.41, 25.37)} and names(chart) == ["Dubai 90", "Sharjah 40"]
    assert (chart.plan.x, chart.plan.y, chart.plan.value) == (None, "city", "sales")
    assert "Not on the map (1): Deira." in chart.notes


@pytest.mark.parametrize("values", [["Sydney", "Austin", "Charlotte"], ["Tucson", "Malibu", "Seville"], ["Oman", "Qatar", "No"]])
def test_a_column_is_a_place_only_when_something_says_so(values):
    frame = pd.DataFrame({"customer": values, "n": [1, 2, 3]})
    with pytest.raises(ChartProblem, match="No column of this result says"):
        draw(frame, "map")
    assert draw(frame, "map", y="customer").plan.value == "n"                            # your word for it is enough
    assert draw(frame, "map", documentation={"customer": {"dataType": "city" if values[0] != "Oman" else "country"}}).plan.y == "customer"


@pytest.mark.parametrize("roles", [{"x": "branch"}, {"x": "branch", "y": "n"}, {"x": "n", "y": "branch"}, {"y": "branch"}])
def test_the_column_of_cities_can_be_named_either_way(roles):
    chart = draw(pd.DataFrame({"branch": ["Dubai", "Doha"], "m": [5, 6], "n": [1, 2]}), "map", **roles)
    assert set(dots(chart)) == ({1, 2} if "n" in roles.values() else {5, 6})


def test_countries_are_shaded_when_the_cities_cannot_be_drawn():
    unknown = pd.DataFrame({"country": ["Oman", "Qatar"], "city": ["Deira", "Karama"], "n": [1, 2]})
    chart = draw(unknown, "map")
    assert chart.plan.y == "country" and draw(unknown, "map", y="country").specification == chart.specification
    assert chart.redraw(chart_type="bar").redraw(chart_type="map").plan.y == "country"


GROWTH = pd.DataFrame({"country": ["Oman", "Qatar", "UAE", "Egypt"], "city": ["Muscat", "Doha", "Dubai", "Cairo"], "growth": [0.0, 5, -4, -0.1],
                       "kind": ["a", "a", "b", "b"], "lon": [58.4, 51.5, 55.3, 31.2], "lat": [23.6, 25.3, 25.2, 30.0]})


@pytest.mark.parametrize("roles", [{}, {"y": "city"}, {"x": "lon", "y": "lat"}])
def test_numbers_below_zero_have_a_size_and_a_colour(roles):
    frame = GROWTH if "x" in roles else GROWTH.drop(columns=["lon", "lat"])
    chart = draw(frame, "map", value="growth", **roles)
    rows = {row["signed"]: row for row in chart.specification["layer"][1]["data"]["values"]}
    below, zero, above = "#0072B2", "#F4F1EC", "#C63131"
    assert chart.plan.y == roles.get("y", "city") and {value: row["fill"] for value, row in rows.items()} == {-4: below, -0.1: below, 0: zero, 5: above}
    assert rows[-4]["area"] / rows[5]["area"] == pytest.approx(4 / 5) and 0 < rows[0]["area"] <= rows[-0.1]["area"] < rows[-4]["area"]      # the area ignores the sign
    assert chart.key == [("Below zero, down to -4.0", below, "circle"), ("Zero", zero, "circle"), ("Above zero, up to 5.0", above, "circle")]
    said = " ".join(chart.notes)
    assert "Dot size: growth, how far it is from zero" in said and "Dot colour: below zero or above" in said and "Countries" not in said


@pytest.mark.parametrize("given", [dict(colours=["teal", "orange", "green", "purple"]), dict(style={"diverging_colours": ["#00AA00"]}), dict(colours=["teal", "white", "orange"])])
def test_zero_is_pale_and_the_two_sides_differ_whatever_the_colours(given):
    from arrawi.charts.colours import luminance
    chart = draw(GROWTH[["city", "growth"]], "map", **given)
    fill = {row["signed"]: row["fill"] for row in chart.specification["layer"][1]["data"]["values"]}
    assert luminance(fill[0]) > 0.8 > luminance(fill[-4]) and fill[-4][:3] != fill[5][:3]
    assert not any("pale on this background" in note for note in chart.notes)


def test_the_lowest_and_highest_are_drawn_when_only_some_dots_are():
    import numpy as np
    some = np.random.default_rng(0)
    frame = pd.DataFrame({"lon": some.uniform(-170, 170, 3000), "lat": some.uniform(-60, 70, 3000), "v": some.uniform(1, 100, 3000)})
    frame.loc[5, "v"] = -9
    chart = draw(frame, "map")
    rows = chart.specification["layer"][1]["data"]["values"]
    assert len(rows) == 1000 and min(row["signed"] for row in rows) == -9 and "-9" in chart.key[0][0]
    frame["v"] = -1
    assert len(draw(frame, "map").specification["layer"][1]["data"]["values"]) == 1000


def test_an_end_that_rounds_to_zero_is_not_a_second_zero():
    chart = draw(pd.DataFrame({"city": ["Dubai", "Doha"], "growth": [-0.3, 40.2]}), "map", decimals=0)
    assert [name for name, *_ in chart.key] == ["Below zero", "Above zero, up to 40"]


def test_every_number_below_zero():
    chart = draw(pd.DataFrame({"city": ["Doha", "Dubai"], "growth": [-2, -5]}), "map")
    assert [name for name, *_ in chart.key] == ["Below zero, down to -5"]


def test_numbers_of_zero_or_more_still_have_sizes():
    chart = draw(GROWTH.assign(growth=[0, 5, 4, 1]).drop(columns=["lon", "lat"]), "map")
    assert "size" in chart.specification["layer"][1]["encoding"] and any("Dot size" in note for note in chart.notes)


def test_colour_cannot_show_a_group_and_a_number_below_zero():
    with pytest.raises(ChartProblem, match="Leave breakdown= out"):
        draw(GROWTH, "map", y="city", value="growth", breakdown="kind")


def test_a_country_column_says_which_city():
    frame = pd.DataFrame({"country": ["Canada", "Egypt"], "city": ["London", "Cairo"], "n": [3, 4]})
    chart = draw(frame, "map")
    assert chart.plan.y == "city" and dots(chart)[3] == (-81.25, 42.97) and not any("More than one" in n for n in chart.notes)
    alone = draw(frame.drop(columns="country"), "map")
    assert dots(alone)[3][0] > -1 and any("the largest is drawn: London (United Kingdom)" in n for n in alone.notes)


@pytest.mark.parametrize("names_twice", [["Dubai", "Dubai"], ["Mecca", "Makkah"]])
def test_one_city_twice_is_refused(names_twice):
    with pytest.raises(ChartProblem, match="one dot for each city"):
        draw(pd.DataFrame({"city": names_twice, "n": [1, 2]}), "map")


def test_no_city_found_says_what_to_do():
    with pytest.raises(ChartProblem, match="Deira, Karama.*longitude and a latitude"):
        draw(pd.DataFrame({"city": ["Deira", "Karama"], "n": [1, 2]}), "map")


def test_longitude_and_latitude_still_win():
    chart = draw(CITIES.assign(longitude=[1.0, 2.0, 3.0], latitude=[4.0, 5.0, 6.0]), "map")
    assert (chart.plan.x, chart.plan.y) == ("longitude", "latitude") and len(dots(chart)) == 3


def test_an_arabic_map_and_a_map_of_one_city():
    chart = draw(pd.DataFrame({"مدينة": ["دبي", "ديرة"], "عدد": [5, 2]}), "map", lang="ar")
    assert any("ليست على الخريطة" in n for n in chart.notes) and len(names(chart)) == 1
    corners = [p[0] for p in draw(CITIES.head(1), "map").specification["projection"]["fit"]["geometry"]["coordinates"]]
    assert max(corners) - min(corners) >= 4                                        # enough around it to know where it is


def test_a_question_asked_for_a_map_of_cities(tmp_path):
    seen = []

    def model(system, message, form, step=None):
        seen.append(system)
        if step == "analyst":
            return {"possible": True, "reason": "", "missing_columns": [], "nearest_columns": [], "outline": ["a"], "sql": "SELECT city, sales FROM t",
                    "task": "cn.rank", "chart": "map"}
        return {"title": "Dubai leads", "subtitle": "Sales by city", "text": "Dubai sold 90.", "unit": "", "highlight": ""}
    card = arrawi.Table(CITIES, name="t").ask("Show the sales by city on a map", model=model)
    assert "a map of cities" in seen[0] and card.chart.plan.chart_type == "map" and len(dots(card.chart)) == 2
    loaded = arrawi.Card.load(card.save(str(tmp_path / "c.json")))
    assert dots(loaded.chart) == dots(card.chart)
    assert card.redraw(chart_type="bar").chart.plan.y == "city"
    assert card.redraw(chart_type="bar").redraw(chart_type="map").chart.code == card.redraw(chart_type="map").chart.code


# ----------------------------------------------------------------------------------------------------------------------
# Which place a name means
@pytest.mark.parametrize("name,country,near", [
    ("بيت لحم", "PSX", (35.2, 31.7)), ("Bethlehem", "PSX", (35.2, 31.7)), ("Roma", "ITA", (12.5, 41.9)), ("Taza", "MAR", (-4.0, 34.2)),
    ("Oujda", "MAR", (-1.9, 34.7)), ("Hail", "SAU", (41.7, 27.5)), ("Dongguan", "CHN", (113.7, 23.0)), ("Guangzhou", "CHN", (113.3, 23.1)),
    ("المنصورة", "EGY", (31.4, 31.0)), ("تونس", "TUN", (10.2, 36.8)), ("City of Dubai", "ARE", (55.3, 25.2)), ("Paris (France)", "FRA", (2.3, 48.9)),
    ("Dubai - UAE", "ARE", (55.3, 25.2)), ("شرم الشيخ", "EGY", (34.3, 27.9)), ("الأحساء", "SAU", (49.6, 25.3)), ("Hong Kong", "HKG", (114.2, 22.3)),
    ("St. Petersburg", "RUS", (30.3, 59.9)), ("Newcastle", "GBR", (-1.6, 55.0)), ("Leon", "MEX", (-101.7, 21.1)), ("Santa Cruz", "BOL", (-63.2, -17.8)),
    ("Gaza", "PSX", (34.4, 31.5)), ("غزة", "PSX", (34.4, 31.5)), ("Wien", "AUT", (16.4, 48.2)), ("Lisboa", "PRT", (-9.1, 38.7)), ("Moskva", "RUS", (37.6, 55.8)),
    ("Lodz", "POL", (19.5, 51.8)), ("Diyarbakir", "TUR", (40.2, 37.9)), ("Istanbul", "TUR", (29.0, 41.0)), ("Vila Velha", "BRA", (-40.3, -20.4)),
    ("Mazatlan", "MEX", (-106.4, 23.2)), ("Nakhodka", "RUS", (132.9, 42.8)), ("Maradi", "NER", (7.1, 13.5)), ("Niamey", "NER", (2.1, 13.5)),
    ("أراك", "IRN", (49.7, 34.1)), ("Saint Louis", "USA", (-90.2, 38.6)), ("الحلة", "IRQ", (44.4, 32.5)), ("Cadiz", "ESP", (-6.2, 36.5)),
    ("Chittagong", "BGD", (91.8, 22.3)), ("Panama City", "PAN", (-79.5, 9.0)), ("Jingmen", "CHN", (112.1, 31.0)), ("Augusta", "USA", (-82.0, 33.5)),
    ("San Luis", "ARG", (-66.4, -33.3)), ("Florencia", "COL", (-75.6, 1.6)), ("Tuxpan", "MEX", (-97.4, 21.0)), ("Sakon Nakhon", "THA", (104.1, 17.2)),
    ("Columbia", "USA", (-81.0, 34.0)), ("Suzhou", "CHN", (120.6, 31.3)), ("Siracusa", "ITA", (15.3, 37.1)), ("München", "DEU", (11.6, 48.1)), ("تطوان", "MAR", (-5.4, 35.6))])
def test_a_name_is_the_place_people_mean(name, country, near):
    city, _ = find_city(name)
    assert city.country == country and abs(city.lon - near[0]) < 0.6 and abs(city.lat - near[1]) < 0.6


@pytest.mark.parametrize("name", ["Texas", "Ohio", "California", "Saudi Arabia", "Oman", "Thi Qar"])
def test_a_state_or_a_country_is_not_a_city(name):
    assert find_city(name)[0] is None


def test_jerusalem_is_found_with_either_country_and_is_one_city():
    for name, country in (("القدس", None), ("القدس، فلسطين", None), ("Jerusalem", "PSX"), ("Jerusalem", "ISR")):
        city, same = find_city(name, country)
        assert (round(city.lon), round(city.lat), same) == (35, 32, 1)


# ----------------------------------------------------------------------------------------------------------------------
# The names on the picture
GULF = pd.DataFrame({"city": ["Dubai", "Sharjah", "Ajman", "Abu Dhabi", "Al Ain", "Fujairah", "Ras Al Khaimah", "Umm Al Quwain", "Khor Fakkan"],
                     "المدينة": ["دبي", "الشارقة", "عجمان", "أبوظبي", "العين", "الفجيرة", "رأس الخيمة", "أم القيوين", "خورفكان"],
                     "n": [90, 60, 40, 80, 20, 10, 15, 5, 3]})


@pytest.mark.parametrize("size", [(1, 1), (2, 1), (2, 2), (3, 2)])
@pytest.mark.parametrize("column,lang", [("city", "en"), ("المدينة", "ar")])
def test_every_city_is_named_or_said_to_have_no_room(size, column, lang):
    chart = draw(GULF[[column, "n"]], "map", size=size, lang=lang)
    named = names(chart)
    said = sum(int(n.split("(")[1].split(")")[0]) for n in chart.notes if "No room" in n or "لا مكان" in n)
    assert len(named) + said == len(GULF) and named                                        # every city is named, or said to be unnamed


def test_the_places_worked_out_for_names_are_where_the_dots_are_drawn():
    """The dots' places in the drawn picture, against the ones the names were placed by."""
    import re
    from arrawi.charts.views import maps
    for frame in (GULF[["city", "n"]], pd.DataFrame({"city": ["London", "Tokyo", "Sydney", "Lima"], "n": [4, 3, 2, 1]}),
                  pd.DataFrame({"city": ["Suva", "Apia", "Auckland"], "n": [3, 2, 1]})):
        seen = {}
        keep = maps._on_picture

        def spy(*given):
            place = keep(*given)
            seen["place"] = place
            return place
        maps._on_picture = spy
        try:
            chart = draw(frame, "map", size=(2, 2))
        finally:
            maps._on_picture = keep
        drawn = [tuple(map(float, m)) for m in re.findall(r'aria-roledescription="circle"[^>]*?transform="translate\(([-\d.]+),([-\d.]+)\)"', chart.svg)] \
            or [tuple(map(float, m)) for m in re.findall(r'transform="translate\(([-\d.]+),([-\d.]+)\)"[^>]*?aria-roledescription="circle"', chart.svg)]
        assert len(drawn) == len(frame)
        for lon, lat in dots(chart).values():                                             # the whole picture is drawn about 1% smaller, evenly
            x, y = seen["place"](lon, lat)
            assert min(abs(x - a) / x + abs(y - b) / y for a, b in drawn) < 0.03


def test_blank_cities_are_counted_and_no_numbers_is_said():
    chart = draw(pd.DataFrame({"city": ["Dubai", "", "  ", None, "Doha"], "n": [1, 2, 3, 4, 5]}), "map")
    assert any(n.startswith("3 rows") for n in chart.notes) and not any("Not on the map" in n for n in chart.notes)
    with pytest.raises(ChartProblem, match="number"):
        draw(pd.DataFrame({"city": ["Dubai", "Doha"], "n": [float("nan")] * 2}), "map", value="n")


def test_a_map_keeps_its_number_on_the_way_to_and_from_other_charts():
    frame = pd.DataFrame({"longitude": [1.0, 2, 3], "latitude": [4.0, 5, 6], "revenue": [7, 8, 9], "sales": [3, 2, 1]})
    chart = draw(frame, "map", value="sales")
    assert chart.redraw(chart_type="bubble").plan.bubble_size == "sales"
    with pytest.raises(ChartProblem, match="value='revenue', value='sales'"):
        draw(frame, "scatter", x="revenue", y="sales").redraw(chart_type="map")
    assert draw(frame, "scatter", x="longitude", y="sales").redraw(chart_type="map").plan.value == "sales"


def test_an_emirate_is_a_city_on_a_map_only_and_after_a_real_city():
    frame = pd.DataFrame({"emirate": ["Abu Dhabi", "Abu Dhabi", "Dubai"], "city": ["Abu Dhabi", "Al Ain", "Dubai"], "n": [1, 2, 3]})
    assert draw(frame, "map").plan.y == "city"
    assert draw(frame.iloc[1:].drop(columns="city"), "map").plan.y == "emirate"
    table = arrawi.Table(pd.DataFrame({"Emirates ID": ["a1", "b2"], "emirate": ["Dubai", "Ajman"], "n": [1, 2]}), name="t")
    assert table.kinds["Emirates ID"][0] == "identifier" and "emirate" not in table.kinds


def test_tables_put_together_keep_every_city():
    parts = pd.concat([pd.DataFrame({"city": ["Dubai"], "n": [5]}), pd.DataFrame({"city": ["Doha"], "n": [3]})])
    assert len(names(draw(parts, "map"))) == 2


@pytest.mark.parametrize("roles", [{"x": "city", "y": "country"}, {"x": "lon", "y": "city"}, {"x": "shop", "y": "city"}])
def test_only_a_number_is_taken_for_the_size(roles):
    frame = pd.DataFrame({"city": ["Dubai", "Doha"], "shop": ["a", "b"], "country": ["UAE", "Qatar"], "lon": [55.3, 51.5], "sales": [5, 3]})
    assert draw(frame, "map", **roles).plan.value == "sales"


def shades(chart):
    return {f["properties"]["id"]: f["properties"] for f in chart.specification["layer"][0]["data"]["values"]}


@pytest.mark.parametrize("lang", ["en", "ar"])
def test_countries_below_zero_have_a_colour_of_their_own(lang):
    frame = pd.DataFrame({"country": ["Saudi Arabia", "Qatar", "Iran", "Oman", "UAE"], "growth": [-15, -1, 0, 3, 12]})
    chart = draw(frame, "map", lang=lang)
    of = shades(chart)
    red = {name: int(of[name]["fill"][1:3], 16) - int(of[name]["fill"][5:7], 16) for name in of}              # more red than blue, or less
    assert red["SAU"] < red["QAT"] < 0 < red["IRN"] < red["OMN"] < red["ARE"]
    assert [name for name, *_ in chart.key] == ["-15", "0", "12"] and [colour for _, colour, _ in chart.key] == [of[c]["fill"] for c in ("SAU", "IRN", "ARE")]
    assert of["IRN"]["line"] != of["SAU"]["line"] == of["IRQ"]["line"] and chart.specification["layer"][0]["data"]["values"][-1]["properties"]["id"] == "IRN"
    assert any("growth" in note for note in chart.notes)


def test_countries_all_below_zero_and_none_below_zero():
    frame = pd.DataFrame({"country": ["Oman", "Qatar"], "growth": [-2, -5]})
    assert [name for name, *_ in draw(frame, "map").key] == ["-5", "-2", "0"]
    chart = draw(frame.assign(growth=[0, 5]), "map")
    assert [name for name, *_ in chart.key] == ["0", "5"] and shades(chart)["OMN"]["line"] == shades(chart)["QAT"]["line"] and not chart.notes
