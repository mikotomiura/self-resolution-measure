"""Analyses added after the pre-submission review of 2026-11 (NOTES.md, Deviations 8).

None of these replaces a frozen definition. They are written to results under the
separate key `post_review`, and analyze.py checks that every frozen field of
results/metrics.json keeps the value it had in the submitted version.

  censoring       D1: drop episodes that end with DF3 (the developer is going to return
                  later), or with DF3 or DF5; D2: drop tasks that were unresolved because the
                  study period ended. These treat such endings as censored, not as failures.
  recount         D1: count DF3 as resolved. This is a different quantity from dropping DF3:
                  it moves the outcome-requiring measure towards its upper bound R0.
  clusters        k (developers with at least one unresolved, unconsulted unit) and the
                  distribution of units over developers, without identifiers.
  df3_position    D1: whether each DF3 episode is the last debugging episode of its session.
  time_weighted   Measures weighted by the duration of the units, and median durations.
  text_drop       D2: the table+text definition without one text-described task (P1TA).
  lodo            Leave one developer out: point values with each developer removed in turn
                  (added 2026-11-21, NOTES.md, Deviations 10).
  cr2_bm          Supplementary intervals for R0, R0' and the numerator effect: CR2 variance with
                  Bell-McCaffrey degrees of freedom (descriptive; the numerator effect is >= 0 by
                  construction, so an interval that excludes 0 is not evidence that it is positive).

Standard library only.
"""

from __future__ import annotations

import math
import statistics

import d1
import d2
from stats import Unit, counts, measures_from_counts, summarise


def _cluster_profile(units: list[Unit]) -> dict:
    per: dict[str, list[int]] = {}
    for u in units:
        row = per.setdefault(u.cluster, [0, 0])
        row[0] += 1
        row[1] += (not u.resolved) and (not u.consulted)
    rows = sorted(per.values(), key=lambda r: (-r[1], -r[0]))
    return {
        "K": len(rows),
        "k": sum(1 for r in rows if r[1] > 0),
        # [units, unresolved-and-unconsulted units] per developer, sorted; no identifiers.
        "units_and_numerator_units_per_cluster": rows,
        "max_share_of_numerator_units_in_one_cluster":
            (max(r[1] for r in rows) / sum(r[1] for r in rows)) if any(r[1] for r in rows) else float("nan"),
    }


def _lodo(units: list[Unit]) -> dict:
    """Leave one developer out: the point values with each cluster removed in turn.

    Rows are sorted by the unresolved-unconsulted share and carry no identifiers. Each row is
    [units left, unresolved-and-unconsulted units left, R0, R0', numerator effect,
    unresolved share among unconsulted units (b / (a + b))].
    """
    nan = float("nan")
    rows = []
    for g in sorted({u.cluster for u in units}):
        kept = [u for u in units if u.cluster != g]
        c = counts(kept)
        m = measures_from_counts(c)
        b = c["no_consult"] - c["resolved_no_consult"]
        rows.append([c["n"], b, m["R0"], m["R0_prime"], m["numerator_effect"],
                     b / c["no_consult"] if c["no_consult"] else nan])
    rows.sort(key=lambda r: (r[4], r[0]))
    ne = [r[4] for r in rows]
    return {"rows": rows, "numerator_effect_min": min(ne), "numerator_effect_max": max(ne),
            "clusters_dropped": len(rows)}


def _weighted(units_with_weight: list[tuple[Unit, float]]) -> dict:
    total = sum(w for _, w in units_with_weight)
    resolved = sum(w for u, w in units_with_weight if u.resolved)
    free = sum(w for u, w in units_with_weight if not u.consulted)
    res_free = sum(w for u, w in units_with_weight if u.resolved and not u.consulted)
    nan = float("nan")
    cells = {"resolved_no_consult": [], "resolved_consult": [], "unresolved_no_consult": [],
             "unresolved_consult": []}
    for u, w in units_with_weight:
        key = ("resolved" if u.resolved else "unresolved") + ("_consult" if u.consulted else "_no_consult")
        cells[key].append(w)
    return {
        "R0": free / total if total else nan,
        "R0_prime": res_free / total if total else nan,
        "R1": res_free / resolved if resolved else nan,
        "numerator_effect": (free - res_free) / total if total else nan,
        "total": total,
        "median_by_cell": {k: (statistics.median(v) if v else nan) for k, v in cells.items()},
        "n_by_cell": {k: len(v) for k, v in cells.items()},
    }


def _end_codes(ep: dict) -> set[int]:
    return d1.last_codes(ep) & d1.DF_OUTCOME


def _codes(labels: list[str]) -> set[int]:
    return {int(c[2:]) for c in labels}


def d1_post(cfg: dict, seed: str, episodes: list[dict], resolved_sets: dict) -> dict:
    spec = cfg["post_review_additions"]["d1"]
    boot = cfg["bootstrap"]
    out: dict = {"censoring": {}, "recount": {}, "clusters": {}, "time_weighted": {}, "cr2_bm": {}, "cv3": {},
                 "lodo": {}}
    for mode in d1.CONSULT_MODES:
        for rlabel, rcodes in resolved_sets.items():
            cell = f"{mode}|{rlabel}"
            for name, drop in spec["exclude_end_codes"].items():
                kept = [e for e in episodes if not (_end_codes(e) & _codes(drop))]
                out["censoring"].setdefault(name, {})[cell] = summarise(
                    d1.to_units(kept, mode, rcodes), boot["replicates"],
                    f"{seed}:post:d1:{name}:{cell}", boot["level"])
            for name, extra in spec["recount_as_resolved"].items():
                codes = tuple(sorted(set(rcodes) | set(extra)))
                out["recount"].setdefault(name, {})[cell] = summarise(
                    d1.to_units(episodes, mode, codes), boot["replicates"],
                    f"{seed}:post:d1:{name}:{cell}", boot["level"])
            units = d1.to_units(episodes, mode, rcodes)
            out["clusters"][cell] = _cluster_profile(units)
            out["lodo"][cell] = _lodo(units)
            out["cr2_bm"][cell] = cr2_bm(units, boot["level"])
            out["cv3"][cell] = cv3(units, boot["level"])
            out["time_weighted"][cell] = _weighted(
                [(u, d1.episode_seconds(e)) for u, e in zip(units, episodes)])

    # Position of the DF3 episodes within their session (by start time).
    last_start: dict[str, int] = {}
    for e in episodes:
        last_start[e["session"]] = max(last_start.get(e["session"], -1), e["blocks"][0]["start"])
    df3 = [e for e in episodes if 3 in _end_codes(e)]
    primary_free = [e for e in df3 if not d1.consult_subs(e, "strict")]
    out["df3_position"] = {
        "df3_episodes": len(df3),
        "last_in_session": sum(e["blocks"][0]["start"] == last_start[e["session"]] for e in df3),
        "df3_unconsulted_strict": len(primary_free),
        "df3_unconsulted_strict_last_in_session":
            sum(e["blocks"][0]["start"] == last_start[e["session"]] for e in primary_free),
        "sessions_with_df3": len({e["session"] for e in df3}),
        "developers_with_df3": len({e["cluster"] for e in df3}),
    }
    return out


def d2_post(cfg: dict, seed: str, rows: list[dict], text_ids: set[str]) -> dict:
    spec = cfg["post_review_additions"]["d2"]
    boot = cfg["bootstrap"]
    out: dict = {"censoring": {}, "text_drop": {}, "clusters": {}, "time_weighted": {}, "cr2_bm": {}, "cv3": {},
                 "lodo": {}}
    # no_study_period_end: P4TA only (the first post-review version, Deviations 8).
    # no_unresolved_in_study_period: all four tasks that the source lists as not resolved
    # within the study period (Deviations 12).
    censor_sets = {"no_study_period_end": spec["study_period_end_ids"],
                   "no_unresolved_in_study_period": spec["unresolved_in_study_period_ids"]}
    for name, ids in censor_sets.items():
        kept = [r for r in rows if r["task_id"] not in set(ids)]
        for mode in d2.CONSULT_MODES:
            out["censoring"].setdefault(name, {})[mode] = summarise(
                d2.to_units(kept, mode, text_ids), boot["replicates"],
                f"{seed}:post:d2:{name}:{mode}", boot["level"])
    for mode in d2.CONSULT_MODES:
        units = d2.to_units(rows, mode, text_ids)
        out["clusters"][mode] = _cluster_profile(units)
        out["lodo"][mode] = _lodo(units)
        out["cr2_bm"][mode] = cr2_bm(units, boot["level"])
        out["cv3"][mode] = cv3(units, boot["level"])
        out["time_weighted"][mode] = _weighted(
            [(u, float(r["task_time_min"])) for u, r in zip(units, rows)])
    # A task that the paper marks resolved although the defect turned out to be fixed already
    # (P1TA), counted as unresolved instead.
    for name, ids in spec["recount_as_unresolved"].items():
        flipped = [dict(r, resolved="N") if r["task_id"] in set(ids) else r for r in rows]
        for mode in d2.CONSULT_MODES:
            out.setdefault("recount", {}).setdefault(name, {})[mode] = summarise(
                d2.to_units(flipped, mode, text_ids), boot["replicates"],
                f"{seed}:post:d2:{name}:{mode}", boot["level"])
    for name, drop in spec["text_described_drop"].items():
        out["text_drop"][name] = summarise(
            d2.to_units(rows, "table5_plus_text", text_ids - set(drop)), boot["replicates"],
            f"{seed}:post:d2:{name}", boot["level"])
    return out


# ---------------------------------------------------------------------------
# Supplementary interval: CR2 variance with Bell-McCaffrey (Satterthwaite) degrees of
# freedom, for a mean of a unit-level indicator (intercept-only regression).
# For the intercept-only model, the CR2 adjustment (I - H_gg)^(-1/2) multiplies the sum of
# residuals of cluster g by 1 / sqrt(1 - n_g / N), so
#   V = sum_g s_g^2 / (N^2 (1 - n_g / N)),   s_g = sum of residuals in cluster g,
# and, under the working model Var(y) = sigma^2 I, the Bell-McCaffrey degrees of freedom are
#   df = (tr Q)^2 / tr(Q^2),   Q_gh = w_g w_h (n_g [g = h] - n_g n_h / N),
#   w_g = 1 / (N sqrt(1 - n_g / N)).
# With clusters of size 1 this gives V = s^2 / N and df = N - 1 (checked in the self-test).
# ---------------------------------------------------------------------------
def _betacf(a: float, b: float, x: float) -> float:
    tiny, qab, qap, qam = 1e-300, a + b, a + 1.0, a - 1.0
    c, d = 1.0, 1.0 - qab * x / qap
    d = 1.0 / (d if abs(d) > tiny else tiny)
    h = d
    for m in range(1, 300):
        m2 = 2 * m
        aa = m * (b - m) * x / ((qam + m2) * (a + m2))
        d = 1.0 + aa * d
        d = 1.0 / (d if abs(d) > tiny else tiny)
        c = 1.0 + aa / c
        c = c if abs(c) > tiny else tiny
        h *= d * c
        aa = -(a + m) * (qab + m) * x / ((a + m2) * (qap + m2))
        d = 1.0 + aa * d
        d = 1.0 / (d if abs(d) > tiny else tiny)
        c = 1.0 + aa / c
        c = c if abs(c) > tiny else tiny
        delta = d * c
        h *= delta
        if abs(delta - 1.0) < 1e-15:
            break
    return h


def _betainc(a: float, b: float, x: float) -> float:
    """Regularised incomplete beta I_x(a, b)."""
    if x <= 0.0:
        return 0.0
    if x >= 1.0:
        return 1.0
    lbeta = math.lgamma(a + b) - math.lgamma(a) - math.lgamma(b)
    front = math.exp(lbeta + a * math.log(x) + b * math.log1p(-x))
    if x < (a + 1.0) / (a + b + 2.0):
        return front * _betacf(a, b, x) / a
    return 1.0 - front * _betacf(b, a, 1.0 - x) / b


def t_cdf(t: float, df: float) -> float:
    tail = 0.5 * _betainc(df / 2.0, 0.5, df / (df + t * t))
    return 1.0 - tail if t >= 0 else tail


def t_quantile(p: float, df: float) -> float:
    lo, hi = -1e3, 1e3
    for _ in range(200):
        mid = (lo + hi) / 2.0
        if t_cdf(mid, df) < p:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2.0


def cr2_bm_mean(values: list[float], clusters: list[str], level: float = 0.95) -> dict:
    n = len(values)
    mean = sum(values) / n
    sums: dict[str, float] = {}
    sizes: dict[str, int] = {}
    for v, g in zip(values, clusters):
        sums[g] = sums.get(g, 0.0) + (v - mean)
        sizes[g] = sizes.get(g, 0) + 1
    keys = sorted(sizes)
    if len(keys) < 2:
        return {"estimate": mean, "se": float("nan"), "df": float("nan"), "interval": [float("nan")] * 2}
    w = {g: 1.0 / (n * math.sqrt(1.0 - sizes[g] / n)) for g in keys}
    var = sum((w[g] * sums[g]) ** 2 for g in keys)
    q = [[w[g] * w[h] * ((sizes[g] if g == h else 0) - sizes[g] * sizes[h] / n) for h in keys] for g in keys]
    tr = sum(q[i][i] for i in range(len(keys)))
    tr2 = sum(q[i][j] * q[j][i] for i in range(len(keys)) for j in range(len(keys)))
    df = tr * tr / tr2
    se = math.sqrt(var)
    crit = t_quantile(1.0 - (1.0 - level) / 2.0, df)
    return {"estimate": mean, "se": se, "df": df, "t_critical": crit,
            "interval": [mean - crit * se, mean + crit * se]}


def cv3_mean(values: list[float], clusters: list[str], level: float = 0.95) -> dict:
    """CV3 (cluster jackknife) interval for a mean, with t(G - 1) critical values.

    V = (G - 1) / G * sum_g (m_(g) - m)^2, where m_(g) is the mean with cluster g removed
    (MacKinnon, Nielsen and Webb 2023, eq. 18). With clusters of size 1 this is s^2 / N.
    """
    n = len(values)
    mean = sum(values) / n
    keys = sorted(set(clusters))
    g_n = len(keys)
    if g_n < 2:
        return {"estimate": mean, "se": float("nan"), "df": float("nan"), "interval": [float("nan")] * 2}
    loo = []
    for g in keys:
        kept = [v for v, c in zip(values, clusters) if c != g]
        loo.append(sum(kept) / len(kept))
    var = (g_n - 1) / g_n * sum((x - mean) ** 2 for x in loo)
    se = math.sqrt(var)
    df = g_n - 1
    crit = t_quantile(1.0 - (1.0 - level) / 2.0, df)
    return {"estimate": mean, "se": se, "df": df, "t_critical": crit,
            "interval": [mean - crit * se, mean + crit * se]}


def cv3(units: list[Unit], level: float = 0.95) -> dict:
    """Supplementary CV3 intervals for the three measures that are means over all units."""
    cl = [u.cluster for u in units]
    ind = {
        "R0": [float(not u.consulted) for u in units],
        "R0_prime": [float(u.resolved and not u.consulted) for u in units],
        "numerator_effect": [float((not u.resolved) and not u.consulted) for u in units],
    }
    return {k: cv3_mean(v, cl, level) for k, v in ind.items()}


def cr2_bm(units: list[Unit], level: float = 0.95) -> dict:
    """Supplementary intervals for the three measures that are means over all units."""
    cl = [u.cluster for u in units]
    ind = {
        "R0": [float(not u.consulted) for u in units],
        "R0_prime": [float(u.resolved and not u.consulted) for u in units],
        "numerator_effect": [float((not u.resolved) and not u.consulted) for u in units],
    }
    return {k: cr2_bm_mean(v, cl, level) for k, v in ind.items()}


def point(units: list[Unit]) -> dict:
    """Point values only (used by the self-test)."""
    return measures_from_counts(counts(units))
