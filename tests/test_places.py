"""Run from the project folder with: python -m pytest"""
import glob
import os

from places import AREAS, PHOTO_FOLDER, load_photos, load_places

PLACES = load_places()


def test_every_place_has_a_known_area_and_a_unique_name():
    names = [place["name"] for place in PLACES]
    assert len(names) == len(set(names))
    assert {place["area"] for place in PLACES} == set(AREAS)


def test_map_positions_are_in_bhaktapur_district():
    for place in PLACES:
        if place["position"]:
            latitude, longitude = place["position"]
            assert 27.60 < latitude < 27.76 and 85.34 < longitude < 85.56, place["name"]


def test_every_file_has_sources_and_a_check_date():
    for path in glob.glob("data/*.txt"):
        text = open(path, encoding="utf-8").read()
        assert "https://" in text.split("Sources:")[1], path
        assert "Last checked: 20" in text, path


def test_every_place_has_a_short_description():
    for place in PLACES:
        assert 20 < len(place["about"]) < 200, place["name"]


def test_every_photo_has_a_file_and_full_credits():
    photos = load_photos()
    assert "header" in photos
    for name, photo in photos.items():
        assert os.path.exists(f"{PHOTO_FOLDER}/{photo['file']}"), name
        assert name == "header" or os.path.exists(f"data/{name}.txt"), name
        assert photo["author"] and photo["license"], name
        assert photo["license_url"].startswith("https://"), name
        assert photo["source"].startswith("https://"), name
