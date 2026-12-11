import json
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from line import ship_time_work
from line.ship_time import RECORD_NAME
from line.ship_time_row import NUMBER_NAMES

BEFORE = {"week": "2026-W43", "median_minutes": 84}
LAST = {"week": "2026-W44", "median_minutes": 144}
FOLDER = Path("C:/made/up/workspace")


def state_with_weeks(place):
    (place / RECORD_NAME).write_text(json.dumps({"weeks": {row["week"]: row for row in (BEFORE, LAST)},
                                                 "taken_back": []}), encoding="utf-8")
    return place


def test_a_click_is_read_off_the_link_the_page_drew():
    assert ship_time_work.asked_for("https://line-work.invalid/median_minutes/2026-W44") == ("median_minutes",
                                                                                           "2026-W44")


def test_any_other_link_is_no_click():
    assert ship_time_work.asked_for("file:///made/up/line.html") is None
    assert ship_time_work.asked_for("https://line-work.invalid/not_a_number/2026-W44") is None
    assert ship_time_work.asked_for("https://line-work.invalid/median_minutes") is None


def test_the_click_opens_a_new_claude_desktop_session_in_the_folder_with_its_brief_typed_in(tmp_path):
    link = ship_time_work.new_session_link(state_with_weeks(tmp_path), "median_minutes", "2026-W44", FOLDER)

    parts = urlsplit(link)
    asked = parse_qs(parts.query)
    assert f"{parts.scheme}://{parts.netloc}{parts.path}" == "claude://code/new"
    assert asked["folder"] == [str(FOLDER)]
    assert "was 144 min, worse than the 84 min of the week before" in asked["q"][0]
    assert ship_time_work.WHERE_THE_TIME_GOES in asked["q"][0]


def test_the_brief_names_the_number_with_the_words_line_shows_for_it():
    brief = ship_time_work.session_brief("to_production_slowest_tenth_minutes", "2026-W44", 420, 60)

    assert f'"{NUMBER_NAMES["to_production_slowest_tenth_minutes"]}" was 420 min' in brief


def test_the_brief_says_how_the_number_compares_as_the_record_stands_when_clicked():
    assert "was 60 min, better than the 84 min of the week before" in ship_time_work.session_brief(
        "median_minutes", "2026-W44", 60, 84)
    assert "was 84 min, the same as the week before" in ship_time_work.session_brief(
        "median_minutes", "2026-W44", 84, 84)
    assert "was 84 min, with no earlier week to compare" in ship_time_work.session_brief(
        "median_minutes", "2026-W44", 84, None)


def test_a_week_with_nothing_before_it_opens_nothing(tmp_path):
    assert ship_time_work.new_session_link(state_with_weeks(tmp_path), "median_minutes", "2026-W43", FOLDER) is None


def test_no_record_opens_nothing(tmp_path):
    assert ship_time_work.new_session_link(tmp_path, "median_minutes", "2026-W44", FOLDER) is None


def test_each_number_s_brief_says_what_to_find():
    assert ship_time_work.WHAT_GOT_THROUGH in ship_time_work.session_brief("bug_reports", "2026-W44", 9, 3)


def test_the_wait_to_production_s_brief_sends_the_session_to_the_main_verifier():
    assert ship_time_work.asked_for("https://line-work.invalid/to_production_slowest_tenth_minutes/2026-W44")
    assert ship_time_work.WHERE_PRODUCTION_WAITED in ship_time_work.session_brief(
        "to_production_median_minutes", "2026-W44", 420, 60)


def test_every_brief_asks_for_the_changes_that_bring_the_number_down_not_only_the_number():
    for number in NUMBER_NAMES:
        brief = ship_time_work.session_brief(number, "2026-W44", 9, 3)

        assert ship_time_work.BRING_IT_DOWN in brief
        assert ship_time_work.WHAT_THE_REPORT_SAYS in brief
