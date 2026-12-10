# Changelog

## v1.0.0 — 2026-12-10

Initial release.

- Renamed from "Cron Expression Explainer" before first submission: Agensi already lists 4 cron explainers, including an exact-name duplicate "Cron Expression Explainer" ($1), so the skill was reframed as a safety checker under the new name "Cron Schedule Safety Check". Same v1.0.0 — the old name was never submitted.
- Cron schedule safety check: validate a standard 5-field cron expression (ranges, steps, lists, ranges, JAN–DEC / SUN–SAT names), render it in plain English, compute the next 5 run times from a fixed reference datetime by deterministic minute-stepping (up to 366 days ahead), and assign a SAFE / CAUTION / BLOCK verdict with concrete safety flags.
- Safety flags: FREQUENCY (averages more than 288 runs/day — under a 5-minute interval; every 15 minutes, 96 runs/day, is not flagged), LONG_GAP (first run more than 7 days away), WEEKEND_GAP (weekday-only, no weekend runs), IMPOSSIBLE_DATE (no run within 366 days — a BLOCK, e.g. 31 February). Verdict rules: BLOCK only for invalid or impossible-date; CAUTION when any flag applies; otherwise SAFE.
- Supports @hourly / @daily / @weekly / @monthly / @yearly shortcuts, expanded and shown alongside the plain-English rendering.
- Standard day-of-month vs day-of-week OR-rule: both restricted means EITHER matches; one restricted means that one decides.
- Invalid expressions produce a clear per-line error (e.g. `minute value 61 is out of range (0–59)`) and never crash the run; 6-field (seconds) expressions are rejected with guidance.
- Script-first pipeline: `scripts/main_pipeline.py` (Markdown + JSON output, deterministic) and `scripts/validate_output.py` (schema, count consistency, descriptions present, next runs re-checked against the cron fields, strictly increasing and after the reference — plus verdicts, flag codes/messages, and runs-per-day re-derived from the re-parsed expression).
- Fictional sample data (5 expressions, 1 invalid) with a verified dry run: 5 expressions, 4 valid, 1 invalid; verdicts 2 SAFE, 2 CAUTION, 1 BLOCK, 2 safety flags (WEEKEND_GAP on the weekday 02:30 job, LONG_GAP of 22 days on the monthly 1st job); weekday 02:30 job next runs 2026-12-11 → 2026-12-17, every-15-minutes job next run 2026-12-10T08:15:00Z (96 runs/day, SAFE), monthly 1st job next run 2027-01-01T09:00:00Z, @daily next run 2026-12-11T00:00:00Z; validator 0 errors.
- References (`decision_matrix.md`, `failure_modes.md`), output template, listing sheet, LinkedIn draft, and GitHub showcase README.
