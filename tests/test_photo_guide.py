"""Run from the project folder with: python -m pytest"""
import glob

from photo_guide import build_question_prompt, check_report, load_details

DETAILS = load_details()
PLACES = [open(f, encoding="utf-8").readline().strip().replace("Place: ", "").split(" (")[0]
          for f in glob.glob("data/*.txt")]


def report(**changes):
    base = {"place": "Nyatapola Temple", "confidence": "high", "overview": "A tall temple.",
            "history": "Built in 1701-1702.",
            "details": [{"where": "On the steps", "what": "Two stone men.",
                         "detail_id": "nyatapola_wrestlers", "meaning": "Two wrestlers."}]}
    return check_report({**base, **changes}, PLACES, DETAILS)


def test_every_detail_is_sourced_and_belongs_to_a_known_place():
    for detail in DETAILS.values():
        assert detail["source"].startswith("https://")
        assert detail["meaning"] and detail["looks_like"]
        assert set(detail["places"]) <= set(PLACES)


def test_known_place_keeps_history_and_meaning():
    result = report()
    assert result["history"] and result["details"][0]["meaning"] and result["details"][0]["source"]


def test_unknown_place_has_no_history_and_no_place_specific_meaning():
    for place in ("unknown", "Taj Mahal"):
        result = report(place=place)
        assert result["place"] == "unknown"
        assert result["history"] == ""
        assert result["details"][0]["what"] == "Two stone men."
        assert result["details"][0]["meaning"] == ""


def test_unknown_place_keeps_general_meanings():
    detail = {"where": "Above the door", "what": "A carved panel.", "detail_id": "torana", "meaning": "A torana."}
    assert report(place="unknown", details=[detail])["details"][0]["meaning"] == "A torana."


def test_low_confidence_is_only_a_guess():
    result = report(confidence="low")
    assert result["place"] == "unknown"
    assert result["possible_place"] == "Nyatapola Temple"
    assert result["history"] == ""


def test_invented_or_wrong_place_detail_loses_its_meaning():
    for detail_id in ("made_up", "", "golden_gate_taleju"):
        detail = {"where": "", "what": "Something.", "detail_id": detail_id, "meaning": "A story."}
        assert report(details=[detail])["details"][0]["meaning"] == ""


def test_question_about_unknown_place_gets_no_place_information():
    prompt = build_question_prompt("How old is it?", "unknown", "SECRET HISTORY", DETAILS, "Reply in English.")
    assert "SECRET HISTORY" not in prompt
    assert "102,304" not in prompt
