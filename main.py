#!/usr/bin/env python3
"""Undervisited Radar: rank the next Roblox breakout.

Reads one snapshot JSON (games with 14 daily visit counts) and writes a
ranked shortlist of eligible games (visits < 25,000) most likely to pass
100,000 visits within the following 30 days.

Method (fitted on the 12 public practice snapshots, 2,325 eligible games):
  - robust log-linear extrapolation of each game's daily visits (iteratively
    reweighted, so a single-day spike cannot fake a trend), with a late-spike
    flag for games whose last day explodes while the trend is flat;
  - new launches (fewer than 14 days of history) are scored from their
    observed daily level times an expected multiplier that depends on the
    slope of their observed days (rising launches keep growing, fading
    launches collapse);
  - a class-weighted logistic regression over 14 trajectory features
    (extrapolated future/need ratio, recent level, growth ratios, momentum,
    favorites share, session length, age, new-launch flags, spike flag,
    largest abrupt single-day jump) gives each game a breakout probability;
  - the platform regime is read off the median second-half/first-half
    growth of established games: below 0.90 the week is a no-breakout week
    and the answer is an empty list; otherwise the expected breakout count
    (3 quiet / 6 normal / 14 viral) feeds an expected-DCG rule that picks
    the prefix length maximising expected score, so quiet weeks get short
    lists and viral weeks get the full 10.

Input/output: the grader mounts one case at /input/<id>.in and takes the
answer from /output/<id>.out (the process driver stands in for those mounts
with MAKEFUN_INPUT_DIR / MAKEFUN_OUTPUT_DIR, which are honoured too); with
file or directory arguments the program works on those instead; with no
arguments it reads one snapshot from stdin and writes the answer to stdout.

Stdlib only, deterministic (ties broken by game id), no network, no random
numbers. Fitted weights live in model.json next to this file; if it is
missing the program falls back to ranking by extrapolated future/need.
"""

import json
import math
import os
import statistics
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ELIGIBLE_MAX_VISITS = 25000
TARGET_VISITS = 100000
MAX_PICKS = 10

# Expected future multiplier for a new launch, by the slope of its observed
# days (last observed day / first observed day). Fitted on practice data:
# rising launches keep growing, steeply fading launches collapse.
def _emult(slope):
    if slope < 0.8:
        return 0.42
    if slope < 1.0:
        return 1.4
    if slope < 1.3:
        return 0.56
    return 1.82


def _robust_loglin(d):
    """Iteratively reweighted log-linear fit. Returns (level at last day,
    daily growth factor), growth clamped to [0.75, 1.30]."""
    pts = [(i, math.log(v)) for i, v in enumerate(d) if v > 0]
    if len(pts) < 2:
        return (sum(d) / len(d) if d else 0.0), 1.0
    keep = pts
    for _ in range(3):
        n = len(keep)
        xm = sum(x for x, _ in keep) / n
        ym = sum(y for _, y in keep) / n
        den = sum((x - xm) ** 2 for x, _ in keep)
        b = sum((x - xm) * (y - ym) for x, y in keep) / den if den else 0.0
        a = ym - b * xm
        res = [(abs(y - (a + b * x)), x, y) for x, y in keep]
        med = statistics.median([r[0] for r in res])
        thr = max(0.6, 3 * med)
        newkeep = [(x, y) for r, x, y in res if r <= thr]
        if len(newkeep) < 3 or len(newkeep) == len(keep):
            keep = newkeep if len(newkeep) >= 3 else keep
            break
        keep = newkeep
    n = len(keep)
    xm = sum(x for x, _ in keep) / n
    ym = sum(y for _, y in keep) / n
    den = sum((x - xm) ** 2 for x, _ in keep)
    b = sum((x - xm) * (y - ym) for x, y in keep) / den if den else 0.0
    a = ym - b * xm
    b = max(math.log(0.75), min(math.log(1.30), b))
    level = math.exp(a + b * (len(d) - 1))
    return level, math.exp(b)


def _features(g):
    d = g["daily_visits"]
    n = len(d)
    visits = g["visits"]
    recent3 = sum(d[-3:]) / 3.0
    recent7 = sum(d[-7:]) / 7.0
    first7 = sum(d[:7]) / 7.0 if n >= 7 else (sum(d) / n if n else 0.0)
    prior7 = sum(d[-14:-7]) / 7.0 if n >= 14 else first7
    zeros = sum(1 for v in d if v == 0)
    pos = [v for v in d if v > 0]
    new = 1.0 if zeros > 0 else 0.0
    level, growth = _robust_loglin(d)
    gcap = min(growth, 1.22)
    fut = level * sum(gcap ** t for t in range(1, 31))
    need = TARGET_VISITS - visits
    pre = d[:-1]
    pre_med = statistics.median(pre) if pre else 0
    late_spike = 1.0 if (pre_med > 0 and d[-1] > 5 * pre_med
                         and sum(d[-3:]) / 3.0 < 0.6 * d[-1]) else 0.0
    # Largest abrupt single-day jump (denominator floored at 50, jump day
    # at least 200): a 10x jump in one day is a spike, steady growth is not.
    mj = 1.0
    for i in range(len(d) - 1):
        if d[i + 1] >= 200:
            mj = max(mj, d[i + 1] / max(d[i], 50))
    max_jump = math.log(mj)
    if new:
        lvl = sum(pos) / len(pos) if pos else 0.0
        slope_nl = pos[-1] / pos[0] if len(pos) >= 2 and pos[0] > 0 else 1.0
        fut_nl = lvl * 30 * _emult(slope_nl)
        log_ratio = math.log(max(fut_nl, 1.0) / need) if need > 0 else 0.0
        log_slope = math.log(max(slope_nl, 0.05))
    else:
        slope_nl = 1.0
        log_ratio = math.log(max(fut, 1.0) / need) if need > 0 else 0.0
        log_slope = math.log(growth)
    return {
        "log_ratio": log_ratio,
        "log_recent3": math.log(max(recent3, 1.0)),
        "log_growth37": math.log(max(recent3, 1.0) / max(first7, 1.0)),
        "log_growth77": math.log(max(recent7, 1.0) / max(prior7, 1.0)),
        "log_slope": log_slope,
        "log_level": math.log(max(recent7, 1.0)),
        "momentum": math.log(max(recent3, 1.0) / max(recent7, 1.0)),
        "fav": g["favorites"] / visits if visits else 0.0,
        "sess": g["avg_session_min"],
        "log_age": math.log(max(g["days_since_release"], 1)),
        "new": new,
        "new_slope": math.log(max(slope_nl, 0.05)) if new else 0.0,
        "spike": late_spike,
        "max_jump": max_jump,
    }


def _load_model():
    try:
        with open(os.path.join(HERE, "model.json")) as f:
            m = json.load(f)
        return m["features"], m["mu"], m["sd"], m["weights"]
    except Exception:
        return None


def _plat_signal(snap):
    """Median second-half/first-half daily growth over established games."""
    games = snap["games"]
    est = [g for g in games
           if sum(1 for v in g["daily_visits"] if v == 0) == 0]
    pool = est if est else games
    vals = []
    for g in pool:
        d = g["daily_visits"]
        h = len(d) // 2
        if h == 0 or len(d) - h == 0:
            continue
        first = sum(d[:h]) / h
        second = sum(d[h:]) / (len(d) - h)
        vals.append(second / first if first > 0 else 0.0)
    return statistics.median(vals) if vals else 0.0


def _b_est(ps):
    if ps < 0.90:
        return 0
    if ps < 1.03:
        return 3
    if ps < 1.15:
        return 6
    return 14


def _wgt(i):
    return 1.0 / math.log2(i + 1)


def _choose_k(probs, b_est):
    """Prefix length maximising expected DCG score given estimated breakout
    count. An empty list is the right answer only for a no-breakout week."""
    best_k, best_ev = 0, 0.0
    for k in range(0, min(MAX_PICKS, len(probs)) + 1):
        if k == 0:
            ev = 1.0 if b_est == 0 else 0.0
        else:
            n = max(k, min(b_est, MAX_PICKS))
            den = sum(_wgt(i) for i in range(1, n + 1))
            ev = sum(probs[i] * _wgt(i + 1) for i in range(k)) / den
        if ev > best_ev:
            best_ev, best_k = ev, k
    return best_k


def predict(snap):
    games = snap["games"]
    ps = _plat_signal(snap)
    b = _b_est(ps)
    if b == 0:
        return []
    model = _load_model()
    scored = []
    for g in snap["games"]:
        if g["visits"] >= ELIGIBLE_MAX_VISITS:
            continue
        f = _features(g)
        if model is not None:
            feats, mu, sd, w = model
            z = w[0]
            for j, k in enumerate(feats):
                s = sd[j] if sd[j] else 1.0
                z += w[j + 1] * (f[k] - mu[j]) / s
            p = 1.0 / (1.0 + math.exp(-max(-30.0, min(30.0, z))))
        else:
            # Fallback: rank by extrapolated future / need.
            p = 1.0 / (1.0 + math.exp(-f["log_ratio"]))
        scored.append((p, g["id"]))
    scored.sort(key=lambda t: (-t[0], t[1]))
    probs = [p for p, _ in scored]
    k = _choose_k(probs, b)
    return [gid for _, gid in scored[:k]]


def _run_one(in_path, out_path):
    with open(in_path, encoding="utf-8") as f:
        snap = json.load(f)
    ranked = predict(snap)
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(json.dumps({"ranked": ranked}) + "\n")


def main(argv):
    if len(argv) >= 2:
        src, dst = argv[1], (argv[2] if len(argv) >= 3 else None)
        if os.path.isdir(src):
            outdir = dst or "output"
            os.makedirs(outdir, exist_ok=True)
            for name in sorted(os.listdir(src)):
                if name.endswith(".in"):
                    _run_one(os.path.join(src, name),
                             os.path.join(outdir, name[:-3] + ".out"))
        else:
            _run_one(src, dst or (os.path.splitext(src)[0] + ".out"))
        return 0
    # The grader mounts the case at /input and takes the answer from
    # /output; the process driver stands in for those mounts with env vars.
    in_dir = os.environ.get("MAKEFUN_INPUT_DIR") or "/input"
    out_dir = os.environ.get("MAKEFUN_OUTPUT_DIR") or "/output"
    if os.path.isdir(in_dir):
        os.makedirs(out_dir, exist_ok=True)
        for name in sorted(os.listdir(in_dir)):
            if name.endswith(".in"):
                _run_one(os.path.join(in_dir, name),
                         os.path.join(out_dir, name[:-3] + ".out"))
        return 0
    snap = json.load(sys.stdin)
    sys.stdout.write(json.dumps({"ranked": predict(snap)}) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
