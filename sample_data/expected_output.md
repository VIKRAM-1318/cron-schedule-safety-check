# Expected output — verified dry run

Command run:

```bash
python3 scripts/main_pipeline.py --input sample_data/sample_input.txt --output /tmp/cron-report.md --json /tmp/cron-report.json
```

Validator: `python3 scripts/validate_output.py --markdown /tmp/cron-report.md --json /tmp/cron-report.json` — `Validation passed: 0 errors`.

Sample data is fictional (invented schedules for a made-up nightly backup job, a made-up metrics poller, and a made-up monthly report). Real dry-run output follows verbatim:

# Cron Schedule Safety Check

Fictional sample data — no real service, customer, or production data. Local safety check only; the input file was not modified and no data left the machine.

- Reference time (UTC): 2026-12-10T08:00:00Z — next runs are strictly after this time, in UTC
- Lines read: 8
- Expressions checked: 5 (4 valid, 1 invalid)
- Verdicts: 2 SAFE, 2 CAUTION, 1 BLOCK (2 safety flag(s) in total)
- Skipped (blank / comment lines): 3

## Results

### Line 4: `30 2 * * 1-5`

- **Verdict:** CAUTION
- **Plain English:** At 02:30, on weekdays (Monday to Friday).
- **Frequency:** ≈0.72 runs/day (about 5 runs a week)
- **Safety flags:**

  - WEEKEND_GAP: no runs on Saturday/Sunday — a weekday-only schedule

- **Next 5 runs (UTC):**

  - 2026-12-11T02:30:00Z
  - 2026-12-14T02:30:00Z
  - 2026-12-15T02:30:00Z
  - 2026-12-16T02:30:00Z
  - 2026-12-17T02:30:00Z


### Line 5: `*/15 * * * *`

- **Verdict:** SAFE
- **Plain English:** Every 15 minutes, every day.
- **Frequency:** every 15 minutes — 96 runs/day
- **Safety flags:** none
- **Next 5 runs (UTC):**

  - 2026-12-10T08:15:00Z
  - 2026-12-10T08:30:00Z
  - 2026-12-10T08:45:00Z
  - 2026-12-10T09:00:00Z
  - 2026-12-10T09:15:00Z


### Line 6: `0 9 1 * *`

- **Verdict:** CAUTION
- **Plain English:** At 09:00, on the 1st of the month.
- **Frequency:** ≈0.03 runs/day (about once a month)
- **Safety flags:**

  - LONG_GAP: first run is 22 days away — check that is intended

- **Next 5 runs (UTC):**

  - 2027-01-01T09:00:00Z
  - 2027-02-01T09:00:00Z
  - 2027-03-01T09:00:00Z
  - 2027-04-01T09:00:00Z
  - 2027-05-01T09:00:00Z


### Line 7: `@daily`

- **Verdict:** SAFE
- **Shortcut:** `@daily` → `0 0 * * *`
- **Plain English:** @daily (shorthand for `0 0 * * *`) — at 00:00, every day.
- **Frequency:** ≈1 run/day
- **Safety flags:** none
- **Next 5 runs (UTC):**

  - 2026-12-11T00:00:00Z
  - 2026-12-12T00:00:00Z
  - 2026-12-13T00:00:00Z
  - 2026-12-14T00:00:00Z
  - 2026-12-15T00:00:00Z


### Line 8: `61 * * * *`

- **Verdict:** BLOCK
- **Invalid:** minute value 61 is out of range (0–59)

## Notes

- Verdict rules: BLOCK only for an invalid expression or an impossible date (no run within 366 days); CAUTION when any safety flag applies; otherwise SAFE.
- Frequency is flagged only when the schedule averages more than 288 runs/day (under 5 minutes between runs). Every 15 minutes (96 runs/day) is a normal poller and is not flagged.
- Day-of-month vs day-of-week follows standard cron: when both fields are restricted, a date runs when EITHER matches; when only one is restricted, that one decides.
- Day-of-week 0 and 7 both mean Sunday.
- Expressions are timezone-naive: the reference time is UTC and the next runs are printed in UTC. Re-run with --reference in your own timezone's equivalent UTC time to anchor the schedule to it.
