# Decision matrix — Cron Schedule Safety Check

Senior heuristics for reading a checked cron schedule. The
plain-English sentence is a rendering of the fields, not a promise
about the scheduler that will run it — use these rules to decide what
the safety verdict means before deploying the job.

## Safety verdicts and flags

Every expression gets one verdict — SAFE, CAUTION, or BLOCK — plus
zero or more safety flags. The verdict is a deployment gate, not a
vibe: BLOCK means do not deploy, CAUTION means deploy only after
reading the flag, SAFE means the schedule itself has no trap the
checker can see.

- **Verdict rules.** BLOCK only for an invalid expression (a field
  fails validation) or an impossible date (valid fields, no run
  within 366 days — the IMPOSSIBLE_DATE flag). CAUTION when any
  other flag applies. Otherwise SAFE. A valid expression with runs
  is never BLOCK for frequency alone — a 1-minute poller is
  dangerous, not impossible, so it is CAUTION.
- **FREQUENCY — flag when the schedule averages more than 288
  runs/day, i.e. an average interval under 5 minutes.** Runs/day is
  estimated from the field sets: (minute values x hour values) per
  matching day, times the fraction of days in the 366-day window
  that match the day part. `* * * * *` is 1,440 runs/day and gets
  the explicit message "runs every minute (1,440 runs/day)".
  `*/2 * * * *` is 720 runs/day and is flagged. The boundary is
  strict: `*/5 * * * *` is exactly 288 runs/day (a 5-minute
  interval) and is NOT flagged.
- **Every 15 minutes is a normal poller — do NOT flag it.**
  `*/15 * * * *` is 96 runs/day. Flagging it would train users to
  ignore the checker. The threshold exists to catch overlapping
  jobs, not busy ones: below 5 minutes, a job that takes longer
  than its interval starts a second copy while the first is still
  running, and the fix is idempotency (or a lock), not a slower
  schedule.
- **LONG_GAP — flag when the first run is more than 7 calendar
  days away.** Measured in calendar days from the reference date to
  the first run's date, not in hours. `0 9 1 * *` from 10 Dec 2026
  first runs 1 Jan 2027 — 22 days away — and is flagged. A monthly
  job is not wrong, but a first run 3 weeks out is almost always a
  surprise: the user who "just deployed" a monthly report usually
  expects it this week.
- **WEEKEND_GAP — flag weekday-only schedules.** Day-of-week
  restricted to exactly Monday–Friday (1-5) with day-of-month
  unrestricted means no runs on Saturday/Sunday. The flag applies
  only when day-of-month is free: if both day fields are
  restricted, the OR-rule can still fire a run on a weekend date,
  so the checker does not claim a weekend gap it cannot prove.
  `30 2 * * 1-5` from Thu 10 Dec 2026 first runs Fri 11 Dec — 1
  day away, so no LONG_GAP — but it gets WEEKEND_GAP, because the
  next run after Friday is Monday 14 Dec.
- **IMPOSSIBLE_DATE — a BLOCK, not a warning.** `0 0 31 2 *`
  (31 February) parses as valid fields but never matches a real
  date, so the report says "no run within 366 days". That is a
  schedule that will never fire, and deploying it is silently
  losing the job — hence BLOCK, the same verdict as an invalid
  expression.
- **Flags stack; the verdict does not.** An expression can carry
  several flags at once (FREQUENCY + LONG_GAP, for example) and is
  still one CAUTION. Read every flag — fixing one does not clear
  the others.
- **The checker cannot see the job, only the schedule.** A SAFE
  verdict means the timing is not dangerous; it says nothing about
  what the job does, how long it takes, or whether the server's
  timezone matches the crontab's. A 02:30 job that takes 6 hours
  is SAFE by the schedule and still a bad idea — flag job duration
  as `[ASSUMPTION]` until the user states it.

## The day-of-month vs day-of-week OR-rule

- **Both restricted means EITHER, not BOTH.** `0 0 1 * 0` runs on the
  1st of the month AND every Sunday. This is the single most
  misread rule in cron: most people read it as "the 1st, if it is a
  Sunday". It is not. Verified in the edge-case run: the next runs
  after 2026-12-10 are 13 Dec (Sunday), 20 Dec (Sunday), 27 Dec
  (Sunday), 1 Jan (the 1st), 3 Jan (Sunday).
- **If only one day field is restricted, that one decides.** `30 2 * *
  1-5` restricts only the weekday, so it runs Monday–Friday
  regardless of the date. `0 9 1 * *` restricts only the date, so it
  runs on the 1st whatever weekday that is.
- **If the user wanted AND, they need a different mechanism.** Cron
  has no AND for these two fields. A "first Monday of the month" job
  needs either a wrapper script that checks the date, or a scheduler
  with richer expressions. Flag it as `[ASSUMPTION]` if the user
  claims their cron does AND — standard cron does not.

## Shortcuts hide the schedule

- **`@weekly` is Sunday midnight, not Monday.** `@daily` is midnight,
  `@monthly` is the 1st at midnight, `@yearly` is 1 January at
  midnight. The skill expands every shortcut in the output so the
  user sees the real fields — trust the expansion, not the name.
- **A shortcut and its expansion are the same schedule.** If a user
  edits `@daily` into `0 0 * * *` and the next runs change, the
  scheduler is not standard cron — say so rather than re-explaining
  the fields.

## Next runs vs the reference time

- **Next runs are strictly after the reference time.** A job at
  02:30 with a reference of 08:00 does not run "today" — its next
  run is tomorrow (or Monday, if it is a weekday job). The sample
  shows this: the weekday 02:30 job's next run is Friday 11 Dec,
  not Thursday 10 Dec.
- **The reference time is the anchor, not the timezone.** All times
  are UTC unless the user supplies their own `--reference`. If a job
  "runs at 02:30" but the server is in IST, the crontab's 02:30 is
  the server's local time — the explainer's UTC times are the
  schedule, not the server clock. Confirm the server timezone before
  deploying, and tag the timezone as `[ASSUMPTION]` until confirmed.

## Steps, lists, and ranges

- **`*/15` means every 15 minutes from minute 0** — 00, 15, 30, 45.
  `2/15` would mean 02, 17, 32, 47. The starting point matters and
  the skill shows it in the next-run list; read the list, not the
  step alone.
- **A list is exact.** `1,15` runs on the 1st and 15th only — not
  "roughly twice a month". If a user wanted "every two weeks", a
  list of two dates is not that; a step or a wrapper is.
- **Ranges are inclusive.** `1-5` in the weekday field is Monday
  through Friday, all five days. `MON-FRI` is the same set — names
  and numbers are interchangeable, and the skill normalises them.

## When the explanation is wrong

- **Non-standard cron dialects.** Quartz (6 fields, seconds first),
  systemd timers, and cloud schedulers (AWS EventBridge, GCP Cloud
  Scheduler) have different field orders and rules. This skill
  rejects 6-field expressions outright rather than misreading them.
  If the user's scheduler is not Vixie cron, treat the explanation
  as `[ASSUMPTION]` until the dialect is confirmed.
- **Impossible dates are a BLOCK.** `0 0 31 2 *` (31 February) parses as valid
  fields but never matches a real date. The report says "no run
  within 366 days" and assigns verdict BLOCK with the
  IMPOSSIBLE_DATE flag — that is the correct answer, not a bug. Do not
  invent a run date for it.
- **Daylight saving time.** Cron is timezone-naive here and most
  cron daemons run in local time, so a job scheduled at 02:30 may
  run twice or not at all on DST transition days. The explainer
  cannot see the server's DST rules — flag DST behaviour as
  `[ASSUMPTION]` for any job scheduled between 00:00 and 03:00.
