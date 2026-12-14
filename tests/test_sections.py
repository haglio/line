import re
from datetime import UTC, datetime

from line import line_page, sections
from line.scorecard import MEASURING_WORDS, AroundTheChart, scorecard
from line.ship_time import ShipTimeRecord
from line.ship_time_charts import EVERY_WEEK_HEADING, GOT_THROUGH_HEADING, SHIP_TIME_HEADING

NOW = datetime(2026, 11, 4, 12, 0, tzinfo=UTC)
WEEKS = [{"week": "2026-W43", "deliveries": 2, "median_minutes": 84, "slowest_tenth_minutes": 120, "bug_reports": 1,
          "crashes": 0},
         {"week": "2026-W44", "deliveries": 3, "median_minutes": 144, "slowest_tenth_minutes": 200, "bug_reports": 2,
          "crashes": 1}]


def page(record):
    return line_page.render([], [], NOW, around=AroundTheChart(ship_time=record))


def headings(shown):
    return re.findall(r"<summary[^>]*>.*?<h2>(.*?)</h2>", shown)


def test_a_section_opens_and_closes_on_its_heading_and_starts_open():
    shown = sections.collapsible("timeline", "Timeline", "<p>body</p>")

    assert shown.startswith("<details class=section data-section=timeline open><summary>")
    assert "<h2>Timeline</h2>" in shown
    assert shown.endswith("<p>body</p></details>")


def test_every_part_of_the_window_has_a_heading_that_opens_and_closes_it():
    shown = page(ShipTimeRecord(WEEKS, []))

    assert headings(shown) == [f"{sections.NUMBERS_HEADING}, week of Oct 26", sections.TIMELINE_HEADING,
                               SHIP_TIME_HEADING, GOT_THROUGH_HEADING, EVERY_WEEK_HEADING]


def test_a_closed_part_hides_the_key_beside_its_heading():
    assert ".section:not([open]) > summary .legend {{ display:none }}".replace("{{", "{").replace("}}", "}") \
        in sections.SECTION_STYLE.replace("{{", "{").replace("}}", "}")


def test_the_page_remembers_which_parts_were_closed():
    shown = page(ShipTimeRecord(WEEKS, []))

    assert "line-closed-sections" in shown
    assert sections.SECTION_SCRIPT in shown


def test_while_the_weeks_are_measured_the_row_shows_a_moving_bar_beside_its_words():
    shown = scorecard(None, NOW)

    assert MEASURING_WORDS in shown
    assert "class=loading-bar" in shown


def test_a_record_measured_the_old_way_shows_the_bar_while_it_is_measured_again():
    shown = scorecard(ShipTimeRecord(WEEKS, [], measured_the_way_it_is_today=False), NOW)

    assert "class=loading-bar" in shown
    assert "number-value" not in shown
