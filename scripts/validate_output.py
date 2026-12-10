#!/usr/bin/env python3
"""Validate the output of scripts/main_pipeline.py (stdlib only).

Checks:
  1. JSON file exists and parses, with the required top-level schema.
  2. Counts add up: expressions == valid + invalid == len(entries);
     skipped + expressions == total_lines; verdict tallies and flag
     totals match the entries.
  3. Every valid entry has a non-empty plain-English description and
     next_runs that are strictly increasing, strictly after the
     reference time, and each actually matching the cron fields
     (re-parsed and re-checked independently of the pipeline's own
     next-run loop). A valid entry may have zero next runs only when
     the date is impossible (e.g. 31 February) — then the Markdown
     must state that no run exists in the window.
  4. Every invalid entry has a non-empty error message and no runs.
  5. Safety verdicts and flags recompute: for every entry the
     verdict, the flag codes, and the runs-per-day estimate are
     re-derived from the re-parsed expression, the next runs, and
     the reference time, and must match the JSON exactly. Verdict
     rules are enforced independently: BLOCK iff invalid or
     impossible-date (valid with zero runs); CAUTION iff flags exist;
     otherwise SAFE.
  6. The Markdown report exists and mentions every expression, every
     valid description, every next-run time, every error message,
     every verdict, and every safety-flag message.

Usage:
    python3 scripts/validate_output.py --markdown /tmp/cron-report.md --json /tmp/cron-report.json
Exit 0 on success (prints PASS lines); exit 1 on any failure.
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from main_pipeline import (  # noqa: E402
    CronError,
    NEXT_RUNS_COUNT,
    estimate_runs_per_day,
    frequency_note,
    parse_expression,
    parse_reference,
    matches,
    safety_flags,
    verdict_for,
)

REQUIRED_KEYS = ("entries", "total_lines", "expressions", "valid",
                 "invalid", "skipped", "reference", "verdicts",
                 "flags_total")
ENTRY_FIELDS = ("line", "expression", "valid", "normalised", "shortcut",
                "description", "next_runs", "runs_found", "runs_per_day",
                "frequency_note", "flags", "verdict", "error")
VALID_VERDICTS = ("SAFE", "CAUTION", "BLOCK")


def fail(errors: list[str], msg: str) -> None:
    errors.append(msg)
    print(f"FAIL: {msg}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Validate cron safety-check output.")
    parser.add_argument("--markdown", required=True, help="Markdown report from main_pipeline.py")
    parser.add_argument("--json", required=True, help="JSON report from main_pipeline.py")
    args = parser.parse_args(argv)

    errors: list[str] = []
    md_path, json_path = Path(args.markdown), Path(args.json)

    if not json_path.exists():
        fail(errors, f"JSON output not found: {json_path}")
        print(f"Validation failed: {len(errors)} error(s)")
        return 1
    if not md_path.exists():
        fail(errors, f"Markdown output not found: {md_path}")

    try:
        payload = json.loads(json_path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError) as exc:
        fail(errors, f"JSON output is not valid JSON: {exc}")
        print(f"Validation failed: {len(errors)} error(s)")
        return 1

    for key in REQUIRED_KEYS:
        if key not in payload:
            fail(errors, f"JSON missing top-level key: {key}")

    entries = payload.get("entries", [])
    if not isinstance(entries, list):
        fail(errors, "entries is not a list")
        entries = []

    valid = sum(1 for e in entries if isinstance(e, dict) and e.get("valid"))
    invalid = len(entries) - valid
    if payload.get("expressions") != len(entries):
        fail(errors, f"expressions ({payload.get('expressions')}) != len(entries) ({len(entries)})")
    if payload.get("valid") != valid:
        fail(errors, f"valid ({payload.get('valid')}) != counted valid entries ({valid})")
    if payload.get("invalid") != invalid:
        fail(errors, f"invalid ({payload.get('invalid')}) != counted invalid entries ({invalid})")
    if payload.get("skipped", 0) + len(entries) != payload.get("total_lines"):
        fail(errors, "skipped + expressions does not equal total_lines")

    # Verdict tallies and flag totals must match the entries.
    tallied = {"SAFE": 0, "CAUTION": 0, "BLOCK": 0}
    tallied_flags = 0
    for e in entries:
        if isinstance(e, dict):
            if e.get("verdict") in tallied:
                tallied[e["verdict"]] += 1
            if isinstance(e.get("flags"), list):
                tallied_flags += len(e["flags"])
    if payload.get("verdicts") != tallied:
        fail(errors, f"verdicts ({payload.get('verdicts')}) != tallied verdicts ({tallied})")
    if payload.get("flags_total") != tallied_flags:
        fail(errors, f"flags_total ({payload.get('flags_total')}) != tallied flags ({tallied_flags})")

    try:
        reference = parse_reference(str(payload.get("reference", "")))
    except CronError as exc:
        fail(errors, f"reference time is invalid: {exc}")
        reference = None

    for i, entry in enumerate(entries, 1):
        if not isinstance(entry, dict):
            fail(errors, f"entry {i} is not an object")
            continue
        for field in ENTRY_FIELDS:
            if field not in entry:
                fail(errors, f"entry {i}: missing field {field}")
        if not isinstance(entry.get("line"), int) or entry.get("line", 0) < 1:
            fail(errors, f"entry {i}: line must be a positive integer")
        if not str(entry.get("expression") or "").strip():
            fail(errors, f"entry {i}: empty expression")
        if entry.get("verdict") not in VALID_VERDICTS:
            fail(errors, f"entry {i}: verdict {entry.get('verdict')!r} is not one of {VALID_VERDICTS}")
        if not isinstance(entry.get("flags"), list):
            fail(errors, f"entry {i}: flags is not a list")
            continue
        for flag in entry["flags"]:
            if not isinstance(flag, dict) or "code" not in flag or "message" not in flag:
                fail(errors, f"entry {i}: malformed safety flag {flag!r}")
            elif not str(flag["message"]).strip():
                fail(errors, f"entry {i}: safety flag {flag.get('code')} has an empty message")
        if entry.get("valid"):
            if not str(entry.get("description") or "").strip():
                fail(errors, f"entry {i}: valid expression has no description")
            runs = entry.get("next_runs")
            if not isinstance(runs, list):
                fail(errors, f"entry {i}: next_runs is not a list")
                continue
            if len(runs) > NEXT_RUNS_COUNT:
                fail(errors, f"entry {i}: more than {NEXT_RUNS_COUNT} next runs")
            if entry.get("runs_found") != len(runs):
                fail(errors, f"entry {i}: runs_found != len(next_runs)")
            if entry.get("error") is not None:
                fail(errors, f"entry {i}: valid expression carries an error message")
            # --- Safety verdict / flags recompute (independent re-parse) ---
            try:
                parsed = parse_expression(str(entry["expression"]))
            except CronError as exc:
                fail(errors, f"entry {i}: validator could not re-parse a "
                             f"valid expression: {exc}")
                continue
            run_datetimes: list[datetime] = []
            for run_text in runs:
                try:
                    run_datetimes.append(
                        datetime.strptime(run_text, "%Y-%m-%dT%H:%M:%SZ")
                        .replace(tzinfo=timezone.utc))
                except ValueError:
                    fail(errors, f"entry {i}: next run {run_text!r} is not "
                                 f"in YYYY-MM-DDTHH:MM:SSZ format")
            if reference is not None:
                expected_rpd = estimate_runs_per_day(parsed, reference)
                if entry.get("runs_per_day") != expected_rpd:
                    fail(errors, f"entry {i}: runs_per_day "
                                 f"({entry.get('runs_per_day')}) != recomputed "
                                 f"({expected_rpd})")
                if entry.get("frequency_note") != frequency_note(expected_rpd):
                    fail(errors, f"entry {i}: frequency_note does not match "
                                 f"the recomputed runs-per-day")
                expected_flags = safety_flags(parsed, run_datetimes,
                                              expected_rpd, reference)
                got_codes = [f.get("code") for f in entry["flags"]]
                want_codes = [f["code"] for f in expected_flags]
                if got_codes != want_codes:
                    fail(errors, f"entry {i}: flag codes {got_codes} != "
                                 f"recomputed {want_codes}")
                else:
                    for got, want in zip(entry["flags"], expected_flags):
                        if got.get("message") != want["message"]:
                            fail(errors, f"entry {i}: flag {want['code']} "
                                         f"message does not match the "
                                         f"recomputed message")
                expected_verdict = verdict_for(True, expected_flags)
                if entry.get("verdict") != expected_verdict:
                    fail(errors, f"entry {i}: verdict "
                                 f"{entry.get('verdict')!r} != recomputed "
                                 f"{expected_verdict!r}")
            # --- Verdict rules, enforced independently of the flags ---
            if not runs:
                # Impossible date: valid fields, no run in the window.
                if entry.get("verdict") != "BLOCK":
                    fail(errors, f"entry {i}: valid expression with no runs "
                                 f"must be BLOCK, got {entry.get('verdict')!r}")
                if [f.get("code") for f in entry["flags"]] != ["IMPOSSIBLE_DATE"]:
                    fail(errors, f"entry {i}: valid expression with no runs "
                                 f"must carry only IMPOSSIBLE_DATE, got "
                                 f"{[f.get('code') for f in entry['flags']]}")
                continue
            if entry["flags"] and entry.get("verdict") != "CAUTION":
                fail(errors, f"entry {i}: expression with flags must be "
                             f"CAUTION, got {entry.get('verdict')!r}")
            if not entry["flags"] and entry.get("verdict") != "SAFE":
                fail(errors, f"entry {i}: expression with no flags must be "
                             f"SAFE, got {entry.get('verdict')!r}")
            # Re-check every next run independently.
            prev: datetime | None = None
            for run_text, run in zip(runs, run_datetimes):
                if reference is not None and run <= reference:
                    fail(errors, f"entry {i}: next run {run_text} is not "
                                 f"after the reference time")
                if prev is not None and run <= prev:
                    fail(errors, f"entry {i}: next runs are not strictly "
                                 f"increasing ({prev} then {run_text})")
                if not matches(parsed, run):
                    fail(errors, f"entry {i}: next run {run_text} does not "
                                 f"match the cron fields of "
                                 f"{entry['expression']!r}")
                prev = run
        else:
            if not str(entry.get("error") or "").strip():
                fail(errors, f"entry {i}: invalid expression has no error message")
            if entry.get("next_runs"):
                fail(errors, f"entry {i}: invalid expression lists next runs")
            if entry.get("description") is not None:
                fail(errors, f"entry {i}: invalid expression carries a description")
            if entry.get("verdict") != "BLOCK":
                fail(errors, f"entry {i}: invalid expression must be BLOCK, "
                             f"got {entry.get('verdict')!r}")
            if entry.get("flags"):
                fail(errors, f"entry {i}: invalid expression must carry no "
                             f"safety flags, got {entry.get('flags')!r}")
            if entry.get("runs_per_day") is not None:
                fail(errors, f"entry {i}: invalid expression must not carry "
                             f"a runs-per-day estimate")

    if md_path.exists():
        md = md_path.read_text(encoding="utf-8")
        for entry in entries:
            if not isinstance(entry, dict):
                continue
            if str(entry.get("expression")) not in md:
                fail(errors, f"Markdown report does not mention expression {entry.get('expression')!r}")
            if str(entry.get("verdict")) not in md:
                fail(errors, f"Markdown report does not mention verdict {entry.get('verdict')!r} for {entry.get('expression')!r}")
            for flag in entry.get("flags", []):
                if isinstance(flag, dict) and str(flag.get("message")) not in md:
                    fail(errors, f"Markdown report does not mention flag message for {entry.get('expression')!r}: {flag.get('message')!r}")
            if entry.get("valid"):
                if str(entry.get("description")) not in md:
                    fail(errors, f"Markdown report does not mention description for {entry.get('expression')!r}")
                if str(entry.get("frequency_note")) not in md:
                    fail(errors, f"Markdown report does not mention frequency note for {entry.get('expression')!r}")
                for run in entry.get("next_runs", []):
                    if run not in md:
                        fail(errors, f"Markdown report does not mention next run {run}")
                if not entry.get("next_runs") and "no run" not in md.lower():
                    fail(errors, f"Markdown report does not state that {entry.get('expression')!r} has no run in the window")
            else:
                if str(entry.get("error")) not in md:
                    fail(errors, f"Markdown report does not mention the error for {entry.get('expression')!r}")

    if errors:
        print(f"Validation failed: {len(errors)} error(s)")
        return 1

    print(f"PASS: schema OK ({len(entries)} entries, {valid} valid, {invalid} invalid)")
    print("PASS: counts add up (expressions, valid/invalid, skipped + expressions == total lines)")
    print(f"PASS: verdict tallies and flag totals match the entries ({tallied['SAFE']} SAFE, {tallied['CAUTION']} CAUTION, {tallied['BLOCK']} BLOCK, {tallied_flags} flag(s))")
    print("PASS: every valid entry has a plain-English description")
    print("PASS: every next run is strictly increasing, after the reference, and matches the cron fields")
    print("PASS: every invalid entry carries a clear error and no runs")
    print("PASS: verdicts, flag codes/messages, and runs-per-day recompute from the re-parsed expression; verdict rules consistent (BLOCK iff invalid/impossible, CAUTION iff flags)")
    print("PASS: Markdown report mentions every expression, verdict, flag, description, next run, and error")
    print("Validation passed: 0 errors")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
