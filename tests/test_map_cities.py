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
    every, exact, _ = cities()
    assert len(every) > 7000 and all(-180 <= c.lon <= 180 and -90 <= c.lat <= 90 and c.name for c in every)
    assert sum(bool(c.name_ar) for c in every) == len(every)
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
    assert dots(chart) == {90: (55.28, 25.23), 40: (55.41, 25.37)} and names(chart) == ["Dubai", "Sharjah"]
    assert (chart.plan.x, chart.plan.y, chart.plan.value) == (None, "city", "sales")
    assert "Not on the map (1): Deira." in chart.notes


def test_a_column_is_known_by_its_names_when_its_own_name_says_nothing():
    chart = draw(CITIES.rename(columns={"city": "branch"}), "map")
    assert chart.plan.y == "branch" and len(dots(chart)) == 2
    countries = draw(pd.DataFrame({"market": ["Oman", "Qatar"], "n": [1, 2]}), "map")
    assert countries.plan.y == "market" and "properties" in json.dumps(countries.specification["layer"][0]["data"]["values"][0])
    with pytest.raises(ChartProblem, match="a column of cities"):
        draw(pd.DataFrame({"team": ["Red", "Blue"], "n": [1, 2]}), "map")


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
