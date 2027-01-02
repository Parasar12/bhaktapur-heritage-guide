"""Run from the project folder with: python -m pytest. No API key needed."""
import json
import os
import re

import pytest

from answers import PROBLEMS
from languages import (APP_LANGUAGES, LANGUAGES, MORE_LANGUAGES, app_language_for, is_rtl,
                       load_translation, reply_rule)
from places import AREAS, load_photos, load_places

ENGLISH = load_translation("en")["ui"]


def read(code):
    with open(f"translations/{code}.json", encoding="utf-8") as f:
        return json.load(f)


def test_every_language_has_a_file_and_the_other_way_round():
    assert {name[:-len(".json")] for name in os.listdir("translations")} == set(APP_LANGUAGES)
    assert not set(APP_LANGUAGES) & set(MORE_LANGUAGES)


@pytest.mark.parametrize("code", APP_LANGUAGES)
def test_every_text_is_translated_and_keeps_its_blanks(code):
    ui = read(code)["ui"]
    assert set(ui) == set(ENGLISH)
    for name, text in ui.items():
        assert text.strip(), name
        assert sorted(re.findall(r"{\w*}", text)) == sorted(re.findall(r"{\w*}", ENGLISH[name])), name


@pytest.mark.parametrize("code", [code for code in APP_LANGUAGES if code != "en"])
def test_places_and_areas_are_translated(code):
    translation = read(code)
    assert set(translation["areas"]) == set(AREAS)
    assert set(translation["places"]) == {place["file"] for place in load_places()}
    assert set(translation["photos"]) == {name for name, photo in load_photos().items() if "shows" in photo}
    names = [name for name, about in translation["places"].values()]
    assert len(names) == len(set(names))


def test_the_app_gets_the_translations_and_english_for_the_rest():
    assert load_translation("fr")["places"]["nagarkot"] == read("fr")["places"]["nagarkot"]
    assert load_translation("sv") == read("en")
    assert set(read("en")) == {"ui", "areas", "photos", "places"}


def test_the_app_uses_texts_that_exist():
    source = open("app.py", encoding="utf-8").read()
    used = set(re.findall(r"""\bt\(["'](\w+)["']""", source)) | set(PROBLEMS.values())
    assert used and used <= set(ENGLISH)


def test_the_language_of_the_browser():
    assert app_language_for("fr-CA") == "fr"
    assert app_language_for("zh_TW") == "zh"
    assert app_language_for("sv-SE") is None
    assert app_language_for(None) is None


def test_right_to_left():
    assert is_rtl("1. العربية") and is_rtl("עברית")
    assert not is_rtl("Nyatapola العربية") and not is_rtl("123")


def test_a_tapped_question_is_answered_in_the_chosen_language():
    assert reply_rule("sv", tapped=True) == "Reply in Swedish."
    assert "unless" in reply_rule("sv", tapped=False)
    assert all(own_name and english_name for own_name, english_name in LANGUAGES.values())
