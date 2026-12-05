# Undervisited Radar: Rank the Next Roblox Breakout

Entry for the make.fun bounty "Undervisited Radar: Rank the Next Roblox
Breakout" (slug
u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4, $500, deadline
2026-12-07 04:00 Beijing time).

## What it does

`main.py` (Python 3.13, standard library only) reads one snapshot JSON of
Roblox game records and writes a ranked shortlist of at most 10 eligible
games (total visits under 25,000) most likely to pass 100,000 visits within
the following 30 days. It reads `/input/<id>.in` and writes
`/output/<id>.out` in the grader; given file or directory arguments it works
on those instead, and with no arguments it reads one snapshot from stdin and
writes the answer to stdout. Output is `{"ranked": [...]}`; an empty list is
a valid answer for a week where nothing breaks out. The program is fully
deterministic (ties broken by game id, no randomness, no network).

## How it works

Fitted on the 12 public practice snapshots (2,325 eligible games, 68
breakouts). Three ideas, in order:

1. Robust extrapolation per game. A log-linear fit of the 14 daily visit
   counts, iteratively reweighted so a single-day spike cannot fake a trend
   (the fitted growth is capped at 1.30 per day). The extrapolated 30-day
   future divided by the visits still needed to reach 100,000 is the core
   signal. A late-spike flag catches games whose last day explodes while the
   trend is flat, and a largest-abrupt-jump feature penalises games with a
   one-day jump of several times (a spike that fades within days, not real
   growth).
2. New launches are scored separately. A game with fewer than 14 days of
   history is scored from its observed daily level times an expected
   multiplier that depends on the slope of its observed days: rising
   launches keep growing, steeply fading launches collapse. The multiplier
   buckets (0.42 / 1.4 / 0.56 / 1.82) are the practice-data expectations for
   each slope band.
3. A class-weighted logistic regression over 14 trajectory features
   (extrapolated future/need ratio, recent level, growth ratios, momentum,
   favorites share, session length, age, new-launch flags, spike flag,
   largest jump) gives each game a breakout probability. Fitted weights live
   in `model.json` next to `main.py`; if it is missing the program falls back
   to ranking by extrapolated future/need.

Week regime and list length. The platform regime is read off the median
second-half/first-half daily growth of established games: below 0.90 the
week is a no-breakout week and the answer is an empty list (the practice
no-breakout weeks sit at 0.857-0.878, quiet weeks at 0.936-1.026). Otherwise
the expected breakout count (3 quiet / 6 normal / 14 viral) feeds an
expected-DCG rule that picks the prefix length maximising expected score, so
quiet weeks get short lists and viral weeks get the full 10. Short lists are
favoured on borderline weeks because over-picking dilutes the score while
under-picking only forgoes extra hits.

## Files

- `main.py` - the entry program (stdlib only)
- `model.json` - fitted logistic-regression weights and standardisation
  constants (text data file, trained on the 12 public practice snapshots)
- `LICENSE` - MIT
- `README.md` - this file

## Validation (local, kit checker)

Run on the 13 public examples with the kit checker
(`node examples/reference/checker/pack/main.ts <input> <reference>
<answer>`), each case under 0.08 s (cap 2 s), byte-identical outputs on
repeat runs:

| case | kind | breakouts | picks | hits | score | bar 0.4 |
|------|------|-----------|--------|------|-------|---------|
| ex1  | example | 1 | 1 | 1 | 1.000 | pass |
| p01  | quiet | 2 | 3 | 1 | 0.235 | fail |
| p02  | quiet | 2 | 3 | 1 | 0.296 | fail |
| p03  | quiet | 3 | 3 | 2 | 0.704 | pass |
| p04  | normal | 5 | 6 | 2 | 0.342 | fail |
| p05  | quiet | 4 | 3 | 2 | 0.637 | pass |
| p06  | normal | 7 | 6 | 2 | 0.381 | fail |
| p07  | viral | 15 | 10 | 5 | 0.492 | pass |
| p08  | viral | 14 | 10 | 9 | 0.922 | pass |
| p09  | viral | 16 | 10 | 7 | 0.637 | pass |
| p10  | none | 0 | 0 | 0 | 1.000 | pass |
| p11  | none | 0 | 0 | 0 | 1.000 | pass |
| p12  | none | 0 | 0 | 0 | 1.000 | pass |

Dev total: 68/100 (ex1 4 points + 8 per practice case at bar 0.4).
Leave-one-snapshot-out cross-validation of the same procedure: 72/96 on the
12 practice snapshots at bar 0.4, 12/12 at bar 0.2. The same 68/100 is
confirmed by the kit's own grader (`node cli/makefun.mjs grade-local --kit .
--bot <repo> --driver process`: score 68, 9 of 13 tests passed, compressed
size 4,459.9 bytes). `makefun check` on the repository passes every check it
can run here (5 passed, 0 failed); the transcript checks are skipped locally
and run at submission.

Known limits, measured on the practice set: a few breakouts are flat at the
snapshot and start rising only afterwards, which nothing in the snapshot
shows (the rules say so too); new launches that break out do so with future
multipliers from 3x to over 100x, so their ranking is inherently noisy;
quiet weeks have only 2-4 breakouts among about 200 eligible games, so a
single missed rank-1 pick costs a lot.

## Run it

    python3 main.py examples/input/p01.in /tmp/p01.out

or, as the grader does, with `/input` and `/output` directories mounted:

    python3 main.py

## To submit

This repository is ready to submit as-is (public, MIT licence, main.py at
the root, 4 files, 4,459.9 bytes compressed), but the competition requires
sealed recordings of the build sessions for prize eligibility: an entry
submitted without one is ranked but takes no prize. To make a
prize-eligible entry, rebuild it in a fresh session under `makefun record`
(started from inside the unpacked kit before the agent writes any code),
then submit with the recording id before the deadline, 2026-12-07 04:00
Beijing time.
