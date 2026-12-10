# Cron Schedule Safety Check

> Source file: [fill in — expressions filename and source]
> Checked by: cron-schedule-safety-check v1.0.0
> Reference time (UTC): [YYYY-MM-DDTHH:MM:SSZ]
> Date: [YYYY-MM-DD]

## Summary

- Reference time (UTC): [YYYY-MM-DDTHH:MM:SSZ] — next runs are strictly after this time, in UTC
- Lines read: [N]
- Expressions checked: [N] ([N] valid, [N] invalid)
- Verdicts: [N] SAFE, [N] CAUTION, [N] BLOCK ([N] safety flag(s) in total)
- Skipped (blank / comment lines): [N]

## Results

### Line [N]: `[expression]`

- **Verdict:** [SAFE / CAUTION / BLOCK]
- **Shortcut:** `[shortcut]` → `[expanded expression]` (only when a @ shortcut was used)
- **Plain English:** [One plain sentence naming the exact schedule]
- **Frequency:** [e.g. every 15 minutes — 96 runs/day]
- **Safety flags:** [none, or one line per flag: CODE: message]
- **Next [N] runs (UTC):**

  - [YYYY-MM-DDTHH:MM:SSZ]
  - [YYYY-MM-DDTHH:MM:SSZ]

### Line [N]: `[invalid expression]`

- **Verdict:** BLOCK
- **Invalid:** [exact error message, e.g. minute value 61 is out of range (0–59)]

## Notes

- Verdict rules: BLOCK only for an invalid expression or an impossible date (no run within 366 days); CAUTION when any safety flag applies; otherwise SAFE.
- Frequency is flagged only when the schedule averages more than 288 runs/day (under 5 minutes between runs). Every 15 minutes (96 runs/day) is a normal poller and is not flagged.
- Day-of-month vs day-of-week follows standard cron: when both fields are restricted, a date runs when EITHER matches; when only one is restricted, that one decides.
- Day-of-week 0 and 7 both mean Sunday.
- Expressions are timezone-naive: the reference time is UTC and the next runs are printed in UTC. Re-run with --reference in your own timezone's equivalent UTC time to anchor the schedule to it.
- [ASSUMPTION] [Any unverified input, e.g. the server timezone the crontab actually runs in.]
