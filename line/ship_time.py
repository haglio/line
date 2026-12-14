from __future__ import annotations

import argparse
import json
import math
import re
import statistics
import subprocess
import sys
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path

from app_support import haglio_settings, main_verifier_record, siblings
from app_support.file_channel import write_whole

from line import to_production
from line.github import GitHubDidNotAnswer, ask_github

LONGEST_DELIVERY = timedelta(hours=24)
ONE_DELIVERY_SPREAD = timedelta(hours=6)
PULL_REQUESTS_PER_QUERY = 40
GO_AHEAD = re.compile(
    r"\b(ship|land|merge)\s+(it|this|them|that|both|all)\b|^\W*(ok(ay)?\W+|yes\W+|good\W+)*ship\W*$",
    re.IGNORECASE | re.MULTILINE)
PULL_REQUEST = re.compile(r"https://github\.com/haglio/([\w.-]+)/pull/(\d+)")
TITLES_SAY_THE_KIND_SINCE = datetime(2026, 11, 16, tzinfo=UTC)
SOMETHING_BROKE = re.compile(
    r"\b(crash\w*|broke\w*|bug\w*|froze|freez\w*|stuck|h[au]ngs?|errors?|fail\w*|doesn'?t work|does not work"
    r"|not working|isn'?t working|stopped working|won'?t (start|open|play|load))\b", re.IGNORECASE)
A_BUG_OR_AN_ERROR = re.compile(r"^\([^)]*\b(bug|error)\b[^)]*\)")
OPENED_FROM_AN_ERROR_WINDOW = "He pressed Work on this on an error window"
WORK_ON_THIS_OPENING = "He opened this session from the Work on this button"
STARTED_BY_AN_AGENT_OR_A_PROGRAM = re.compile(
    r"\b(agent spawned|spawned this task|this brief|claude agent)\b"
    r"|\(from the session that started this one\)"
    r"|^Fun Time's main verifier started this session"
    r"|^Read [A-Z]:/\S+ .*\bdo what (it|they) says?\b"
    rf"|^{re.escape(WORK_ON_THIS_OPENING)}", re.IGNORECASE)
HARNESS_MESSAGES = ("<command-", "<local-command-", "<task-notification", "<bash-")
SYSTEM_REMINDER = re.compile(r"<system-reminder>.*?</system-reminder>", re.DOTALL)


@dataclass
class Session:
    accepted: list[datetime] = field(default_factory=list)
    opened: set[tuple[str, int]] = field(default_factory=set)
    started: datetime | None = None
    his_own: bool = False
    title: str = ""
    opened_from_an_error_window: bool = False
    says_something_broke: bool = False
    pull_requests_being_opened: set[str] = field(default_factory=set)

    @property
    def reports_a_bug(self) -> bool:
        if not self.his_own or self.started is None:
            return False
        if self.started < TITLES_SAY_THE_KIND_SINCE:
            return self.says_something_broke
        return self.opened_from_an_error_window or bool(A_BUG_OR_AN_ERROR.match(self.title))


def started_by_an_agent_or_a_program(first_words: str) -> bool:
    return bool(STARTED_BY_AN_AGENT_OR_A_PROGRAM.search(first_words.lstrip()))


def _when(record: dict) -> datetime:
    return datetime.fromisoformat(record["timestamp"])


def own_words(text: str) -> str:
    return "\n".join(line for line in text.splitlines() if not line.lstrip().startswith(">"))


def deliveries(accepted: Iterable[datetime], merges: Iterable[datetime]) -> list[tuple[datetime, timedelta]]:
    merges = sorted(merges)
    pending = sorted(accepted)
    found = []
    while pending:
        start = pending[0]
        after = [merge for merge in merges if start < merge <= start + LONGEST_DELIVERY]
        if not after:
            pending = pending[1:]
            continue
        first_merge = after[0]
        start = max(go_ahead for go_ahead in pending if go_ahead < first_merge)
        pending = [go_ahead for go_ahead in pending if go_ahead > first_merge]
        same_delivery_until = min([first_merge + ONE_DELIVERY_SPREAD, *pending[:1]])
        found.append((start, max(merge for merge in after if merge <= same_delivery_until) - start))
    return found


def _week(when: datetime, zone) -> str:
    year, week, _ = when.astimezone(zone).isocalendar()
    return f"{year}-W{week:02d}"


def _slowest_tenth(values: list[float]) -> float:
    ordered = sorted(values)
    return ordered[math.ceil(0.9 * len(ordered)) - 1]


def _in_minutes_by_week(durations: Iterable[tuple[datetime, timedelta]], zone) -> dict[str, list[float]]:
    by_week = defaultdict(list)
    for when, duration in durations:
        by_week[_week(when, zone)].append(duration.total_seconds() / 60)
    return by_week


def _typical_and_slowest(minutes: list[float]) -> tuple[int | None, int | None]:
    return (round(statistics.median(minutes)), round(_slowest_tenth(minutes))) if minutes else (None, None)


def weekly(deliveries: Iterable[tuple[datetime, timedelta]], *, bug_reports: Iterable[datetime],
           crashes: Iterable[datetime], to_production: Iterable[tuple[datetime, timedelta]] = (),
           zone=None) -> list[dict]:
    took = _in_minutes_by_week(deliveries, zone)
    waited = _in_minutes_by_week(to_production, zone)
    reported = Counter(_week(when, zone) for when in bug_reports)
    crashed = Counter(_week(when, zone) for when in crashes)
    rows = []
    for week in sorted(set(took) | set(waited) | set(reported) | set(crashed)):
        minutes, production_minutes = took.get(week, []), waited.get(week, [])
        median, slowest = _typical_and_slowest(minutes)
        production_median, production_slowest = _typical_and_slowest(production_minutes)
        rows.append({"week": week, "deliveries": len(minutes), "median_minutes": median,
                     "slowest_tenth_minutes": slowest, "bug_reports": reported[week], "crashes": crashed[week],
                     "taken_by_production": len(production_minutes),
                     "to_production_median_minutes": production_median,
                     "to_production_slowest_tenth_minutes": production_slowest})
    return rows


def family_crashes(windows_log: str) -> list[datetime]:
    crashes = []
    for event in windows_log.split("Event[")[1:]:
        source = re.search(r"Source: (.+)", event)
        date = re.search(r"Date: (\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d)", event)
        application = re.search(r"Faulting application name: ([^,\r\n]+)", event)
        if not (source and date and application) or source.group(1).rstrip() != "Application Error":
            continue
        name = application.group(1).rstrip()
        if name == "pythonw.exe" or name.startswith("FunTime-"):
            crashes.append(datetime.fromisoformat(date.group(1)).replace(tzinfo=UTC))
    return crashes


def merge_times(pull_requests: Iterable[tuple[str, int]], run=subprocess.run) -> dict[tuple[str, int], datetime]:
    asked = sorted(pull_requests)
    merged = {}
    for start in range(0, len(asked), PULL_REQUESTS_PER_QUERY):
        batch = asked[start:start + PULL_REQUESTS_PER_QUERY]
        fields = " ".join(f'p{i}: repository(owner:"haglio",name:"{repo}"){{pullRequest(number:{number}){{mergedAt}}}}'
                          for i, (repo, number) in enumerate(batch))
        data = ask_github(fields, run)
        for i, pull_request in enumerate(batch):
            merged_at = ((data.get(f"p{i}") or {}).get("pullRequest") or {}).get("mergedAt")
            if merged_at:
                merged[pull_request] = datetime.fromisoformat(merged_at)
    return merged


def _blocks(record: dict) -> list[dict] | None:
    content = (record.get("message") or {}).get("content")
    return [block for block in content if isinstance(block, dict)] if isinstance(content, list) else None


def _typed_in(record: dict) -> str | None:
    if record.get("type") != "user" or record.get("isMeta"):
        return None
    content = (record.get("message") or {}).get("content")
    blocks = _blocks(record)
    if blocks is not None:
        if any(block.get("type") == "tool_result" for block in blocks):
            return None
        content = "\n".join(block.get("text", "") for block in blocks if block.get("type") == "text")
    words = SYSTEM_REMINDER.sub("", content) if isinstance(content, str) else ""
    return words if words.lstrip() else None


def _opens_a_session(record: dict) -> bool:
    words = _typed_in(record)
    return words is not None and not words.lstrip().startswith(HARNESS_MESSAGES)


def his_text(record: dict) -> str | None:
    words = _typed_in(record)
    if words is None or record.get("isCompactSummary") or words.lstrip().startswith("<"):
        return None
    return words


TITLE_RECORD = "custom-title"


def _records(lines: Iterable[str]) -> Iterable[dict]:
    for line in lines:
        try:
            record = json.loads(line)
        except ValueError:
            continue
        if isinstance(record, dict) and (record.get("timestamp") or record.get("type") == TITLE_RECORD):
            yield record


def read_session(lines: Iterable[str], session: Session | None = None) -> Session:
    session = Session() if session is None else session
    pr_creations = session.pull_requests_being_opened
    for record in _records(lines):
        if record.get("type") == TITLE_RECORD:
            session.title = str(record.get("customTitle") or "")
            continue
        blocks = _blocks(record) or []
        if record.get("type") == "assistant":
            pr_creations |= {block.get("id") for block in blocks
                             if block.get("type") == "tool_use"
                             and "gh pr create" in str((block.get("input") or {}).get("command", ""))}
            continue
        for block in blocks:
            if block.get("type") == "tool_result" and block.get("tool_use_id") in pr_creations:
                session.opened |= {(repo, int(number))
                                   for repo, number in PULL_REQUEST.findall(json.dumps(block.get("content")))}
        opening = session.started is None and _opens_a_session(record)
        if opening:
            session.started = _when(record)
        text = his_text(record)
        if text is None or (opening and started_by_an_agent_or_a_program(text)):
            continue
        if opening:
            session.his_own = True
            session.opened_from_an_error_window = text.lstrip().startswith(OPENED_FROM_AN_ERROR_WINDOW)
            session.says_something_broke = bool(SOMETHING_BROKE.search(own_words(text)))
        if GO_AHEAD.search(own_words(text)):
            session.accepted.append(_when(record))
    return session


@dataclass
class TranscriptRead:
    size: int
    whole_lines_end: int
    session: Session


def _read_on(path: Path, size: int, before: TranscriptRead | None) -> TranscriptRead:
    if before is not None and before.size == size:
        return before
    if before is None or before.whole_lines_end > size:
        before = TranscriptRead(0, 0, Session())
    with path.open("rb") as handle:
        handle.seek(before.whole_lines_end)
        gained = handle.read()
    whole = gained[:gained.rfind(b"\n") + 1]
    read_session(whole.decode("utf-8", errors="replace").splitlines(), before.session)
    return TranscriptRead(size, before.whole_lines_end + len(whole), before.session)


def _sessions_since(since: datetime, projects: Path, kept: dict[str, TranscriptRead]) -> list[Session]:
    still_in_view = {}
    for path in projects.glob("*haglio*/*.jsonl"):
        found = path.stat()
        if datetime.fromtimestamp(found.st_mtime, UTC) >= since:
            still_in_view[str(path)] = _read_on(path, found.st_size, kept.get(str(path)))
    kept.clear()
    kept.update(still_in_view)
    fullest_copy = {}
    for transcript, read in still_in_view.items():
        session_id = Path(transcript).stem
        if session_id not in fullest_copy or read.size > fullest_copy[session_id].size:
            fullest_copy[session_id] = read
    return [read.session for read in fullest_copy.values()]


TRANSCRIPTS_READ_NAME = "ship_time_transcripts_read.json"


def _as_kept(read: TranscriptRead) -> dict:
    session = read.session
    return {"size": read.size, "whole_lines_end": read.whole_lines_end,
            "accepted": [when.isoformat() for when in session.accepted], "opened": sorted(session.opened),
            "started": session.started.isoformat() if session.started else None,
            "his_own": session.his_own, "title": session.title,
            "opened_from_an_error_window": session.opened_from_an_error_window,
            "says_something_broke": session.says_something_broke,
            "pull_requests_being_opened": sorted(session.pull_requests_being_opened)}


def _as_read(kept: dict) -> TranscriptRead:
    return TranscriptRead(kept["size"], kept["whole_lines_end"], Session(
        accepted=[datetime.fromisoformat(when) for when in kept["accepted"]],
        opened={(repo, number) for repo, number in kept["opened"]},
        started=datetime.fromisoformat(kept["started"]) if kept["started"] else None,
        his_own=kept["his_own"], title=kept["title"],
        opened_from_an_error_window=kept["opened_from_an_error_window"],
        says_something_broke=kept["says_something_broke"],
        pull_requests_being_opened=set(kept["pull_requests_being_opened"])))


def read_what_was_read(path: Path) -> dict[str, TranscriptRead]:
    try:
        return {transcript: _as_read(kept)
                for transcript, kept in json.loads(path.read_text(encoding="utf-8")).items()}
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return {}


def keep_what_was_read(path: Path, kept: dict[str, TranscriptRead]) -> None:
    write_whole(path, json.dumps({transcript: _as_kept(read) for transcript, read in kept.items()}))


def _windows_crashes(since: datetime, run, now: datetime) -> list[datetime]:
    window_ms = int((now - since).total_seconds() * 1000)
    query = f"*[System[(EventID=1000) and TimeCreated[timediff(@SystemTime) <= {window_ms}]]]"
    log = run(["wevtutil", "qe", "Application", f"/q:{query}", "/f:text"], capture_output=True, text=True,
              errors="replace").stdout
    return [crash for crash in family_crashes(log) if crash >= since]


def _start_of_week(weeks_back: int, now: datetime) -> datetime:
    today = now.astimezone().replace(hour=0, minute=0, second=0, microsecond=0)
    return today - timedelta(days=today.weekday(), weeks=weeks_back - 1)


def measure(weeks: int, *, projects: Path, fun_time: Path, run=subprocess.run, now: datetime | None = None,
            kept: dict[str, TranscriptRead] | None = None) -> list[dict]:
    now = now or datetime.now(UTC)
    since = _start_of_week(weeks, now)
    sessions = _sessions_since(since, projects, {} if kept is None else kept)
    merged = merge_times({pull_request for session in sessions for pull_request in session.opened}, run)
    found = [delivery for session in sessions
             for delivery in deliveries(session.accepted, [merged[pr] for pr in session.opened if pr in merged])
             if delivery[0] >= since]
    bug_reports = [session.started for session in sessions if session.reports_a_bug and session.started >= since]
    return weekly(found, bug_reports=bug_reports, crashes=_windows_crashes(since, run, now),
                  to_production=to_production.measure(fun_time, since=since, run=run))


FUN_TIME_ON_GITHUB = 'repository(owner:"haglio",name:"fun_time")'
REVERTS = "This reverts commit "


def _commit_reverting(commit: str, fun_time: Path, run) -> str | None:
    answer = run(["git", "-C", str(fun_time), "log", "origin/main", "--format=%H", "--grep", f"{REVERTS}{commit}"],
                 capture_output=True, text=True)
    found = answer.stdout.split()
    return found[-1] if found else None


def _brought_back_by_a_revert(commit: str, fun_time: Path, run) -> bool:
    take_back = _commit_reverting(commit, fun_time, run)
    return take_back is not None and _commit_reverting(take_back, fun_time, run) is not None


def not_shipped_again(incidents: list[dict], fun_time: Path, run=subprocess.run) -> list[dict]:
    already_back = main_verifier_record.shipped_again(incidents)
    taken_back = {incident["pull_request"]: incident for incident in incidents
                  if incident.get("taken_back_by") and incident.get("pull_request") not in already_back}
    if not taken_back:
        return []
    fields = " ".join(
        f"p{number}: {FUN_TIME_ON_GITHUB}{{pullRequest(number:{number}){{title}}}} "
        f"b{number}: {FUN_TIME_ON_GITHUB}{{pullRequest(number:{incident['taken_back_by']}){{mergedAt}}}} "
        f'a{number}: search(query:"repo:haglio/fun_time is:pr is:merged in:title \\"Ship #{number} again\\"",'
        f"type:ISSUE,first:1){{issueCount}}"
        for number, incident in taken_back.items())
    data = ask_github(fields, run)
    return [{"pull_request": number, "title": data[f"p{number}"]["pullRequest"]["title"], "taken_back": incident["at"]}
            for number, incident in taken_back.items()
            if data[f"b{number}"]["pullRequest"]["mergedAt"] and not data[f"a{number}"]["issueCount"]
            and not _brought_back_by_a_revert(incident["commit"], fun_time, run)]


RECORD_NAME = "ship_time.json"
WEEKS_MEASURED_THE_FIRST_TIME = 26
WEEKS_MEASURED_AFTER_THAT = 2
MEASURED_THE_WAY_IT_IS_TODAY = 4


@dataclass(frozen=True)
class ShipTimeRecord:
    weeks: list[dict]
    taken_back: list[dict]
    measured_the_way_it_is_today: bool = True


def read_the_record(path: Path) -> ShipTimeRecord | None:
    try:
        kept = json.loads(path.read_text(encoding="utf-8"))
        return ShipTimeRecord(sorted(kept["weeks"].values(), key=lambda row: row["week"]), kept["taken_back"],
                              kept.get("measured_the_way") == MEASURED_THE_WAY_IT_IS_TODAY)
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return None


def _weeks_still_standing(path: Path, now: datetime) -> tuple[dict, bool]:
    try:
        kept = json.loads(path.read_text(encoding="utf-8"))
        weeks = kept["weeks"]
    except (OSError, ValueError, KeyError, TypeError):
        return {}, False
    if kept.get("measured_the_way") == MEASURED_THE_WAY_IT_IS_TODAY:
        return weeks, True
    first_measured_again = _week(_start_of_week(WEEKS_MEASURED_THE_FIRST_TIME, now), None)
    return {week: row for week, row in weeks.items() if week < first_measured_again}, False


def update_the_record(path: Path, *, projects: Path, fun_time: Path, run=subprocess.run,
                      now: datetime | None = None) -> None:
    now = now or datetime.now(UTC)
    weeks, measured_in_full = _weeks_still_standing(path, now)
    how_many = WEEKS_MEASURED_AFTER_THAT if measured_in_full else WEEKS_MEASURED_THE_FIRST_TIME
    already_read = path.with_name(TRANSCRIPTS_READ_NAME)
    kept = read_what_was_read(already_read) if measured_in_full else {}
    for row in measure(how_many, projects=projects, fun_time=fun_time, run=run, now=now, kept=kept):
        weeks[row["week"]] = {**row, "measured_at": now.isoformat(timespec="seconds")}
    keep_what_was_read(already_read, kept)
    incidents = main_verifier_record.read_incidents(fun_time / "state")
    write_whole(path, json.dumps({"weeks": weeks, "taken_back": not_shipped_again(incidents, fun_time, run),
                                  "measured_the_way": MEASURED_THE_WAY_IT_IS_TODAY}, indent=1))


def main(argv: list[str] | None = None, update: Callable[..., None] = update_the_record) -> int:
    parser = argparse.ArgumentParser(prog="ship_time")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        update(args.out, projects=Path.home() / ".claude" / "projects",
               fun_time=siblings.project_dir("fun_time", haglio_settings.project_roots()))
    except GitHubDidNotAnswer:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
