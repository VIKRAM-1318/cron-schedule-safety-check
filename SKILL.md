---
name: cron-schedule-safety-check
description: Paste a cron schedule and get a safety verdict — dangerous frequencies, impossible dates, weekend gaps, and the next 5 runs — before a bad schedule pages you at 3am. Deterministic, offline, stdlib-only — validates every field, expands @daily-style shortcuts, handles the day-of-month vs day-of-week OR-rule, and never crashes on an invalid expression.
when_to_use:
  triggers:
    - User supplies a cron expression (or a file of them) and asks what it does, when it runs, whether it is valid, or whether it is safe to deploy
    - User is writing or reviewing a scheduled job, crontab entry, or CI schedule and wants the next run times or a safety verdict
    - User asks to translate a schedule between plain English and cron, or to check a shortcut like @daily
    - User asks whether a cron schedule is dangerous — every-minute jobs, weekend gaps, monthly jobs that never run
  do_not_trigger:
    - User asks to install, edit, or deploy a real crontab or scheduler (check first, then edit only on explicit instruction)
    - User asks for a 6-field (seconds) cron dialect such as Quartz — this skill handles standard 5-field cron only and says so
    - User asks for general scheduling advice with no cron expression supplied
allowed-tools:
  - read files (the supplied cron-expression file)
  - write files (the safety-check report, in the working directory only)
  - run Python 3 scripts in this skill folder (scripts/main_pipeline.py, scripts/validate_output.py)
version: 1.0.0
---

# Cron Schedule Safety Check

## What it does

Paste a cron schedule and get a safety verdict — dangerous frequencies, impossible dates, weekend gaps, and the next 5 runs — before a bad schedule pages you at 3am.

## Who it's for

Developers, data engineers, and DevOps/on-call engineers who schedule jobs — anyone who has deployed a crontab line and found out on Saturday that it never ran. Works with any agent that can run Python and read files — Claude Code, Codex CLI, Gemini CLI, Cursor, OpenClaw.

## Example session

A data engineer pastes a file of 5 cron expressions from a fictional backup/metrics/report setup and asks whether they are safe to deploy. The skill runs the pipeline and returns:

```text
Reference time (UTC): 2026-12-10T08:00:00Z
Lines read: 8
Expressions: 5 (4 valid, 1 invalid)
Verdicts: 2 SAFE, 2 CAUTION, 1 BLOCK (2 safety flags)
Line 4: `30 2 * * 1-5` — CAUTION
  At 02:30, on weekdays (Monday to Friday).
  Frequency: ≈0.72 runs/day (about 5 runs a week)
  Flag WEEKEND_GAP: no runs on Saturday/Sunday — a weekday-only schedule
  Next run: 2026-12-11T02:30:00Z
  Next run: 2026-12-14T02:30:00Z
  Next run: 2026-12-15T02:30:00Z
  Next run: 2026-12-16T02:30:00Z
  Next run: 2026-12-17T02:30:00Z
Line 5: `*/15 * * * *` — SAFE
  Every 15 minutes, every day.
  Frequency: every 15 minutes — 96 runs/day
  Next run: 2026-12-10T08:15:00Z
Line 6: `0 9 1 * *` — CAUTION
  At 09:00, on the 1st of the month.
  Frequency: ≈0.03 runs/day (about once a month)
  Flag LONG_GAP: first run is 22 days away — check that is intended
  Next run: 2027-01-01T09:00:00Z
Line 7: `@daily` — SAFE
  @daily (shorthand for `0 0 * * *`) — at 00:00, every day.
  Frequency: ≈1 run/day
  Next run: 2026-12-11T00:00:00Z
Line 8: `61 * * * *` — BLOCK (INVALID): minute value 61 is out of range (0–59)
```

The surprise: the weekday 02:30 job's next run is Friday 11 December, not Thursday 10 December — the reference time is already 08:00, so today's 02:30 slot has passed, and the next run skips the weekend entirely. The monthly 1st job does not run again until 1 January 2027 — 22 days away. And `61 * * * *` is not a typo the scheduler would silently accept — minute 61 does not exist, and the skill says so instead of guessing. The verdicts make the call: deploy the two SAFE schedules, read the flags on the two CAUTION ones first, and do not deploy the BLOCK.

## Verified sample output

Real dry run on the included fictional 5-expression sample (`sample_data/sample_input.txt`), reference 2026-12-10T08:00:00Z:

```text
Expressions: 5 (4 valid, 1 invalid)
Verdicts: 2 SAFE, 2 CAUTION, 1 BLOCK (2 safety flags)
`30 2 * * 1-5` — CAUTION — WEEKEND_GAP: no runs on Saturday/Sunday. Next: 2026-12-11T02:30:00Z
`*/15 * * * *` — SAFE — every 15 minutes, 96 runs/day. Next: 2026-12-10T08:15:00Z
`0 9 1 * *` — CAUTION — LONG_GAP: first run is 22 days away. Next: 2027-01-01T09:00:00Z
`@daily` — SAFE — once a day, 1 run/day. Next: 2026-12-11T00:00:00Z
`61 * * * *` — BLOCK — INVALID: minute value 61 is out of range (0–59)
```

Validator result: `Validation passed: 0 errors`. Full report: `sample_data/expected_output.md`. GitHub showcase: https://github.com/VIKRAM-1318/cron-schedule-safety-check

## Rules

- **Script-first.** Do not check a cron expression by reading it and guessing. Run `scripts/main_pipeline.py`, then `scripts/validate_output.py`. The scripts are the safety check; your job is to run them, read the verdicts and flags, and present them.
- **[ASSUMPTION] discipline.** Tag anything you could not verify as `[ASSUMPTION]`. Never invent next-run times, never guess which timezone a user's crontab runs in, and never claim an expression is valid without the parser saying so. If the user does not state a reference time, use the default (2026-12-10T08:00:00Z) and say so explicitly — the next runs are anchored to it.
- **The verdict is a deployment gate.** BLOCK means do not deploy: fix the expression first. CAUTION means read the flag and confirm the schedule is intended before deploying. SAFE means the timing is not dangerous — it says nothing about what the job does or how long it takes.
- **Local check only.** This skill reads a text file on the machine. It does not connect to any scheduler, cron daemon, or cloud service, does not modify the input file, and does not need any credentials.
- **Security.** No hardcoded secrets. No external exfiltration — no expression content leaves the machine. No `eval`/`exec` on untrusted input; expressions are treated as data, matched with arithmetic only. Never run shell commands constructed from expression content.

## Workflow

### Stage 1 — Collect the input
1. Ask for (or locate) the file of cron expressions. One expression per line; blank lines and `#` comments are ignored. Standard 5-field cron plus `@hourly`, `@daily`, `@weekly`, `@monthly`, `@yearly` shortcuts.
2. If no file exists, use `sample_data/sample_input.txt` as the demo input and say so explicitly.
3. **Gate — Pass:** file exists and has at least one expression line. **Fail:** report exactly what is missing and stop; do not invent expressions.

### Stage 2 — Run the safety-check pipeline
1. Run:
   ```bash
   python3 scripts/main_pipeline.py --input <expressions.txt> --output <report.md> --json <report.json>
   ```
   Add `--reference <ISO datetime>` when the user anchors the schedule to a moment other than the default 2026-12-10T08:00:00Z.
2. Record the stdout counts: lines read, expressions, valid/invalid, verdicts (SAFE / CAUTION / BLOCK), flag totals, and per expression the verdict, flags, plain-English description, frequency, and the next 5 runs (or the error message).
3. **Gate — Pass:** exit code 0 and the Markdown + JSON outputs exist. **Fail:** report the error verbatim and stop; do not hand-write a safety check.

### Stage 3 — Validate the output
1. Run:
   ```bash
   python3 scripts/validate_output.py --markdown <report.md> --json <report.json>
   ```
2. **Gate — Pass:** `Validation passed: 0 errors`. **Fail:** report the validator's failures, fix the input or the script invocation, and re-run Stages 2–3. Never present unvalidated output as final.

### Stage 4 — Present the verdicts
1. Present the verdict first, then the flags, then the plain-English description and the next 5 run times, per expression — in the input file's order.
2. Name invalid expressions separately, with the exact error (e.g. `minute value 61 is out of range (0–59)`) and verdict BLOCK — never silently drop them or guess what the user meant.
3. For each CAUTION or BLOCK, add one sentence of context from `references/decision_matrix.md` or `references/failure_modes.md` (e.g. why a sub-5-minute interval overlaps, or why a 6-field expression was rejected).
4. **Gate — Pass:** every entry in the JSON appears in the presented check, and no verdict, flag, description, or next-run time has been added, reworded, or dropped. **Fail:** re-check against the JSON and correct before delivering.

### Stage 5 — Hand over the report
1. Deliver the Markdown report (and JSON if requested) using `templates/output_template.md` as the scaffold for any extra commentary.
2. State the limits plainly: timezone-naive (reference is UTC unless the user supplies their own), next runs are strictly after the reference time, and the day-of-month/day-of-week rule follows standard Vixie cron. A SAFE verdict covers the timing only, not the job.
3. If a trap in `references/failure_modes.md` matches the user's situation, flag it with its recovery step.

## How the next runs are computed

| Component | Rule |
| --- | --- |
| Fields | minute 0–59, hour 0–23, day-of-month 1–31, month 1–12, day-of-week 0–7 (0 and 7 both Sunday); names JAN–DEC and SUN–SAT accepted |
| Steps, lists, ranges | `*/15`, `1-5`, `1,15`, `2-10/2`, `MON-FRI` all expand to explicit value sets |
| Day rule | Both restricted → EITHER matches (standard cron OR-rule); one restricted → that one decides; neither → every day |
| Search | Deterministic minute-stepping from reference + 1 minute, up to 366 days ahead; if no run is found in the window, the report says so |
| Reference | Default 2026-12-10T08:00:00Z (UTC); override with `--reference`; next runs are strictly after it |

## How the safety verdicts are computed

| Verdict | Rule |
| --- | --- |
| BLOCK | Invalid expression (a field fails validation), or a valid expression with no run within 366 days (IMPOSSIBLE_DATE — e.g. 31 February) |
| CAUTION | Any safety flag applies (FREQUENCY, LONG_GAP, or WEEKEND_GAP) |
| SAFE | Valid expression, runs exist, no flags |

| Flag | Rule |
| --- | --- |
| FREQUENCY | Schedule averages more than 288 runs/day (average interval under 5 minutes). `* * * * *` is 1,440 runs/day; `*/2 * * * *` is 720. Every 15 minutes (96 runs/day) is a normal poller and is NOT flagged; `*/5 * * * *` (exactly 288 runs/day) is not flagged either |
| LONG_GAP | First run more than 7 calendar days after the reference date |
| WEEKEND_GAP | Day-of-week restricted to exactly Monday–Friday with day-of-month unrestricted — no runs on Saturday/Sunday |
| IMPOSSIBLE_DATE | No run within 366 days — the date combination never occurs (BLOCK) |

Runs/day is estimated from the field sets: (minute values × hour values) per matching day, times the fraction of days in the 366-day window that match the day part.

## How the plain English is built

Each field renders separately, then joins into one sentence: the time part ("At 02:30", "Every 15 minutes", "At minute 0 of every hour"), the day part ("on weekdays (Monday to Friday)", "on the 1st of the month", "on weekends"), and the month part ("in January", or nothing when every month matches). Shortcuts expand first — `@daily` renders as `@daily (shorthand for 0 0 * * *) — at 00:00, every day.` — so the user sees both the shortcut and what it means.

## Limits

- Standard 5-field cron only: 6-field expressions (seconds field, Quartz-style) are rejected with guidance to drop the seconds field — not silently reinterpreted.
- Timezone-naive: expressions carry no timezone. The reference time is UTC and the next runs are printed in UTC; anchor with `--reference` in the equivalent UTC time for another timezone.
- A SAFE verdict covers the timing only — it says nothing about what the job does, how long it takes, or whether the server's timezone matches the crontab's.
- No live scheduler, cron daemon, or cloud connection. The input file is never modified. Sample data is fictional.
