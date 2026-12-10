# Cron Schedule Safety Check

**Free skill** · by Vikram R · [Agensi creator profile](https://www.agensi.io/creators/agensi-io-creators-vikram-r) · [LinkedIn](https://www.linkedin.com/in/vikram1318) · [GitHub](https://github.com/VIKRAM-1318)

Paste a cron schedule and get a safety verdict — dangerous frequencies, impossible dates, weekend gaps, and the next 5 runs — before a bad schedule pages you at 3am.

**Every developer has done this:** open a crontab, read `30 2 * * 1-5`, and guess. Is that 2:30 AM on weekdays, or the 30th minute of the 2nd hour on the 1st through 5th of the month? (It's the first — but the field order is easy to misread, and the cost of guessing wrong is a backup that runs on Saturday, or a report that never runs at all.) This skill removes the guess: it validates every field, renders the schedule as one plain sentence, lists the next 5 actual run times — and then goes one step further and tells you whether the schedule is safe to deploy.

## Before / after — the sample run

**Before — the included fictional 5-expression sample:**

```text
30 2 * * 1-5
*/15 * * * *
0 9 1 * *
@daily
61 * * * *
```

**After — the actual dry-run output (reference 2026-12-10T08:00:00Z, UTC):**

```text
Expressions: 5 (4 valid, 1 invalid)
Verdicts: 2 SAFE, 2 CAUTION, 1 BLOCK (2 safety flags)
`30 2 * * 1-5` — CAUTION — WEEKEND_GAP: no runs on Saturday/Sunday.
  At 02:30, on weekdays (Monday to Friday).
  Next: 2026-12-11T02:30:00Z, 2026-12-14T02:30:00Z, 2026-12-15T02:30:00Z,
        2026-12-16T02:30:00Z, 2026-12-17T02:30:00Z
`*/15 * * * *` — SAFE — every 15 minutes, 96 runs/day.
  Next: 2026-12-10T08:15:00Z, 08:30, 08:45, 09:00, 09:15
`0 9 1 * *` — CAUTION — LONG_GAP: first run is 22 days away.
  At 09:00, on the 1st of the month.
  Next: 2027-01-01T09:00:00Z, 2027-02-01T09:00:00Z, 2027-03-01T09:00:00Z,
        2027-04-01T09:00:00Z, 2027-05-01T09:00:00Z
`@daily` — SAFE — once a day, 1 run/day.
  Next: 2026-12-11T00:00:00Z … 2026-12-15T00:00:00Z
`61 * * * *` — BLOCK — INVALID: minute value 61 is out of range (0–59)
```

Validator result: `Validation passed: 0 errors`. Full report: `sample_data/expected_output.md`.

The surprise in the sample: the weekday 02:30 job's next run is Friday 11 December, not Thursday 10 December — the reference time is already 08:00, so today's 02:30 slot has passed, and the next run skips the weekend entirely. The monthly 1st job does not run again until 1 January 2027 — 22 days away. Reading the expression alone hides both facts; the verdict and the next-run list show them.

## The problem

Cron expressions are write-only, and the failures are silent:

1. **Field order is easy to misread** — minute and hour swap silently, and `30 2` vs `2 30` is a 28-hour difference.
2. **The day-of-month/day-of-week rule is a trap** — when both fields are restricted, standard cron runs when EITHER matches, not both. `0 0 1 * 0` runs on the 1st of the month AND every Sunday.
3. **Shortcuts hide the schedule** — `@daily` is obvious, but `@weekly` (Sunday midnight) surprises people who expected Monday.
4. **Invalid values fail silently** — a scheduler may reject `61 * * * *` at install time or ignore it; either way, nobody tells you in plain English.
5. **"When does it run next?" has no obvious answer** — you have to simulate the calendar in your head, including weekends and month boundaries.
6. **Dangerous frequencies look innocent** — `* * * * *` is 1,440 runs a day, and a job that takes 3 minutes will overlap itself within the hour.
7. **Impossible dates never fire** — `0 0 31 2 *` (31 February) passes validation and then silently never runs.

Each one is cheap to catch before the job is scheduled, and expensive to debug after a missed backup, a 3am page, or a report that fired at the wrong hour. This skill checks the schedule before anyone deploys it.

## How it works

Script-first, stdlib-only, no external service:

1. You supply any text file of cron expressions, one per line. Blank lines and `#` comments are ignored. Standard 5-field cron plus `@hourly`, `@daily`, `@weekly`, `@monthly`, `@yearly` shortcuts.
2. `scripts/main_pipeline.py` validates every field (ranges, steps, lists, ranges, names like JAN/MON), renders each expression in plain English, and computes the next 5 run times from a fixed reference datetime (default 2026-12-10T08:00:00Z, UTC) by deterministic minute-stepping, up to 366 days ahead. Invalid expressions get a clear per-line error and never crash the run.
3. The same script assigns a safety verdict to every expression — SAFE, CAUTION, or BLOCK — with concrete flags: FREQUENCY when the schedule averages more than 288 runs/day (under a 5-minute interval; every 15 minutes, 96 runs/day, is a normal poller and is not flagged), LONG_GAP when the first run is more than 7 days away, WEEKEND_GAP for weekday-only schedules with no weekend runs, and IMPOSSIBLE_DATE when no run exists within 366 days. BLOCK applies only to invalid expressions and impossible dates; CAUTION when any flag applies; otherwise SAFE.
4. `scripts/validate_output.py` checks the output: schema, counts, descriptions present, next runs strictly increasing and after the reference, every next run re-checked against the cron fields independently — and every verdict, flag, and runs-per-day estimate re-derived from the re-parsed expression.
5. You get the verdict first, then the plain-English sentence, then the next 5 run times, then the invalid expressions with their exact errors.

No data leaves your machine. No credentials. The input file is never modified.

## File tree

```text
cron-schedule-safety-check/
├── SKILL.md                        # Skill definition (frontmatter + gated workflow)
├── README.md                       # This file
├── CHANGELOG.md
├── LICENSE                         # MIT
├── requirements.txt                # Stdlib only — no third-party deps
├── listing-sheet.md                # Marketplace listing copy
├── linkedin-post-draft.md          # LinkedIn draft for this skill
├── scripts/
│   ├── main_pipeline.py            # The safety checker (CLI, argparse)
│   └── validate_output.py          # Output validator (CLI, argparse)
├── references/
│   ├── decision_matrix.md          # Senior heuristics / trade-off rules
│   └── failure_modes.md            # Common traps & recovery
├── templates/
│   └── output_template.md          # Safety-check report scaffold
├── sample_data/
│   ├── sample_input.txt            # Fictional sample (5 expressions, 1 invalid)
│   └── expected_output.md          # Verified dry-run output
├── github-showcase/
│   └── README.md                   # Public showcase README
└── cron-schedule-safety-check.zip  # Clean package
```

## Quick start

```bash
python3 scripts/main_pipeline.py --input sample_data/sample_input.txt --output /tmp/cron-report.md
python3 scripts/validate_output.py --markdown /tmp/cron-report.md --json /tmp/cron-report.json
```

Anchor the next runs to a different moment with `--reference`, e.g. `--reference 2027-01-01T00:00:00Z`.

## Verified sample output

Real dry run on the fictional sample (5 expressions), 2026-12-10, reference 2026-12-10T08:00:00Z:

```text
Expressions: 5 (4 valid, 1 invalid)
Verdicts: 2 SAFE, 2 CAUTION, 1 BLOCK (2 safety flags)
`30 2 * * 1-5` — CAUTION — WEEKEND_GAP: no runs on Saturday/Sunday. Next: 2026-12-11T02:30:00Z
`*/15 * * * *` — SAFE — every 15 minutes, 96 runs/day. Next: 2026-12-10T08:15:00Z
`0 9 1 * *` — CAUTION — LONG_GAP: first run is 22 days away. Next: 2027-01-01T09:00:00Z
`@daily` — SAFE — once a day, 1 run/day. Next: 2026-12-11T00:00:00Z
`61 * * * *` — BLOCK — INVALID: minute value 61 is out of range (0–59)
```

Validator result: `Validation passed: 0 errors`. Full report: `sample_data/expected_output.md`.

## Limits

- Standard 5-field cron only: 6-field expressions (seconds field, Quartz-style) are rejected with guidance to drop the seconds field — not silently reinterpreted.
- Timezone-naive: expressions carry no timezone. The reference time is UTC and the next runs are printed in UTC; anchor with `--reference` in the equivalent UTC time for another timezone.
- A SAFE verdict means the timing is not dangerous — it says nothing about what the job does or how long it takes. A 02:30 job that takes 6 hours is SAFE by the schedule and still a bad idea.
- No live scheduler, cron daemon, or cloud connection. The input file is never modified. Sample data is fictional.
