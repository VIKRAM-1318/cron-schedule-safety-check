# Failure modes — Cron Schedule Safety Check

Common traps when checking real cron schedules, and how to recover
from each. Each mode names the safety verdict and flag the checker
assigns, so a CAUTION or BLOCK in the report maps straight to a fix.

## 1. `* * * * *` — the every-minute job

**Symptom:** a job the user thought ran hourly is hammering a
service every minute; the checker assigns verdict CAUTION with the
FREQUENCY flag — "runs every minute (1,440 runs/day) — check the
job is idempotent: a slow job will overlap itself".

**Cause:** all five fields are `*`. Every field unrestricted means
every minute matches.

**Recovery:** show the next 5 runs — they will be one minute apart,
which makes the problem visible immediately. The fix is to restrict
the minute field (e.g. `0 * * * *` for hourly). Do not edit the
user's crontab yourself; explain and let them change it.

## 2. 6-field expressions rejected (seconds field)

**Symptom:** an expression like `0 0 * * * *` is reported invalid
with "6 fields — this skill handles standard 5-field cron only".

**Cause:** Quartz and some schedulers put a seconds field first.
Standard Vixie cron has no seconds field.

**Recovery:** drop the seconds field and re-run — `0 0 * * * *`
becomes `0 * * * *` (if the seconds value was 0) only when the
seconds field is the leading one. If the user is unsure which field
is seconds, ask which scheduler they use; do not guess the field
order.

## 3. Feb 30 / Feb 31 — impossible dates

**Symptom:** a valid-looking expression like `0 0 31 2 *` reports
"no run within 366 days of the reference time" and gets verdict
BLOCK with the IMPOSSIBLE_DATE flag.

**Cause:** the day-of-month never occurs in the restricted month.
The fields are individually valid; the combination never matches a
real date.

**Recovery:** this is the correct answer, not a bug. Point the user
at the month/day combination and suggest the intended date (e.g. the
last day of February needs a wrapper script — cron has no
"last day of month" in the 5-field form).

## 4. Day-of-month AND day-of-week assumed

**Symptom:** the user expects `0 0 1 * 0` to run only when the 1st
is a Sunday, but the next-run list shows every Sunday plus the 1st.

**Cause:** standard cron uses OR when both day fields are
restricted, not AND.

**Recovery:** show the next-run list — the Sundays between the 1sts
are the proof. If the user genuinely needs AND ("the 1st, only if
it is a Sunday"), they need a wrapper script that checks the date,
or a scheduler with richer expressions.

## 5. Timezone confusion

**Symptom:** the next runs are correct in UTC but the user expected
their local time — a 02:30 job shows 02:30 UTC while their server
runs on IST.

**Cause:** cron expressions are timezone-naive. The explainer
anchors to UTC unless `--reference` is supplied.

**Recovery:** re-run with `--reference` set to the equivalent UTC
time of the user's local moment, and state the timezone explicitly
in the report. Never silently convert — say which timezone the
times are in.

## 6. `@weekly` is Sunday, not Monday

**Symptom:** a weekly report the user expected on Monday arrives on
Sunday night.

**Cause:** `@weekly` expands to `0 0 * * 0` — Sunday at midnight.

**Recovery:** the skill expands the shortcut in the output, so the
Sunday is visible. If Monday is intended, the expression is
`0 0 * * 1`.

## 7. A job that "never runs"

**Symptom:** the user insists a job should have run, but the
next-run list starts days away — or reports no run in the window.

**Cause:** usually the reference time has already passed today's
slot (next run is tomorrow), or the month/day combination is
impossible (see mode 3), or the weekday restriction excludes today
(a weekday job checked on a Saturday).

**Recovery:** read the next-run list with the user, one run at a
time, against the calendar. The list is the evidence; do not argue
from the expression alone.

## 8. Every-minute jobs overlapping themselves (FREQUENCY — CAUTION)

**Symptom:** a job that takes 3 minutes to run is scheduled every
minute (`* * * * *`, 1,440 runs/day) or every 2 minutes (`*/2 * *
* *`, 720 runs/day). After a few hours there are dozens of copies
running at once, hammering the same database or API, and the
on-call page fires at 3am.

**Cause:** the schedule's interval is shorter than the job's
runtime. Cron does not wait for the previous run to finish — it
starts a new one on schedule regardless.

**Recovery:** the checker flags FREQUENCY (more than 288 runs/day,
i.e. under a 5-minute interval) with the message "check the job is
idempotent: a slow job will overlap itself". The fix is one of:
make the job idempotent so overlapping copies are harmless, add a
lock (e.g. `flock`) so a second copy exits instead of running, or
slow the schedule down. Do not just widen the interval and assume
the overlap is gone — verify the job's runtime first.

## 9. Weekend-gap surprises (WEEKEND_GAP — CAUTION)

**Symptom:** an alert fires on Saturday because a backup or a
health-check did not run — the job is weekday-only (`30 2 * *
1-5`), and nobody noticed the weekend hole until something broke
on a Saturday.

**Cause:** the weekday restriction is easy to read as "every day"
when scanning a crontab. The next run after Friday 02:30 is Monday
02:30, not Saturday.

**Recovery:** the checker flags WEEKEND_GAP ("no runs on
Saturday/Sunday — a weekday-only schedule") on any schedule whose
day-of-week is exactly Monday–Friday with day-of-month free. Show
the next-5 list — the Friday-to-Monday jump is the proof. If the
job genuinely must run every day, the expression is `30 2 * * *`;
if weekends are intentionally quiet, confirm that with the user and
note it, so the Saturday alert is expected, not a surprise.

## 10. Monthly jobs whose first run is weeks away (LONG_GAP — CAUTION)

**Symptom:** a monthly report is deployed on 10 December and the
user expects it "this week" — but `0 9 1 * *` first runs on
1 January 2027, 22 days away, and the silence until then looks
like a broken job.

**Cause:** monthly schedules only fire on one day a month, so
deploying mid-month means a long wait for the first run. Nothing
is broken; the calendar is just far away.

**Recovery:** the checker flags LONG_GAP ("first run is 22 days
away — check that is intended") whenever the first run is more
than 7 days out. Read the first run date with the user and ask:
is 1 January the intended first run, or did they want a run this
week? If they want a run sooner, schedule a one-off run manually —
do not change the monthly expression to force it.

## 11. Impossible dates — Feb 30 and friends (IMPOSSIBLE_DATE — BLOCK)

**Symptom:** a job like `0 0 30 2 *` (30 February) or `0 0 31 2 *`
(31 February) is deployed and never fires. No error, no page —
just silence, forever.

**Cause:** the fields are individually valid (30 is a legal
day-of-month, 2 is a legal month), so the expression passes
validation — but the combination never matches a real date.

**Recovery:** the checker treats this as a BLOCK, not a warning:
verdict BLOCK with the IMPOSSIBLE_DATE flag ("no run within 366
days — the date combination never occurs"). The fix is to pick a
date that exists (28 February, or the 1st of March), or use a
wrapper script for "last day of February" — cron has no "last day
of month" in the 5-field form. Do not deploy a BLOCK verdict; fix
the expression first. (See also mode 3.)
