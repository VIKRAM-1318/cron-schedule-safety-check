#!/usr/bin/env python3
"""Cron Schedule Safety Check — script-first pipeline (stdlib only).

Reads a text file of cron expressions (one per line; blank lines and
lines starting with '#' are ignored), validates each expression,
renders it in plain English, computes the next 5 run times from a
fixed reference datetime (default 2026-12-10T08:00:00Z, UTC) by
deterministic minute-stepping (max 366 days ahead), and — the part
that makes this a safety check, not just an explainer — assigns each
expression a safety verdict (SAFE / CAUTION / BLOCK) with concrete
safety flags:

  FREQUENCY     runs every minute (1,440 runs/day), or an interval
                under 5 minutes, or more than 288 runs/day — a slow
                job will overlap itself.
  LONG_GAP      first run more than 7 days away — check that is
                intended.
  WEEKEND_GAP   weekday-only schedule (Monday–Friday) — no runs on
                Saturday/Sunday.
  IMPOSSIBLE_DATE  no run within 366 days — the date combination
                never occurs (for example 31 February). A BLOCK.

Emits a Markdown report (--output) and JSON (--json, default:
<output stem>.json).

Supports standard 5-field cron (minute hour day-of-month month
day-of-week) plus the @hourly / @daily / @weekly / @monthly / @yearly
shortcuts. Invalid expressions produce a clear per-line error and
never crash the whole run.

Cron semantics used (standard Vixie cron):
  - Day-of-month vs day-of-week: if both fields are restricted, a
    date matches when EITHER matches; if only one is restricted,
    that one decides; if neither is restricted, every day matches.
  - Day-of-week 0 and 7 both mean Sunday.
  - Next runs are strictly AFTER the reference time.
  - Expressions are timezone-naive: the reference datetime is UTC
    and the next runs are printed in UTC. Supply --reference to
    anchor the calculation to another moment.

Usage:
    python3 scripts/main_pipeline.py --input sample_data/sample_input.txt \
        --output /tmp/cron-report.md
    python3 scripts/main_pipeline.py --input sample_data/sample_input.txt \
        --output /tmp/cron-report.md --json /tmp/cron-report.json \
        --reference 2026-12-10T08:00:00Z
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timedelta, timezone, date
from pathlib import Path

DEFAULT_REFERENCE = "2026-12-10T08:00:00Z"
NEXT_RUNS_COUNT = 5
MAX_DAYS_AHEAD = 366

# --- Safety thresholds (see references/decision_matrix.md) ---
# Flag FREQUENCY when the average interval between runs is under
# 5 minutes, i.e. more than 288 runs/day. Every 15 minutes (96
# runs/day) is a normal poller and is NOT flagged.
FREQUENCY_MIN_INTERVAL_MINUTES = 5
FREQUENCY_MAX_RUNS_PER_DAY = 288
# Flag LONG_GAP when the first run is more than 7 days away.
LONG_GAP_DAYS = 7
# A weekday-only schedule is Monday–Friday, day-of-month unrestricted.
WEEKDAYS = {1, 2, 3, 4, 5}

SHORTCUTS = {
    "@hourly": "0 * * * *",
    "@daily": "0 0 * * *",
    "@midnight": "0 0 * * *",
    "@weekly": "0 0 * * 0",
    "@monthly": "0 0 1 * *",
    "@yearly": "0 0 1 1 *",
    "@annually": "0 0 1 1 *",
}

MONTH_NAMES = {"JAN": 1, "FEB": 2, "MAR": 3, "APR": 4, "MAY": 5, "JUN": 6,
               "JUL": 7, "AUG": 8, "SEP": 9, "OCT": 10, "NOV": 11, "DEC": 12}
DOW_NAMES = {"SUN": 0, "MON": 1, "TUE": 2, "WED": 3, "THU": 4, "FRI": 5,
             "SAT": 6}

# (field name, min, max, name map)
FIELDS = [
    ("minute", 0, 59, None),
    ("hour", 0, 23, None),
    ("day-of-month", 1, 31, None),
    ("month", 1, 12, MONTH_NAMES),
    ("day-of-week", 0, 7, DOW_NAMES),
]

ORDINAL = {1: "1st", 2: "2nd", 3: "3rd"}
MONTH_FULL = ["January", "February", "March", "April", "May", "June",
              "July", "August", "September", "October", "November",
              "December"]
DOW_FULL = ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday",
            "Friday", "Saturday"]


class CronError(ValueError):
    """One cron expression failed validation, with a human-readable cause."""


def _value(token: str, lo: int, hi: int, names: dict | None,
           field: str) -> int:
    """Resolve one atom (number or name) to an int, range-checked."""
    upper = token.upper()
    if names and upper in names:
        return names[upper]
    if token.lstrip("-").isdigit():
        value = int(token)
        if lo <= value <= hi:
            return value
        raise CronError(
            f"{field} value {value} is out of range ({lo}–{hi})")
    raise CronError(f"{field} value {token!r} is not a number or a "
                    f"recognised name")


def parse_field(token: str, lo: int, hi: int, names: dict | None,
                field: str) -> set[int]:
    """Parse one cron field into the set of allowed values.

    Accepts *, */step, a-b, a-b/step, a/step, a,b,c and single values.
    Names (JAN–DEC, SUN–SAT) are accepted where the field defines them.
    """
    values: set[int] = set()
    for part in token.split(","):
        part = part.strip()
        if not part:
            raise CronError(f"{field} has an empty list element")
        step = 1
        base = part
        if "/" in part:
            base, step_text = part.split("/", 1)
            if not step_text.isdigit() or int(step_text) < 1:
                raise CronError(
                    f"{field} step {step_text!r} must be a positive integer")
            step = int(step_text)
        if base == "*":
            start, end = lo, hi
        elif "-" in base:
            start_text, end_text = base.split("-", 1)
            start = _value(start_text, lo, hi, names, field)
            end = _value(end_text, lo, hi, names, field)
            if start > end:
                raise CronError(
                    f"{field} range {base!r} starts after it ends")
        else:
            start = _value(base, lo, hi, names, field)
            end = hi if "/" in part else start
        for value in range(start, end + 1, step):
            values.add(value)
    if not values:
        raise CronError(f"{field} {token!r} matches no value")
    return values


def parse_expression(raw: str) -> dict:
    """Parse one cron expression. Returns field value-sets + metadata.

    Raises CronError with a specific cause for anything invalid.
    """
    expr = raw.strip()
    if not expr:
        raise CronError("empty expression")
    if expr.startswith("@"):
        if expr.lower() not in SHORTCUTS:
            known = ", ".join(sorted(SHORTCUTS))
            raise CronError(
                f"unknown shortcut {expr!r} — supported shortcuts: {known}")
        expr = SHORTCUTS[expr.lower()]
        shortcut = raw.strip()
    else:
        shortcut = None
    parts = expr.split()
    if len(parts) < 5:
        raise CronError(
            f"only {len(parts)} field(s) — a cron expression needs 5 "
            f"(minute hour day-of-month month day-of-week)")
    if len(parts) > 5:
        raise CronError(
            f"{len(parts)} fields — this skill handles standard 5-field "
            f"cron only. A 6-field expression (with a seconds field, as "
            f"in Quartz or some schedulers) is not supported; drop the "
            f"seconds field and retry")
    sets = []
    restricted = []
    for (field, lo, hi, names), token in zip(FIELDS, parts):
        values = parse_field(token, lo, hi, names, field)
        sets.append(values)
        restricted.append(len(values) != (hi - lo + 1))
    # Day-of-week 7 is Sunday, same as 0.
    if 7 in sets[4]:
        sets[4].discard(7)
        sets[4].add(0)
    return {"expression": expr, "shortcut": shortcut, "sets": sets,
            "restricted": restricted, "fields": parts}


def matches(parsed: dict, moment: datetime) -> bool:
    """True when `moment` (UTC) is a run time of the parsed expression."""
    minute, hour, dom, month, dow = parsed["sets"]
    if moment.minute not in minute:
        return False
    if moment.hour not in hour:
        return False
    if moment.month not in month:
        return False
    dom_restricted, dow_restricted = parsed["restricted"][2], parsed["restricted"][4]
    dom_match = moment.day in dom
    # Python weekday(): Monday=0..Sunday=6; cron: Sunday=0..Saturday=6.
    cron_dow = (moment.weekday() + 1) % 7
    dow_match = cron_dow in dow
    if dom_restricted and dow_restricted:
        if not (dom_match or dow_match):
            return False
    elif dom_restricted:
        if not dom_match:
            return False
    elif dow_restricted:
        if not dow_match:
            return False
    return True


def next_runs(parsed: dict, reference: datetime,
              count: int = NEXT_RUNS_COUNT) -> list[datetime]:
    """Next `count` run times strictly after `reference` (minute-step)."""
    runs: list[datetime] = []
    moment = reference.replace(second=0, microsecond=0) + timedelta(minutes=1)
    limit = reference + timedelta(days=MAX_DAYS_AHEAD)
    while moment <= limit and len(runs) < count:
        if matches(parsed, moment):
            runs.append(moment)
        moment += timedelta(minutes=1)
    return runs


def _ordinal(day: int) -> str:
    if day in ORDINAL:
        return ORDINAL[day]
    if 11 <= day % 100 <= 13:
        return f"{day}th"
    return f"{day}{ {1: 'st', 2: 'nd', 3: 'rd'}.get(day % 10, 'th')}"


def _list_text(values: set[int], names: list[str]) -> str:
    ordered = sorted(values)
    if len(ordered) == 1:
        return names[ordered[0]]
    if len(ordered) == 2:
        return f"{names[ordered[0]]} and {names[ordered[1]]}"
    return ", ".join(names[v] for v in ordered[:-1]) + \
        f", and {names[ordered[-1]]}"


def describe(parsed: dict) -> str:
    """Plain-English rendering of a parsed cron expression."""
    minute, hour, dom, month, dow = parsed["sets"]
    dom_r, dow_r = parsed["restricted"][2], parsed["restricted"][4]

    # --- time part ---
    if len(minute) == 1 and len(hour) == 1:
        time_part = f"At {sorted(hour)[0]:02d}:{sorted(minute)[0]:02d}"
    elif len(minute) == 60 and len(hour) == 24:
        time_part = "Every minute"
    elif len(minute) == 1 and len(hour) == 24:
        time_part = f"At minute {sorted(minute)[0]} of every hour"
    elif len(hour) == 1 and len(minute) > 1:
        mins = sorted(minute)
        if mins == list(range(mins[0], 60, 60 // len(mins))) and \
                60 % len(mins) == 0:
            time_part = (f"Every {60 // len(mins)} minutes, "
                         f"during the {sorted(hour)[0]:02d} o'clock hour")
        else:
            time_part = (f"At minutes {', '.join(str(m) for m in mins)} "
                         f"of the {sorted(hour)[0]:02d} o'clock hour")
    elif len(minute) > 1 and len(hour) == 24:
        mins = sorted(minute)
        if mins == list(range(0, 60, 60 // len(mins))) and 60 % len(mins) == 0:
            time_part = f"Every {60 // len(mins)} minutes"
        else:
            time_part = (f"At minutes {', '.join(str(m) for m in mins)} "
                         f"of every hour")
    else:
        time_part = (f"At minute(s) {', '.join(str(m) for m in sorted(minute))} "
                     f"of hour(s) {', '.join(str(h) for h in sorted(hour))}")

    # --- day part ---
    if not dom_r and not dow_r:
        day_part = "every day"
    elif dom_r and not dow_r:
        days = sorted(dom)
        if len(days) == 1:
            day_part = f"on the {_ordinal(days[0])} of the month"
        else:
            day_part = ("on the " +
                        ", ".join(_ordinal(d) for d in days[:-1]) +
                        f", and {_ordinal(days[-1])} of the month")
    elif dow_r and not dom_r:
        days = sorted(dow)
        if days == [1, 2, 3, 4, 5]:
            day_part = "on weekdays (Monday to Friday)"
        elif days == [0, 6]:
            day_part = "on weekends (Saturday and Sunday)"
        elif len(days) == 1:
            day_part = f"on {DOW_FULL[days[0]]}s"
        else:
            day_part = f"on {_list_text(set(days), DOW_FULL)}"
    else:
        dom_days = sorted(dom)
        dow_days = sorted(dow)
        dom_text = (f"the {_ordinal(dom_days[0])}" if len(dom_days) == 1
                    else "days " + ", ".join(str(d) for d in dom_days))
        dow_text = _list_text(set(dow_days), DOW_FULL)
        day_part = (f"on {dom_text} of the month or on {dow_text} "
                    f"(either day rule triggers a run)")

    # --- month part ---
    if len(month) == 12:
        month_part = ""
    elif len(month) == 1:
        month_part = f", in {MONTH_FULL[sorted(month)[0] - 1]}"
    else:
        month_part = (", in " +
                      _list_text({m - 1 for m in month}, MONTH_FULL))

    text = f"{time_part}, {day_part}{month_part}."
    if parsed["shortcut"]:
        text = (f"{parsed['shortcut']} (shorthand for "
                f"`{parsed['expression']}`) — {text[0].lower()}{text[1:]}")
    return text


# ---------------------------------------------------------------------------
# Safety checks
# ---------------------------------------------------------------------------

def _day_matches(parsed: dict, day: date) -> bool:
    """True when `day` matches the month / day-of-month / day-of-week part."""
    _dom, month, dow = parsed["sets"][2], parsed["sets"][3], parsed["sets"][4]
    if day.month not in month:
        return False
    dom_restricted, dow_restricted = parsed["restricted"][2], parsed["restricted"][4]
    dom_match = day.day in _dom
    # Python weekday(): Monday=0..Sunday=6; cron: Sunday=0..Saturday=6.
    cron_dow = (day.weekday() + 1) % 7
    dow_match = cron_dow in dow
    if dom_restricted and dow_restricted:
        return dom_match or dow_match
    if dom_restricted:
        return dom_match
    if dow_restricted:
        return dow_match
    return True


def estimate_runs_per_day(parsed: dict, reference: datetime) -> float:
    """Estimated runs per day, from the field sets.

    (minute values x hour values) per matching day, times the fraction
    of days in the 366-day window that match the day part. Exact for
    fixed schedules; an average for schedules whose day pattern varies.
    """
    minute, hour = parsed["sets"][0], parsed["sets"][1]
    combos = len(minute) * len(hour)
    matching = 0
    day = reference.date()
    for _ in range(MAX_DAYS_AHEAD):
        if _day_matches(parsed, day):
            matching += 1
        day += timedelta(days=1)
    return round(combos * matching / MAX_DAYS_AHEAD, 3)


def frequency_note(runs_per_day: float) -> str:
    """Human-readable frequency line for a runs-per-day estimate."""
    if runs_per_day >= 1440:
        return "every minute — 1,440 runs/day"
    if runs_per_day >= 24:
        interval = 1440 / runs_per_day
        if abs(interval - round(interval)) < 1e-9:
            minutes = int(round(interval))
            if minutes < 60:
                return (f"every {minutes} minutes — "
                        f"{runs_per_day:g} runs/day")
            if minutes % 60 == 0:
                hours = minutes // 60
                return (f"every {hours} hour"
                        f"{'s' if hours != 1 else ''} — "
                        f"{runs_per_day:g} runs/day")
        return f"≈{runs_per_day:g} runs/day"
    if runs_per_day >= 1:
        return (f"≈{runs_per_day:g} run"
                f"{'s' if runs_per_day != 1 else ''}/day")
    if runs_per_day >= 1 / 7:
        return (f"≈{runs_per_day:.2f} runs/day "
                f"(about {round(runs_per_day * 7)} runs a week)")
    if runs_per_day >= 1 / 31:
        return f"≈{runs_per_day:.2f} runs/day (about once a month)"
    return f"≈{runs_per_day:.2f} runs/day (less than once a month)"


def safety_flags(parsed: dict, runs: list[datetime],
                 runs_per_day: float, reference: datetime) -> list[dict]:
    """Safety flags for one valid expression. Empty list means no flag.

    Flag rules (see references/decision_matrix.md):
      FREQUENCY       runs/day > 288 (average interval under 5 min).
                      Every 15 minutes (96 runs/day) is NOT flagged.
      LONG_GAP        first run more than 7 calendar days away.
      WEEKEND_GAP     weekday-only (Mon–Fri) with day-of-month free:
                      no runs on Saturday/Sunday.
      IMPOSSIBLE_DATE no run within 366 days — the date never occurs.
    """
    flags: list[dict] = []
    if not runs:
        flags.append({
            "code": "IMPOSSIBLE_DATE",
            "message": ("no run within 366 days — the date combination "
                        "never occurs (for example 31 February)"),
        })
        return flags
    if runs_per_day > FREQUENCY_MAX_RUNS_PER_DAY:
        if runs_per_day >= 1440:
            detail = "runs every minute (1,440 runs/day)"
        else:
            interval = 1440 / runs_per_day
            interval_text = (f"{interval:g}" if abs(interval - round(interval)) < 1e-9
                             else f"{interval:.1f}")
            detail = (f"runs every {interval_text} minutes "
                      f"({runs_per_day:g} runs/day)")
        flags.append({
            "code": "FREQUENCY",
            "message": (f"{detail} — check the job is idempotent: "
                        "a slow job will overlap itself"),
        })
    first_run = runs[0]
    days_away = (first_run.date() - reference.date()).days
    if days_away > LONG_GAP_DAYS:
        flags.append({
            "code": "LONG_GAP",
            "message": (f"first run is {days_away} days away — "
                        "check that is intended"),
        })
    minute_sets = parsed["sets"]
    dom_restricted = parsed["restricted"][2]
    if not dom_restricted and minute_sets[4] == WEEKDAYS:
        flags.append({
            "code": "WEEKEND_GAP",
            "message": ("no runs on Saturday/Sunday — "
                        "a weekday-only schedule"),
        })
    return flags


def verdict_for(valid: bool, flags: list[dict]) -> str:
    """Overall verdict: BLOCK, CAUTION, or SAFE.

    BLOCK only for an invalid expression or an impossible date
    (IMPOSSIBLE_DATE flag). CAUTION when any other flag exists.
    Otherwise SAFE.
    """
    if not valid:
        return "BLOCK"
    if any(f["code"] == "IMPOSSIBLE_DATE" for f in flags):
        return "BLOCK"
    if flags:
        return "CAUTION"
    return "SAFE"


def parse_reference(text: str) -> datetime:
    """Parse an ISO reference datetime (Z suffix allowed) as UTC."""
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        raise CronError(
            f"reference {text!r} is not an ISO datetime "
            f"(expected e.g. 2026-12-10T08:00:00Z)")
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def explain_file(path: Path, reference: datetime) -> dict:
    """Explain and safety-check every expression line in `path`.

    Never crashes on bad input.
    """
    raw_lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    entries: list[dict] = []
    skipped = 0
    for idx, line in enumerate(raw_lines, 1):
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            skipped += 1
            continue
        try:
            parsed = parse_expression(stripped)
            runs = next_runs(parsed, reference)
            runs_per_day = estimate_runs_per_day(parsed, reference)
            flags = safety_flags(parsed, runs, runs_per_day, reference)
            entries.append({
                "line": idx,
                "expression": stripped,
                "valid": True,
                "normalised": parsed["expression"],
                "shortcut": parsed["shortcut"],
                "description": describe(parsed),
                "next_runs": [r.strftime("%Y-%m-%dT%H:%M:%SZ") for r in runs],
                "runs_found": len(runs),
                "runs_per_day": runs_per_day,
                "frequency_note": frequency_note(runs_per_day),
                "flags": flags,
                "verdict": verdict_for(True, flags),
                "error": None,
            })
        except CronError as exc:
            entries.append({
                "line": idx,
                "expression": stripped,
                "valid": False,
                "normalised": None,
                "shortcut": None,
                "description": None,
                "next_runs": [],
                "runs_found": 0,
                "runs_per_day": None,
                "frequency_note": None,
                "flags": [],
                "verdict": "BLOCK",
                "error": str(exc),
            })
    valid = sum(1 for e in entries if e["valid"])
    verdicts = {"SAFE": 0, "CAUTION": 0, "BLOCK": 0}
    flag_total = 0
    for e in entries:
        verdicts[e["verdict"]] += 1
        flag_total += len(e["flags"])
    return {"entries": entries, "total_lines": len(raw_lines),
            "expressions": len(entries), "valid": valid,
            "invalid": len(entries) - valid, "skipped": skipped,
            "verdicts": verdicts, "flags_total": flag_total,
            "reference": reference.strftime("%Y-%m-%dT%H:%M:%SZ")}


def render_markdown(result: dict) -> str:
    lines = [
        "# Cron Schedule Safety Check",
        "",
        "Fictional sample data — no real service, customer, or production "
        "data. Local safety check only; the input file was not modified "
        "and no data left the machine.",
        "",
        f"- Reference time (UTC): {result['reference']} — next runs are "
        "strictly after this time, in UTC",
        f"- Lines read: {result['total_lines']}",
        f"- Expressions checked: {result['expressions']} "
        f"({result['valid']} valid, {result['invalid']} invalid)",
        f"- Verdicts: {result['verdicts']['SAFE']} SAFE, "
        f"{result['verdicts']['CAUTION']} CAUTION, "
        f"{result['verdicts']['BLOCK']} BLOCK "
        f"({result['flags_total']} safety flag(s) in total)",
        f"- Skipped (blank / comment lines): {result['skipped']}",
        "",
        "## Results",
        "",
    ]
    for entry in result["entries"]:
        lines.append(f"### Line {entry['line']}: `{entry['expression']}`")
        lines.append("")
        lines.append(f"- **Verdict:** {entry['verdict']}")
        if entry["valid"]:
            if entry["shortcut"]:
                lines.append(f"- **Shortcut:** `{entry['shortcut']}` → "
                             f"`{entry['normalised']}`")
            lines.append(f"- **Plain English:** {entry['description']}")
            lines.append(f"- **Frequency:** {entry['frequency_note']}")
            if entry["flags"]:
                lines.append("- **Safety flags:**")
                lines.append("")
                for flag in entry["flags"]:
                    lines.append(f"  - {flag['code']}: {flag['message']}")
                lines.append("")
            else:
                lines.append("- **Safety flags:** none")
            if entry["next_runs"]:
                lines.append(f"- **Next {len(entry['next_runs'])} runs (UTC):**")
                lines.append("")
                for run in entry["next_runs"]:
                    lines.append(f"  - {run}")
                lines.append("")
            else:
                lines.append("- **Next runs:** no run within "
                             f"{MAX_DAYS_AHEAD} days of the reference time")
        else:
            lines.append(f"- **Invalid:** {entry['error']}")
        lines.append("")
    lines.append("## Notes")
    lines.append("")
    lines.append("- Verdict rules: BLOCK only for an invalid expression or "
                 "an impossible date (no run within 366 days); CAUTION "
                 "when any safety flag applies; otherwise SAFE.")
    lines.append("- Frequency is flagged only when the schedule averages "
                 "more than 288 runs/day (under 5 minutes between runs). "
                 "Every 15 minutes (96 runs/day) is a normal poller and "
                 "is not flagged.")
    lines.append("- Day-of-month vs day-of-week follows standard cron: when "
                 "both fields are restricted, a date runs when EITHER "
                 "matches; when only one is restricted, that one decides.")
    lines.append("- Day-of-week 0 and 7 both mean Sunday.")
    lines.append("- Expressions are timezone-naive: the reference time is "
                 "UTC and the next runs are printed in UTC. Re-run with "
                 "--reference in your own timezone's equivalent UTC time "
                 "to anchor the schedule to it.")
    lines.append("")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Safety-check cron expressions: plain English, next 5 run times, and a SAFE / CAUTION / BLOCK verdict.")
    parser.add_argument("--input", required=True, help="Text file with one cron expression per line")
    parser.add_argument("--output", required=True, help="Output Markdown report path")
    parser.add_argument("--json", default=None, help="Output JSON path (default: <output stem>.json)")
    parser.add_argument("--reference", default=DEFAULT_REFERENCE,
                        help="Reference datetime, ISO format (default: %(default)s)")
    args = parser.parse_args(argv)

    in_path = Path(args.input)
    out_path = Path(args.output)
    json_path = Path(args.json) if args.json else out_path.with_suffix(".json")
    if not in_path.exists():
        print(f"error: input not found: {in_path}", file=sys.stderr)
        return 2
    try:
        reference = parse_reference(args.reference)
    except CronError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    result = explain_file(in_path, reference)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    json_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(render_markdown(result), encoding="utf-8")
    json_path.write_text(json.dumps(result, indent=2), encoding="utf-8")

    print(f"Reference time (UTC): {result['reference']}")
    print(f"Lines read: {result['total_lines']}")
    print(f"Expressions: {result['expressions']} "
          f"({result['valid']} valid, {result['invalid']} invalid)")
    print(f"Verdicts: {result['verdicts']['SAFE']} SAFE, "
          f"{result['verdicts']['CAUTION']} CAUTION, "
          f"{result['verdicts']['BLOCK']} BLOCK "
          f"({result['flags_total']} safety flag(s))")
    for entry in result["entries"]:
        if entry["valid"]:
            print(f"Line {entry['line']}: `{entry['expression']}` — "
                  f"{entry['verdict']}")
            print(f"  {entry['description']}")
            print(f"  Frequency: {entry['frequency_note']}")
            for flag in entry["flags"]:
                print(f"  Flag {flag['code']}: {flag['message']}")
            for run in entry["next_runs"]:
                print(f"  Next run: {run}")
        else:
            print(f"Line {entry['line']}: `{entry['expression']}` — "
                  f"BLOCK (INVALID): {entry['error']}")
    print(f"Markdown: {out_path}")
    print(f"JSON: {json_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
