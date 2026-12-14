from __future__ import annotations

from pathlib import Path

from app_support.work_on_this import new_session_link as claude_desktop_link

from line.scorecard import ASKED_AT, NUMBER_NAMES, NumberThisWeek, shown_value
from line.ship_time import RECORD_NAME, WORK_ON_THIS_OPENING, read_the_record

WHERE_THE_TIME_GOES = (
    "Find where the time after his go-ahead went for that week's deliveries. The usual places are GitHub's checks and "
    "merge queue, integration test runs and the machine's line for them, sessions waiting on a reply from him, and "
    "sessions idle between steps. Session transcripts are under ~/.claude/projects; read timestamps, commands and his "
    "go-ahead lines only, never the contents of his media or prompts.")
WHAT_GOT_THROUGH = ("Find which shipped changes let them through and which check would have caught them before "
                    "shipping, and add that check.")
WHERE_PRODUCTION_WAITED = (
    "Find where that week's Fun Time changes waited between shipping to Fun Time's main and production Fun Time "
    "taking them. Production takes a version only once the main verifier (tests/integration/main_verifier.py in "
    "Fun Time) passes it, so read state/main_verifier.log in Fun Time's production checkout and that checkout's "
    "reflog for when each version was taken, and find what held the verifier up.")
WHAT_TO_FIND = {"median_minutes": WHERE_THE_TIME_GOES, "slowest_tenth_minutes": WHERE_THE_TIME_GOES,
                "bug_reports": WHAT_GOT_THROUGH, "crashes": WHAT_GOT_THROUGH,
                "to_production_median_minutes": WHERE_PRODUCTION_WAITED,
                "to_production_slowest_tenth_minutes": WHERE_PRODUCTION_WAITED}


BRING_IT_DOWN = (
    "The point is to bring this number down, so the work is the changes that would have: make the ones in your power, "
    "and propose the rest to him, each saying what it would have saved or caught that week, against what it costs "
    "for good. A count of the week's numbers alone is not the work.")
WHAT_THE_REPORT_SAYS = (
    "Report to him in one short message: the number against the week before, what caused it, what you changed, "
    "and the changes you propose that need his yes.")


def asked_for(url: str) -> tuple[str, str] | None:
    if not url.startswith(ASKED_AT):
        return None
    number, _, week = url.removeprefix(ASKED_AT).partition("/")
    return (number, week) if number in WHAT_TO_FIND and week else None


def _against_the_week_before(compared: NumberThisWeek) -> str:
    before = shown_value(compared.key, compared.before)
    if compared.got_worse:
        return f"worse than the {before} of the week before"
    if compared.got_better:
        return f"better than the {before} of the week before"
    if compared.value is None or compared.before is None:
        return "with no earlier week to compare"
    return "the same as the week before"


def session_brief(number: str, week: str, value: float | None, before: float | None) -> str:
    compared = NumberThisWeek(number, value, before)
    return "\n".join([
        (f"{WORK_ON_THIS_OPENING} beside a number in Line's Scorecard. The Scorecard "
         "measures the time from his \"ship it\" to the change being delivered, beside the bugs and errors he reports "
         "and the app crashes; he wants both faster delivery and fewer bugs, errors and crashes."),
        "",
        f'For the week {week} "{NUMBER_NAMES[number]}" was {shown_value(number, value)}, '
        f"{_against_the_week_before(compared)}.",
        "",
        WHAT_TO_FIND[number],
        BRING_IT_DOWN,
        ("Fix what is in your power within the laws: a hook, a law, a tool, a script. A change to GitHub settings or "
         "anything outward-facing needs his yes first. Size anything too big to finish in this session with the "
         "delegating-work skill, and propose it to him rather than starting it."),
        "",
        ("Also read Fun Time's main verifier record, state/main_verifier_incidents.jsonl in its production checkout, "
         "for the week. A test it recorded as \"flaky\" a second time goes to him as the running-tests skill says."),
        "",
        f"{WHAT_THE_REPORT_SAYS} Follow every law in ~/.claude/CLAUDE.md and ~/.claude/engineering.md as any session "
        "does.",
    ])


def new_session_link(state: Path, number: str, week: str, folder: Path) -> str | None:
    record = read_the_record(state / RECORD_NAME)
    if record is None:
        return None
    try:
        before, last = [row for row in record.weeks if row["week"] <= week][-2:]
    except ValueError:
        return None
    brief = session_brief(number, week, last.get(number), before.get(number))
    return claude_desktop_link(folder, brief)
