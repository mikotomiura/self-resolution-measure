"""Write paper/results.tex from results/metrics.json. Standard library only.

Every number in the manuscript that comes from the analysis is taken from here as
\\R{<key>}; an unknown key stops the LaTeX run (see \\R in main-jss.tex). Percentages are
formatted exactly as in results/report.md (one decimal, `f"{100 * x:.1f}"`), so the
paper and the report cannot disagree by rounding. Qualitative statements in the text
are checked in claims(); if the metrics no longer support one, nothing is written.

    python paper/make_results.py              # writes paper/results.tex
    python paper/make_results.py --stdout     # prints it (build.sh compares it with the file)
    python paper/make_results.py --selftest   # the checks must stop on falsified metrics
"""

from __future__ import annotations

import copy
import csv
import json
import statistics
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
METRICS = ROOT / "results" / "metrics.json"
OUT = ROOT / "paper" / "results.tex"

D1_MODES = {"strict": "strict", "u": "u", "ot2": "ot2", "ot2u": "ot2u"}
D1_RES = {"DF1": "DF1", "DF1+DF2": "DF12"}
D2_MODES = {"table5": "table5", "table5_plus_text": "text"}
MEASURE_KEYS = {"R0": "R0", "R1": "R1", "R0_prime": "R0p", "numerator_effect": "ne",
                "denominator_only_effect": "de", "conditioning_effect": "ce"}
REPRO_ITEMS = ("activities", "time_share_top23", "episodes_with_consult", "committed_with_consult",
               "fresh_with_consult", "short_with_consult", "long_with_consult", "developers_with_consult")
STRUCT_ITEMS = ("activities", "time_share_top23")   # do not depend on the consultation rule
GATE_ITEMS = {"episodes": "episodes", "debugging activities": "activities",
              "committed-defect episodes": "committed", "fresh-defect episodes": "fresh",
              "developers (EMSE 2023 Table 2)": "developers", "sessions (EMSE 2023 Table 2)": "sessions"}

# Keys go into \csname; values are either plain text or one of a few TeX fragments that
# this script produces itself. Anything else stops the run (no escaping guesswork).
KEY_RE = re.compile(r"[A-Za-z0-9/.-]+")
PLAIN_RE = re.compile(r"[A-Za-z0-9 ,./()+-]+")
# Plain values that would print wrongly: missing/non-finite numbers and a raw hyphen as minus.
BAD_PLAIN_RE = re.compile(r"(?i)\s*(none|null|nan|[+-]?inf(inity)?|n/a)\s*|-[0-9.].*")
TEX_RE = re.compile(r"(\\ensuremath\{-\})?[0-9]+(\.[0-9]+)?(\\%)?|\\rep(ok|no)|[0-9]+(\{,\}[0-9]{3})+")
END_CODES = ("DF2", "DF3", "DF5")   # outcome codes an unresolved episode can end with (DF4 is merged)


class ClaimError(SystemExit):
    pass


# Counts stated by Hellas et al. (ICER 2023), Sect. 5.5.1, for one course in 2022 (quoted in
# Sect. "Beyond these two datasets"). Not results of this paper.
HELLAS_2023 = {"submissions": 120583, "with_help": 831, "passed": 56855, "failed": 63728}


def signed(text: str) -> str:
    return "\\ensuremath{-}" + text[1:] if text.startswith("-") else text


def number(x, what: str = "value") -> float:
    if x is None or isinstance(x, bool) or not isinstance(x, (int, float)) or x != x or x in (float("inf"), float("-inf")):
        raise SystemExit(f"{what}: not a finite number: {x!r}")
    return x


def pct(x, digits: int = 1) -> str:
    return signed(f"{100 * number(x):.{digits}f}")


def shown(x) -> float:
    """The value as printed (one decimal, in percent); claims are judged on it."""
    return float(f"{100 * number(x):.1f}")


def ratio(k: int, n: int, what: str) -> float:
    if n <= 0:
        raise SystemExit(f"{what}: denominator is {n}")
    return k / n


def fail(msg: str) -> None:
    raise ClaimError("claim no longer holds: " + msg)


def external_examples(put, src: dict = HELLAS_2023) -> None:
    """Arithmetic on counts quoted from another paper (the text states the bound, not a guess)."""
    if src["passed"] + src["failed"] != src["submissions"]:
        raise SystemExit("Hellas et al.: passed + failed != submissions")
    without_help = src["submissions"] - src["with_help"]
    # Every help request could belong to a failed submission, so at least failed - with_help
    # of the submissions without a help request failed.
    share = (src["failed"] - src["with_help"]) / without_help
    if not shown(share) > 50:
        fail("Hellas et al.: more than half of the submissions without a help request failed")
    put("ext/hellas/failednohelp", pct(share))


LIT = ROOT / "supplement" / "literature-search"
SYCHEV_DOI = "https://doi.org/10.1145/3510456.3514159"   # the one instance cited in Sect. 2.5


def read_tsv(path: Path) -> list[dict]:
    with path.open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f, delimiter="\t"))


def literature(put, cite: list[dict] | None = None, kw: list[dict] | None = None) -> None:
    """Counts of the literature search (Sect. 2.5), from the supplement's tables."""
    cite = read_tsv(LIT / "citing-works.tsv") if cite is None else cite
    kw = read_tsv(LIT / "keyword-hits.tsv") if kw is None else kw
    statuses = ("INSTANCE", "NEAR", "NONE", "NOT-READ")
    cs = {s: sum(r["status"] == s for r in cite) for s in statuses}
    if sum(cs.values()) != len(cite) or len({r["id"] for r in cite}) != len(cite):
        raise SystemExit("citing-works.tsv: unknown status or duplicate id")
    keep = [r for r in kw if r["screen"] == "KEEP"]
    ks = {s: sum(r["status"] == s for r in keep) for s in statuses}
    if (sum(ks.values()) != len(keep) or len({r["id"] for r in kw}) != len(kw)
            or any(r["screen"] not in ("KEEP", "OFF-TOPIC") for r in kw)):
        raise SystemExit("keyword-hits.tsv: unknown status or screen value, or duplicate id")
    if cs["INSTANCE"] != 0:
        fail("no citing work meets the criterion")
    inst = [r for r in keep if r["status"] == "INSTANCE"]
    if [r["doi"] for r in inst] != [SYCHEV_DOI]:
        fail("exactly one keyword result meets the criterion, and it is the work cited (Sychev 2022)")
    put("lit/cite/n", len(cite))
    put("lit/cite/read", len(cite) - cs["NOT-READ"])
    put("lit/cite/near", cs["NEAR"])
    put("lit/cite/notread", cs["NOT-READ"])
    put("lit/kw/n", len(kw))
    put("lit/kw/keep", len(keep))
    put("lit/kw/offtopic", len(kw) - len(keep))
    put("lit/kw/read", len(keep) - ks["NOT-READ"])
    put("lit/kw/near", ks["NEAR"])
    put("lit/kw/notread", ks["NOT-READ"])


DERIVED = ROOT / "results" / "d1_episodes.csv"
DERIVED_RESOLVED = {"DF1": {"DF1"}, "DF1+DF2": {"DF1", "DF2"}}


def derived_table(m: dict, rows: list[dict] | None = None) -> None:
    """The Data availability statement says that the D1 2x2 tables can be recomputed by counting
    the rows of the derived table (2026-11-22). Count them and compare with metrics.json."""
    if rows is None:
        with DERIVED.open(encoding="utf-8", newline="") as f:
            rows = list(csv.DictReader(f))
    flags = [c for c in (rows[0] if rows else {}) if c.startswith("consulted_")]
    bad = [x.get("episode") for x in rows
           if x.get("end_code") not in {"DF1", "DF2"} | set(END_CODES)
           or any(x.get(c) not in ("0", "1") for c in flags)]
    if not rows or bad:
        fail(f"the derived D1 table has only known end codes and 0/1 consultation flags: {bad[:3]}")
    for cell, r in m["d1"]["results"].items():
        mode, res = cell.split("|")
        col, resolved = f"consulted_{mode}", DERIVED_RESOLVED[res]
        got = {"n": len(rows),
               "resolved": sum(x["end_code"] in resolved for x in rows),
               "no_consult": sum(x[col] == "0" for x in rows),
               "resolved_no_consult": sum(x["end_code"] in resolved and x[col] == "0" for x in rows)}
        if got != r["counts"]:
            fail(f"the derived D1 table gives the 2x2 table of {cell}: {got} != {r['counts']}")


def build(m: dict) -> list[tuple[str, str]]:
    out: list[tuple[str, str]] = []

    def put(key: str, value) -> None:
        value = str(value)
        if not KEY_RE.fullmatch(key):
            raise SystemExit(f"key not allowed: {key!r}")
        plain_ok = PLAIN_RE.fullmatch(value) and not BAD_PLAIN_RE.fullmatch(value)
        if not (plain_ok or TEX_RE.fullmatch(value)):
            raise SystemExit(f"value not allowed for {key}: {value!r}")
        out.append((key, value))

    b = m["bootstrap"]
    put("boot/replicates", f"{b['replicates']:,}".replace(",", "{,}"))
    put("boot/level", f"{round(100 * b['level'])}")
    put("seed", m["seed"])

    for name, key in (("d1_gate_v1", "gate/d1"), ("d2_gate", "gate/d2")):
        checks = m[name]
        if not checks:
            raise SystemExit(f"{name}: no checks recorded")
        ok = sum(c["ok"] for c in checks)
        if ok != len(checks):
            raise SystemExit(f"{name}: {len(checks) - ok} red items; refusing to write the paper numbers")
        put(key + "/ok", ok)
        put(key + "/n", len(checks))
    observed = {c["name"]: c["observed"] for c in m["d1_gate_v1"]}
    for name, key in GATE_ITEMS.items():
        if name not in observed:
            raise SystemExit(f"d1_gate_v1: item {name!r} missing")
        put(f"d1/gate/{key}", f"{observed[name]:,}".replace(",", "{,}"))

    def unit_results(prefix: str, r: dict, no_unresolved_ok: bool = False) -> None:
        c, p = r["counts"], r["point"]
        boot = r["cluster_bootstrap"]
        if any(v != 0 for v in boot["undefined_replicates"].values()):
            raise SystemExit(f"{prefix}: undefined bootstrap replicates {boot['undefined_replicates']}")
        n, res, free, a = c["n"], c["resolved"], c["no_consult"], c["resolved_no_consult"]
        bb = r["unresolved_no_consult"]
        unres = n - res
        if not (0 <= a <= res <= n and a <= free <= n and 0 <= bb <= unres):
            raise SystemExit(f"{prefix}: inconsistent counts {c} (unresolved_no_consult {bb})")
        if bb != free - a:
            raise SystemExit(f"{prefix}: unresolved_no_consult {bb} != {free} - {a}")
        for k, v in (("n", n), ("S", res), ("U", unres), ("free", free), ("a", a), ("b", bb),
                     ("cr", res - a), ("cu", unres - bb), ("cons", n - free), ("K", boot["clusters"])):
            put(f"{prefix}/{k}", v)
        for mk, short in MEASURE_KEYS.items():
            put(f"{prefix}/{short}", pct(p[mk]))
            put(f"{prefix}/{short}2", pct(p[mk], 2))
            lo, hi = boot["intervals"][mk]
            put(f"{prefix}/{short}/lo", pct(lo))
            put(f"{prefix}/{short}/hi", pct(hi))
        for mk, pair in r["wilson95"].items():
            put(f"{prefix}/{MEASURE_KEYS[mk]}/wlo", pct(pair[0]))
            put(f"{prefix}/{MEASURE_KEYS[mk]}/whi", pct(pair[1]))
        # Derived shares used in the text (computed here, never by hand).
        if unres == 0 and no_unresolved_ok:
            pass   # every unresolved unit removed (D2 censoring); no share among unresolved
        else:
            put(f"{prefix}/Q", pct(ratio(bb, unres, prefix)))            # unconsulted among unresolved
            put(f"{prefix}/cuPct", pct(ratio(unres - bb, unres, prefix)))   # consulted among unresolved
        put(f"{prefix}/Ushare", pct(ratio(unres, n, prefix)))           # unresolved among all
        # What U and u alone allow about A (Sect. 7.4 table): A lies in
        # [max(0, U - u), min(U, 1 - u)], and the actual A must lie inside.
        lo, hi = max(0, free - unres) / n, min(free, res) / n
        if not lo <= a / n <= hi:
            raise SystemExit(f"{prefix}: A = {a}/{n} outside the bounds [{lo}, {hi}] from U and u")
        put(f"{prefix}/Alo", pct(lo))
        put(f"{prefix}/Ahi", pct(hi))
        put(f"{prefix}/crPct", pct(ratio(res - a, res, prefix)))        # consulted among resolved
        put(f"{prefix}/p0", pct(r["p_replicate_without_numerator_units"]))
        by_code = r.get("unresolved_no_consult_by_code")
        if by_code is not None:
            if sum(by_code.values()) != bb:
                raise SystemExit(f"{prefix}: end-code breakdown {by_code} does not add up to {bb}")
            unexpected = sorted(set(by_code) - set(END_CODES))
            if unexpected:
                raise SystemExit(f"{prefix}: unexpected end codes {unexpected} (the text names DF2, DF3, DF5 only)")
            for code in END_CODES:
                put(f"{prefix}/bcode/{code}", by_code.get(code, 0))

    d1 = m["d1"]
    put("d1/developers", d1["developers"])
    for mode, mkey in D1_MODES.items():
        for res, rkey in D1_RES.items():
            unit_results(f"d1/{mkey}/{rkey}", d1["results"][f"{mode}|{res}"])
    for code, v in d1["outcome_codes"].items():
        put(f"d1/codes/{code}", v)
    for mode, mkey in D1_MODES.items():
        for origin, s in d1["strata_by_origin"][mode].items():
            pre = f"d1/{mkey}/origin/{origin}"
            k1, n1 = s["consulted_among_resolved"]
            k2, n2 = s["consulted_among_unresolved"]
            put(pre + "/n", s["counts"]["n"])
            put(pre + "/cr", f"{k1}/{n1}")
            put(pre + "/cu", f"{k2}/{n2}")
            put(pre + "/crPct", pct(ratio(k1, n1, pre)))
            put(pre + "/cuPct", pct(ratio(k2, n2, pre)))
            put(pre + "/ne", pct(s["point"]["numerator_effect"]))
            put(pre + "/b", s["counts"]["no_consult"] - s["counts"]["resolved_no_consult"])
    rep = d1["reproduce_emse2023"]
    for mode, mkey in D1_MODES.items():
        rows = {r["item"]: r for r in rep[mode]["rows"]}
        if tuple(rows) != REPRO_ITEMS:
            raise SystemExit(f"reproduce_emse2023/{mode}: items {tuple(rows)} != {REPRO_ITEMS}")
        for item, r in rows.items():
            if item == "activities":
                obs = f"{r['observed']:,}".replace(",", "{,}")
            elif item == "time_share_top23":
                obs = pct(r["observed"]) + "\\%"
            else:
                obs = r["observed_text"]
            put(f"emse/{item.replace('_', '')}/{mkey}", obs)
            put(f"emse/{item.replace('_', '')}/{mkey}/ok", "\\repok" if r["match"] else "\\repno")
        put(f"emse/matched/{mkey}", f"{rep[mode]['matched']}/{rep[mode]['items']}")
        # The table separates structural figures (no consultation definition involved) from
        # consultation figures; both counts are taken from the per-row match flags.
        struct = [r["match"] for i, r in rows.items() if i in STRUCT_ITEMS]
        cons = [r["match"] for i, r in rows.items() if i not in STRUCT_ITEMS]
        if abs(rows["activities"]["observed"] - rows["activities"]["reported"]) != 1 or rows["activities"]["match"]:
            fail("the number of activities differs from the journal version's by one")
        put(f"emse/matched/struct/{mkey}", f"{sum(struct)}/{len(struct)}")
        put(f"emse/matched/consult/{mkey}", f"{sum(cons)}/{len(cons)}")
    for r in rep["strict"]["rows"]:
        v = r["reported"]
        text = f"{v:,}".replace(",", "{,}") if r["item"] == "activities" else f"{round(100 * v)}\\%"
        put(f"emse/{r['item'].replace('_', '')}/reported", text)

    d2 = m["d2"]
    put("d2/developers", d2["developers"])
    for mode, mkey in D2_MODES.items():
        unit_results(f"d2/{mkey}", d2["results"][mode])
    put("d2/texttasks", ", ".join(d2["text_described_tasks"]))
    ro = d2["report_only"]
    put("d2/streamermin", ro["streamer_minutes_table4"])
    put("d2/streamerhours", f"{ro['streamer_minutes_table4'] / 60:.2f}")
    put("d2/streamerhoursstated", ro["streamer_hours_stated"])

    claims(m, put)
    post_results(m, put, unit_results)
    external_examples(put)
    literature(put)
    derived_table(m)

    keys = [k for k, _ in out]
    if len(keys) != len(set(keys)):
        raise SystemExit("duplicate keys")
    return out


POST_D1_NAMES = {"no_DF3": "noDFthree", "no_DF3_DF5": "noDFthreefive", "DF3_as_resolved": "DFthreeres"}


def post_results(m: dict, put, unit_results) -> None:
    """Numbers of the analyses added after the submitted version (results key post_review).

    Keys start with post/ so that the text can never mix them up with the frozen analysis.
    """
    p = m.get("post_review")
    if p is None:
        raise SystemExit("results/metrics.json has no post_review section")
    d1p, d2p = p["d1"], p["d2"]
    for group in ("censoring", "recount"):
        for name, cells in d1p[group].items():
            for mode, mkey in D1_MODES.items():
                for res, rkey in D1_RES.items():
                    r = cells[f"{mode}|{res}"]
                    pre = f"post/d1/{POST_D1_NAMES[name]}/{mkey}/{rkey}"
                    if r["counts"]["n"] == r["counts"]["resolved"]:
                        # No unresolved episode is left (e.g. DF1 or DF2 resolved, DF3 and DF5
                        # removed): the shares among unresolved units are undefined.
                        put(pre + "/n", r["counts"]["n"])
                        put(pre + "/ne", pct(r["point"]["numerator_effect"]))
                        put(pre + "/allresolved", "all")
                        continue
                    unit_results(pre, r)
    for mode, mkey in D1_MODES.items():
        for res, rkey in D1_RES.items():
            cell = f"{mode}|{res}"
            pre = f"post/d1/{mkey}/{rkey}"
            cl = d1p["clusters"][cell]
            put(pre + "/k", cl["k"])
            put(pre + "/K", cl["K"])
            put(pre + "/perdev", ", ".join(f"{b}/{a}" for a, b in cl["units_and_numerator_units_per_cluster"]))
            put(pre + "/maxdev", pct(cl["max_share_of_numerator_units_in_one_cluster"]))
            sizes = sorted(a for a, _ in cl["units_and_numerator_units_per_cluster"])
            put(pre + "/sizemed", f"{statistics.median(sizes):g}")
            put(pre + "/sizemax", sizes[-1])
            for mk, short in (("R0", "R0"), ("R0_prime", "R0p"), ("numerator_effect", "ne")):
                cb = d1p["cr2_bm"][cell][mk]
                put(f"{pre}/cr/{short}/lo", pct(cb["interval"][0]))
                put(f"{pre}/cr/{short}/hi", pct(cb["interval"][1]))
                put(f"{pre}/cr/{short}/df", f"{number(cb['df']):.1f}")
                cj = d1p["cv3"][cell][mk]
                put(f"{pre}/cv/{short}/lo", pct(cj["interval"][0]))
                put(f"{pre}/cv/{short}/hi", pct(cj["interval"][1]))
                put(f"{pre}/cv/{short}/df", cj["df"])
            tw = d1p["time_weighted"][cell]
            for mk, short in (("R0", "R0"), ("R0_prime", "R0p"), ("R1", "R1"), ("numerator_effect", "ne")):
                put(f"{pre}/tw/{short}", pct(tw[mk]))
            for k, short in (("resolved_no_consult", "rf"), ("resolved_consult", "rc"),
                             ("unresolved_no_consult", "uf"), ("unresolved_consult", "uc")):
                put(f"{pre}/tw/med/{short}", f"{number(tw['median_by_cell'][k]):g}")
    # Leave one developer out (Deviations 10): range of the unresolved-unconsulted share and of
    # b/(a+b) over the developers left out.
    for ds, cells, names in (("d1", d1p["lodo"], {f"{m_}|{r_}": f"{mk}/{rk}" for m_, mk in D1_MODES.items()
                                                  for r_, rk in D1_RES.items()}),
                             ("d2", d2p["lodo"], D2_MODES)):
        for cell, lo in cells.items():
            pre = f"post/{ds}/{names[cell]}/lodo"
            put(pre + "/min", pct(lo["numerator_effect_min"]))
            put(pre + "/max", pct(lo["numerator_effect_max"]))
            put(pre + "/n", lo["clusters_dropped"])
            bs = sorted(r[5] for r in lo["rows"])
            put(pre + "/bshare/min", pct(bs[0]))
            put(pre + "/bshare/max", pct(bs[-1]))
    pos = d1p["df3_position"]
    for k, short in (("df3_episodes", "n"), ("last_in_session", "last"), ("df3_unconsulted_strict", "free"),
                     ("df3_unconsulted_strict_last_in_session", "freelast"),
                     ("sessions_with_df3", "sessions"), ("developers_with_df3", "developers")):
        put(f"post/d1/dfthree/{short}", pos[k])
    for mode, mkey in D2_MODES.items():
        unit_results(f"post/d2/nostudyend/{mkey}", d2p["censoring"]["no_study_period_end"][mode])
        unit_results(f"post/d2/nounresolved/{mkey}", d2p["censoring"]["no_unresolved_in_study_period"][mode],
                     no_unresolved_ok=True)
        cl = d2p["clusters"][mode]
        put(f"post/d2/{mkey}/k", cl["k"])
        put(f"post/d2/{mkey}/K", cl["K"])
        sizes = sorted(a for a, _ in cl["units_and_numerator_units_per_cluster"])
        put(f"post/d2/{mkey}/sizemed", f"{statistics.median(sizes):g}")
        put(f"post/d2/{mkey}/sizemax", sizes[-1])
        for mk, short in (("R0", "R0"), ("R0_prime", "R0p"), ("numerator_effect", "ne")):
            cb = d2p["cr2_bm"][mode][mk]
            put(f"post/d2/{mkey}/cr/{short}/lo", pct(cb["interval"][0]))
            put(f"post/d2/{mkey}/cr/{short}/hi", pct(cb["interval"][1]))
            put(f"post/d2/{mkey}/cr/{short}/df", f"{number(cb['df']):.1f}")
            cj = d2p["cv3"][mode][mk]
            put(f"post/d2/{mkey}/cv/{short}/lo", pct(cj["interval"][0]))
            put(f"post/d2/{mkey}/cv/{short}/hi", pct(cj["interval"][1]))
            put(f"post/d2/{mkey}/cv/{short}/df", cj["df"])
        tw = d2p["time_weighted"][mode]
        for mk, short in (("R0", "R0"), ("R0_prime", "R0p"), ("R1", "R1"), ("numerator_effect", "ne")):
            put(f"post/d2/{mkey}/tw/{short}", pct(tw[mk]))
    for name, r in d2p["text_drop"].items():
        unit_results(f"post/d2/textdrop/{name.replace('_', '')}", r)
    for name, cells in d2p["recount"].items():
        for mode, mkey in D2_MODES.items():
            unit_results(f"post/d2/{name.replace('_', '')}/{mkey}", cells[mode])
    post_claims(m)


def post_claims(m: dict) -> None:
    """Qualitative statements of the text about the post-review analyses, on printed values."""
    d1r = m["d1"]["results"]["strict|DF1"]
    d1p, d2p = m["post_review"]["d1"], m["post_review"]["d2"]
    ne = shown(d1r["point"]["numerator_effect"])
    boot = [shown(x) for x in d1r["cluster_bootstrap"]["intervals"]["numerator_effect"]]
    cr = [shown(x) for x in d1p["cr2_bm"]["strict|DF1"]["numerator_effect"]["interval"]]
    if not (cr[0] <= boot[0] and cr[1] >= boot[1]):
        fail("the D1 CR2 interval is wider than the bootstrap interval")
    if not shown(d1p["censoring"]["no_DF3"]["strict|DF1"]["point"]["numerator_effect"]) < ne / 2:
        fail("most of the D1 difference rests on DF3 (removing DF3 leaves less than half)")
    by_code = d1r["unresolved_no_consult_by_code"]   # "most end with DF3" is checked in claims()
    if by_code.get("DF3", 0) != d1p["df3_position"]["df3_unconsulted_strict"]:
        fail("the unconsulted DF3 episodes are the DF3 part of the unresolved, unconsulted ones")
    tw = d1p["time_weighted"]["strict|DF1"]
    med = tw["median_by_cell"]
    if not (med["unresolved_no_consult"] > med["resolved_no_consult"]
            and med["unresolved_consult"] > med["resolved_consult"]):
        fail("unresolved D1 episodes were longer (median) than resolved ones, with and without consultation")
    if not shown(tw["numerator_effect"]) > ne:
        fail("the time-weighted D1 difference is larger than the count-based one")
    if not shown(d1p["recount"]["DF3_as_resolved"]["strict|DF1"]["point"]["numerator_effect"]) < ne:
        fail("counting DF3 as resolved lowers the D1 difference")
    if not all(shown(d2p["censoring"]["no_unresolved_in_study_period"][mode]["point"]["numerator_effect"]) == 0
               and d2p["censoring"]["no_unresolved_in_study_period"][mode]["counts"]["n"]
               == d2p["censoring"]["no_unresolved_in_study_period"][mode]["counts"]["resolved"]
               for mode in D2_MODES):
        fail("removing all four D2 study-period endings leaves no unresolved task and a difference of 0")
    if not shown(d1p["cv3"]["strict|DF1"]["numerator_effect"]["interval"][0]) > 0:
        fail("the D1 CV3 interval lies above 0")
    if not all(shown(d2p["cv3"][mode]["numerator_effect"]["interval"][0]) < 0 for mode in D2_MODES):
        fail("both D2 CV3 intervals reach below 0")
    lodo = d1p["lodo"]
    if not all(shown(lo["numerator_effect_min"]) > 0 for lo in lodo.values()):
        fail("leaving out any one D1 developer leaves the difference positive")
    if not number(d2p["lodo"]["table5_plus_text"]["numerator_effect_min"]) == 0:
        fail("leaving out one D2 developer can remove the table+text difference")
    for mode in ("table5", "table5_plus_text"):
        if not shown(d2p["cr2_bm"][mode]["numerator_effect"]["interval"][0]) < 0:
            fail("both D2 CR2 intervals reach below 0")
    d2r = m["d2"]["results"]
    flip = d2p["recount"]["P1TA_unresolved"]
    if not shown(flip["table5"]["point"]["numerator_effect"]) > shown(d2r["table5"]["point"]["numerator_effect"]):
        fail("counting P1TA as unresolved raises the table-only D2 value")
    if shown(flip["table5_plus_text"]["point"]["numerator_effect"]) != shown(
            d2r["table5_plus_text"]["point"]["numerator_effect"]):
        fail("counting P1TA as unresolved leaves the table+text D2 value unchanged")
    if shown(d2p["text_drop"]["no_P1TA"]["point"]["numerator_effect"]) != shown(
            d2r["table5_plus_text"]["point"]["numerator_effect"]):
        fail("not counting P1TA as consulted leaves the table+text D2 value unchanged")


def claims(m: dict, put) -> None:
    """Qualitative statements made in the text, judged on the printed values where the
    text reads the printed values, and on integer counts where it reads counts."""
    d1 = dict(m["d1"]["results"])
    d2 = dict(m["d2"]["results"])
    cells = list(d1.values()) + list(d2.values())

    def point(r, key):
        return r["point"][key]

    def ivl(r, key):
        return r["cluster_bootstrap"]["intervals"][key]

    # Conditioning effect: printed point estimate negative and printed interval containing 0.
    if not all(shown(point(r, "conditioning_effect")) < 0 for r in cells):
        fail("every conditioning-effect point estimate is negative")
    if not all(shown(ivl(r, "conditioning_effect")[0]) <= 0 <= shown(ivl(r, "conditioning_effect")[1])
               for r in cells):
        fail("every conditioning-effect interval contains 0")
    ce = sorted(point(r, "conditioning_effect") for r in cells)
    put("all/ce/max", pct(ce[-1]))   # closest to zero
    put("all/ce/min", pct(ce[0]))    # furthest from zero
    put("all/cells", len(cells))
    # The abstract says that restricting to resolved episodes *raised* the D1 measure (A|R > U)
    # and prints the size without a sign; the sign is the check above (every point estimate
    # of the conditioning difference U - A|R is negative).
    put("d1/strict/DF1/ceabs", pct(-point(d1["strict|DF1"], "conditioning_effect")))
    # "two opposite differences largely cancelled" (abstract, RQ2): in D1 (strict, DF1) the
    # conditioning difference is less than half the smaller of its two parts (2026-11-22).
    # "Largely" is read as "more than half of the smaller part cancels"; the abstract states it
    # for the primary definitions only (the 3.5 points it prints are this cell).
    p1 = d1["strict|DF1"]["point"]
    if not (p1["numerator_effect"] > 0 > p1["denominator_only_effect"]
            and abs(p1["conditioning_effect"]) < 0.5 * min(p1["numerator_effect"],
                                                          -p1["denominator_only_effect"])):
        fail("D1 strict, DF1: two opposite differences largely cancel")
    # Fig. 1 caption (2026-12-16): in D1 (strict, DF1) A|R exceeds U "because q < A|R, although
    # the dark area is not zero" -- checked from the four counts the figure is drawn from.
    cf = d1["strict|DF1"]["counts"]
    a_f, s_f, n_f = cf["resolved_no_consult"], cf["resolved"], cf["n"]
    b_f = cf["no_consult"] - a_f
    if not (0 < s_f < n_f and b_f > 0 and b_f / (n_f - s_f) < a_f / s_f
            and a_f / s_f > cf["no_consult"] / n_f):
        fail("Fig. 1: D1 strict, DF1 has q < A|R, A|R > U and b > 0")
    # b/(a+b): the unresolved share among unconsulted units (2026-11-21, Deviations 11; a ratio of
    # counts already reported, not a new analysis). Also the DF3 part of b over all N episodes.
    for pre, r in (("d1/strict/DF1", d1["strict|DF1"]), ("d2/table5", d2["table5"]),
                   ("d2/text", d2["table5_plus_text"])):
        c = r["counts"]
        b = c["no_consult"] - c["resolved_no_consult"]
        put(pre + "/bshare", pct(b / c["no_consult"]))
        if not 0 < b < c["no_consult"]:
            fail("some but not all unconsulted units ended unresolved")
    c1 = d1["strict|DF1"]["counts"]
    put("d1/strict/DF1/dfthreecontrib", pct(d1["strict|DF1"]["unresolved_no_consult_by_code"]["DF3"] / c1["n"]))
    # The same range per dataset (the two datasets differ in unit and meaning; RQ2 reports
    # them separately).
    for ds, group in (("d1", d1), ("d2", d2)):
        ce_ds = sorted(point(r, "conditioning_effect") for r in group.values())
        put(f"{ds}/ce/max", pct(ce_ds[-1]))
        put(f"{ds}/ce/min", pct(ce_ds[0]))
        put(f"{ds}/ce/cells", len(ce_ds))
    # Denominator-only effect: printed interval entirely below 0.
    if not all(shown(ivl(r, "denominator_only_effect")[1]) < 0 for r in cells):
        fail("every denominator-only-effect interval lies below 0")
    # Numerator effect: D1 printed lower ends above 0; D2 lower ends print as 0.0.
    if not all(shown(ivl(r, "numerator_effect")[0]) > 0 for r in d1.values()):
        fail("every D1 numerator-effect interval lies above 0")
    if not all(number(ivl(r, "numerator_effect")[0]) == 0 for r in d2.values()):
        fail("every D2 numerator-effect interval starts at 0")
    if not all(number(r["p_replicate_without_numerator_units"]) > 0.025 for r in d2.values()):
        fail("in D2 the probability of a replicate without such tasks is above 2.5%")
    ne = sorted(point(r, "numerator_effect") for r in d1.values())
    put("d1/ne/min", pct(ne[0]))
    put("d1/ne/max", pct(ne[-1]))
    put("d1/cells", len(d1))
    # Under DF1, the fresh-defect component is the same under all four consultation rules
    # and equals the smallest DF1 numerator effect (committed contributes 0 there). Counts.
    st = m["d1"]["strata_by_origin"]
    n1 = d1["strict|DF1"]["counts"]["n"]
    for mode, s in st.items():
        if s["committed"]["counts"]["n"] + s["fresh"]["counts"]["n"] != n1:
            fail(f"strata {mode} partition the {n1} episodes")
    fresh_b = {mode: s["fresh"]["counts"]["no_consult"] - s["fresh"]["counts"]["resolved_no_consult"]
               for mode, s in st.items()}
    if len(set(fresh_b.values())) != 1:
        fail(f"fresh-defect unresolved-unconsulted count is the same under all rules: {fresh_b}")
    fb = next(iter(fresh_b.values()))
    if min(d1[f"{mode}|DF1"]["unresolved_no_consult"] for mode in st) != fb:
        fail("the smallest DF1 numerator effect equals the fresh-defect component")
    put("d1/freshb", fb)
    put("d1/freshshare", pct(fb / n1))
    # Most unresolved, unconsulted episodes (strict, DF1) end with DF3 ("return later").
    by_code = d1["strict|DF1"].get("unresolved_no_consult_by_code") or {}
    if not by_code or max(by_code, key=by_code.get) != "DF3" or 2 * by_code["DF3"] <= sum(by_code.values()):
        fail(f"most unresolved, unconsulted episodes end with DF3: {by_code}")
    # Pooled (strict, DF1): consultation more common among unresolved episodes; the committed
    # stratum reverses it; the fresh stratum keeps the pooled direction.
    s = st["strict"]
    k1, n1r = s["committed"]["consulted_among_resolved"]
    k2, n2u = s["committed"]["consulted_among_unresolved"]
    if not k1 * n2u > k2 * n1r:
        fail("committed (strict): consultation more common among resolved than unresolved")
    if not (n1r == n2u and k1 - k2 == 1):
        fail("committed (strict): the reversal is a difference of a single episode")
    # D2 table+text: the denominator-only effect outweighs the numerator effect (no cancelling).
    tt_point = m["d2"]["results"]["table5_plus_text"]["point"]
    if not abs(tt_point["denominator_only_effect"]) > 2 * abs(tt_point["numerator_effect"]):
        fail("D2 table+text: the numerator effect is much smaller than the denominator-only effect")
    f1, m1 = s["fresh"]["consulted_among_resolved"]
    f2, m2 = s["fresh"]["consulted_among_unresolved"]
    if not f2 * m1 > f1 * m2:
        fail("fresh (strict): consultation more common among unresolved than resolved")
    c = d1["strict|DF1"]["counts"]
    unres = c["n"] - c["resolved"]
    cu = unres - d1["strict|DF1"]["unresolved_no_consult"]
    cr = c["resolved"] - c["resolved_no_consult"]
    if not cu * c["resolved"] > cr * unres:
        fail("pooled (strict, DF1): consultation more common among unresolved than resolved")
    # Committed-defect episodes were both more often unresolved and more often consulted (strict).
    com, fre = s["committed"]["counts"], s["fresh"]["counts"]
    com_consulted = com["n"] - com["no_consult"]
    fre_consulted = fre["n"] - fre["no_consult"]
    if not (com["n"] - com["resolved"]) * fre["n"] > (fre["n"] - fre["resolved"]) * com["n"]:
        fail("committed episodes were more often unresolved than fresh ones")
    if not com_consulted * fre["n"] > fre_consulted * com["n"]:
        fail("committed episodes were more often consulted than fresh ones (strict)")
    put("d1/origin/committed/unres", f"{com['n'] - com['resolved']}/{com['n']}")
    put("d1/origin/fresh/unres", f"{fre['n'] - fre['resolved']}/{fre['n']}")
    put("d1/origin/committed/cons", f"{com_consulted}/{com['n']}")
    put("d1/origin/fresh/cons", f"{fre_consulted}/{fre['n']}")
    # EMSE 2023 reproduction, as stated in the text.
    rep = m["d1"]["reproduce_emse2023"]
    ok = {mode: {r["item"]: r["match"] for r in rep[mode]["rows"]} for mode in rep}
    with_it, without_it = ("ot2", "ot2u"), ("strict", "u")
    if any(rep[mode]["matched"] == rep[mode]["items"] for mode in rep):
        fail("no consultation rule reproduces every EMSE 2023 item")
    if len({rep[k]["matched"] for k in ("u", "ot2", "ot2u")}) != 1 or \
            not rep["strict"]["matched"] > rep["u"]["matched"]:
        fail("strict reproduces the most items; the three other rules tie")
    if not all(ok[mm]["time_share_top23"] and ok[mm]["short_with_consult"] for mm in ok):
        fail("the time share and the short-episode figure are reproduced under every rule")
    if not (all(ok[mm]["committed_with_consult"] for mm in with_it)
            and not any(ok[mm]["committed_with_consult"] for mm in without_it)):
        fail("'all committed consulted' is reproduced only with issue-tracker activities")
    for item in ("fresh_with_consult", "developers_with_consult"):
        if any(ok[mm][item] for mm in with_it) or not any(ok[mm][item] for mm in without_it):
            fail(f"{item} is reproduced only without issue-tracker activities")
    if any(ok[mm][item] for mm in ok for item in ("activities", "episodes_with_consult", "long_with_consult")):
        fail("activities, episodes consulted and long episodes consulted are reproduced under no rule")
    put("emse/items", next(iter(rep.values()))["items"])
    # Arithmetic between the reported figures (RQ4): with the preprint's committed and fresh
    # counts (the shared coding gives the same), "all committed" and the reported fresh share
    # do not add up to the reported overall share. Reported values, not our coding.
    reported = {r["item"]: r["reported"] for r in rep["strict"]["rows"]}
    gate = {c["name"]: c["observed"] for c in m["d1_gate_v1"]}
    n_com, n_fre = gate["committed-defect episodes"], gate["fresh-defect episodes"]
    if number(reported["committed_with_consult"]) != 1.0:
        fail("the journal version reports consultation in all committed episodes")
    fresh_pct = round(100 * number(reported["fresh_with_consult"]))
    fits = [k for k in range(n_fre + 1) if round(100 * k / n_fre) == fresh_pct]
    if len(fits) != 1:
        fail(f"the reported fresh share identifies one count of fresh episodes, got {fits}")
    total = n_com + fits[0]
    n_all = n_com + n_fre
    if round(100 * total / n_all) == round(100 * number(reported["episodes_with_consult"])):
        fail("the reported committed and fresh shares do not add up to the reported overall share")
    put("emse/arith/fresh", fits[0])
    put("emse/arith/n", total)
    put("emse/arith/pct", pct(total / n_all))
    # D2: adding the text-described consultations halves the numerator effect (same n, b > 0),
    # and the unresolved, unconsulted tasks come from k developers, k from ((K - k)/K)^K.
    t5, tt = d2["table5"], d2["table5_plus_text"]
    b_table, b_text = t5["unresolved_no_consult"], tt["unresolved_no_consult"]
    if t5["counts"]["n"] != tt["counts"]["n"] or b_text <= 0 or b_table != 2 * b_text:
        fail(f"adding text-described consultations halves the D2 numerator effect ({b_table} -> {b_text})")
    for mode, key in (("table5", "table5"), ("table5_plus_text", "text")):
        r = d2[mode]
        big_k = r["cluster_bootstrap"]["clusters"]
        p0 = r["p_replicate_without_numerator_units"]
        fits = [k for k in range(1, r["unresolved_no_consult"] + 1)
                if abs(((big_k - k) / big_k) ** big_k - p0) <= 5e-7 + 1e-12]
        if len(fits) != 1:
            fail(f"D2 {mode}: p0 {p0} identifies one k in 1..b, got {fits}")
        put(f"d2/{key}/k", fits[0])


def render(pairs: list[tuple[str, str]]) -> str:
    lines = ["% Generated by paper/make_results.py from results/metrics.json. Do not edit.",
             "% build.sh regenerates this file and requires it to be identical."]
    for key, value in pairs:
        lines.append(f"\\expandafter\\def\\csname r@{key}\\endcsname{{{value}}}")
    return "\n".join(lines) + "\n"


def selftest(m: dict) -> int:
    """Each mutation must stop build(); the unmodified metrics must pass."""
    failures = []

    def expect_stop(name, mutate, reason):
        """The mutation must stop build() for the intended reason, not for another one."""
        mm = copy.deepcopy(m)
        mutate(mm)
        try:
            build(mm)
        except SystemExit as e:
            if reason in str(e):
                print(f"  [PASS] {name} -- stopped: {e}")
            else:
                print(f"  [FAIL] {name} -- stopped for another reason: {e}")
                failures.append(name)
            return
        print(f"  [FAIL] {name} -- not stopped")
        failures.append(name)

    def expect_pass(name, mutate):
        mm = copy.deepcopy(m)
        mutate(mm)
        try:
            build(mm)
            print(f"  [PASS] {name} -- passes")
        except SystemExit as e:
            print(f"  [FAIL] {name} -- stopped: {e}")
            failures.append(name)

    def res(mm, ds, key):
        return mm[ds]["results"][key]

    def setp(path, value):
        def f(mm):
            node = mm
            for p in path[:-1]:
                node = node[p]
            node[path[-1]] = value
        return f

    try:
        build(copy.deepcopy(m))
        print("  [PASS] unmodified metrics pass")
    except SystemExit as e:
        print(f"  [FAIL] unmodified metrics stopped: {e}")
        failures.append("unmodified")
    def ivl(mm, ds, key, measure):
        return res(mm, ds, key)["cluster_bootstrap"]["intervals"][measure]

    def strata(mm, origin):
        return mm["d1"]["strata_by_origin"]["strict"][origin]

    expect_pass("conditioning-effect interval with an upper end printing as 0.0",
                lambda mm: ivl(mm, "d1", "strict|DF1", "conditioning_effect").__setitem__(1, 0.0004))
    expect_stop("conditioning effect made positive",
                lambda mm: res(mm, "d2", "table5")["point"].__setitem__("conditioning_effect", 0.01),
                "point estimate is negative")
    expect_stop("conditioning-effect interval excluding 0",
                lambda mm: ivl(mm, "d1", "u|DF1", "conditioning_effect").__setitem__(1, -0.001),
                "interval contains 0")
    expect_stop("D1 numerator-effect lower end printing as 0.0",
                lambda mm: ivl(mm, "d1", "strict|DF1", "numerator_effect").__setitem__(0, 0.0004),
                "D1 numerator-effect interval lies above 0")
    expect_stop("denominator-only upper end printing as -0.0",
                lambda mm: ivl(mm, "d1", "u|DF1", "denominator_only_effect").__setitem__(1, -0.0003),
                "denominator-only-effect interval lies below 0")
    expect_stop("D2 numerator-effect lower end above 0",
                lambda mm: ivl(mm, "d2", "table5", "numerator_effect").__setitem__(0, 0.001),
                "D2 numerator-effect interval starts at 0")
    expect_stop("D2 table and table+text on different n",
                lambda mm: res(mm, "d2", "table5")["counts"].__setitem__("n", 30),
                "halves the D2 numerator effect")
    expect_stop("D2 p0 below 2.5%",
                lambda mm: res(mm, "d2", "table5").__setitem__("p_replicate_without_numerator_units", 0.0),
                "above 2.5%")
    expect_stop("D2 p0 not of the form ((K-k)/K)^K",
                lambda mm: res(mm, "d2", "table5").__setitem__("p_replicate_without_numerator_units", 0.2),
                "identifies one k")
    expect_stop("empty gate list", setp(["d2_gate"], []), "no checks recorded")
    expect_stop("value with a TeX special character",
                lambda mm: mm["d1"]["reproduce_emse2023"]["strict"]["rows"][2].__setitem__("observed_text", "19%89"),
                "value not allowed")
    expect_stop("value that would print a hyphen as a minus sign",
                lambda mm: mm["d1"]["reproduce_emse2023"]["strict"]["rows"][2].__setitem__("observed_text", "-3.4"),
                "value not allowed")
    expect_stop("inconsistent counts (more resolved-unconsulted than resolved)",
                lambda mm: res(mm, "d2", "table5_plus_text")["counts"].__setitem__("resolved", 0),
                "inconsistent counts")
    expect_stop("zero resolved units (a share would be undefined)",
                lambda mm: res(mm, "d2", "table5_plus_text").__setitem__(
                    "counts", {"n": 17, "resolved": 0, "no_consult": 1, "resolved_no_consult": 0}),
                "denominator is 0")
    expect_stop("undefined point estimate (null in metrics.json)",
                lambda mm: res(mm, "d2", "table5_plus_text")["point"].__setitem__("R1", None),
                "not a finite number")
    expect_stop("end-code breakdown not adding up",
                lambda mm: res(mm, "d1", "strict|DF1")["unresolved_no_consult_by_code"].__setitem__("DF3", 7),
                "does not add up")
    expect_stop("unexpected end code",
                lambda mm: res(mm, "d1", "strict|DF1").__setitem__(
                    "unresolved_no_consult_by_code", {"DF2": 1, "DF3": 8, "none": 1}),
                "unexpected end codes")
    expect_stop("DF3 no longer the majority",
                lambda mm: res(mm, "d1", "strict|DF1").__setitem__(
                    "unresolved_no_consult_by_code", {"DF2": 5, "DF3": 4, "DF5": 1}),
                "most unresolved, unconsulted episodes end with DF3")
    expect_stop("committed reversal larger than one episode",
                lambda mm: strata(mm, "committed").__setitem__("consulted_among_unresolved", [2, 5]),
                "difference of a single episode")
    expect_stop("fresh stratum reversing the pooled direction",
                lambda mm: strata(mm, "fresh").__setitem__("consulted_among_unresolved", [1, 11]),
                "fresh (strict)")
    expect_stop("D2 table+text effects no longer far apart",
                lambda mm: res(mm, "d2", "table5_plus_text")["point"].__setitem__("denominator_only_effect", -0.08),
                "much smaller than the denominator-only effect")
    expect_stop("committed figure reproduced without issue-tracker activities",
                lambda mm: mm["d1"]["reproduce_emse2023"]["strict"]["rows"][3].__setitem__("match", True),
                "only with issue-tracker activities")
    print("Post-review statements")
    expect_stop("CR2 interval narrower than the bootstrap interval",
                setp(["post_review", "d1", "cr2_bm", "strict|DF1", "numerator_effect", "interval"], [0.08, 0.14]),
                "wider than the bootstrap")
    expect_stop("removing DF3 leaves most of the difference",
                setp(["post_review", "d1", "censoring", "no_DF3", "strict|DF1", "point", "numerator_effect"], 0.09),
                "rests on DF3")
    expect_stop("counting DF3 as resolved does not lower the difference",
                setp(["post_review", "d1", "recount", "DF3_as_resolved", "strict|DF1", "point", "numerator_effect"],
                     0.2), "lowers the D1 difference")
    expect_stop("a D1 CV3 interval reaching below 0",
                setp(["post_review", "d1", "cv3", "strict|DF1", "numerator_effect", "interval"], [-0.01, 0.2]),
                "CV3 interval lies above 0")
    expect_stop("a D2 CV3 interval above 0",
                setp(["post_review", "d2", "cv3", "table5_plus_text", "numerator_effect", "interval"], [0.01, 0.2]),
                "D2 CV3 intervals reach below 0")
    expect_stop("a D2 CR2 interval above 0",
                setp(["post_review", "d2", "cr2_bm", "table5", "numerator_effect", "interval"], [0.01, 0.3]),
                "reach below 0")
    expect_stop("P1TA recount changes the table+text value",
                setp(["post_review", "d2", "recount", "P1TA_unresolved", "table5_plus_text", "point",
                      "numerator_effect"], 0.2), "table+text D2 value unchanged")
    expect_stop("an unresolved D2 task left after removing the four study-period endings",
                setp(["post_review", "d2", "censoring", "no_unresolved_in_study_period", "table5", "point",
                      "numerator_effect"], 0.077), "leaves no unresolved task")
    print("Revision statements (2026-11)")
    expect_stop("reported shares that add up (RQ4 arithmetic)",
                lambda mm: mm["d1"]["reproduce_emse2023"]["strict"]["rows"][2].__setitem__("reported", 0.25),
                "do not add up to the reported overall share")
    expect_stop("journal version not reporting all committed episodes consulted",
                lambda mm: mm["d1"]["reproduce_emse2023"]["strict"]["rows"][3].__setitem__("reported", 0.9),
                "reports consultation in all committed episodes")
    expect_stop("activities matching the journal version exactly",
                lambda mm: [r.__setitem__("observed", r["reported"]) for md in mm["d1"]["reproduce_emse2023"].values()
                            for r in md["rows"] if r["item"] == "activities"],
                "differs from the journal version's by one")
    expect_stop("a D1 developer whose removal leaves no difference",
                lambda mm: mm["post_review"]["d1"]["lodo"]["strict|DF1"].__setitem__("numerator_effect_min", 0.0),
                "leaving out any one D1 developer leaves the difference positive")
    expect_stop("no D2 developer whose removal leaves no table+text difference",
                lambda mm: mm["post_review"]["d2"]["lodo"]["table5_plus_text"].__setitem__("numerator_effect_min", 0.01),
                "can remove the table+text difference")
    expect_stop("no post_review section",
                lambda mm: mm.pop("post_review"), "no post_review section")
    print("Literature search (supplement tables)")
    cite0, kw0 = read_tsv(LIT / "citing-works.tsv"), read_tsv(LIT / "keyword-hits.tsv")

    def lit_case(name, cite, kw, reason):
        try:
            literature(lambda k, v: None, cite, kw)
            print(f"  [FAIL] {name} -- not stopped")
            failures.append(name)
        except SystemExit as e:
            ok = reason in str(e)
            print(f"  [{'PASS' if ok else 'FAIL'}] {name} -- stopped: {e}")
            if not ok:
                failures.append(name)

    lit_case("a citing work marked INSTANCE",
             [dict(cite0[0], status="INSTANCE")] + cite0[1:], kw0, "no citing work meets")
    lit_case("the keyword instance downgraded to NEAR",
             cite0, [dict(r, status="NEAR") if r["status"] == "INSTANCE" else r for r in kw0], "exactly one")
    lit_case("a second keyword instance",
             cite0, [dict(r, status="INSTANCE") if r["status"] == "NEAR" else r for r in kw0], "exactly one")
    lit_case("an unknown status", [dict(cite0[0], status="MAYBE")] + cite0[1:], kw0, "unknown status")
    print("Counts quoted from other papers")
    for name, src, reason in (
            ("Hellas et al. with most submissions passing",
             dict(HELLAS_2023, passed=70000, failed=50583), "more than half"),
            ("Hellas et al. counts that do not add up",
             dict(HELLAS_2023, failed=63000), "passed + failed")):
        try:
            external_examples(lambda k, v: None, src)
            print(f"  [FAIL] {name} -- not stopped")
            failures.append(name)
        except SystemExit as e:
            ok = reason in str(e)
            print(f"  [{'PASS' if ok else 'FAIL'}] {name} -- stopped: {e}")
            if not ok:
                failures.append(name)

    print("Revision statements (2026-11-22)")
    expect_stop("D2 table-only count no longer twice the table+text count",
                lambda mm: (res(mm, "d2", "table5").__setitem__("unresolved_no_consult", 3),
                            res(mm, "d2", "table5")["counts"].__setitem__("no_consult", 12)),
                "halves the D2 numerator effect")
    expect_stop("D1 differences that no longer largely cancel",
                lambda mm: res(mm, "d1", "strict|DF1")["point"].__setitem__("conditioning_effect", -0.07),
                "largely cancel")
    print("Revision statements (2026-12-16)")
    # Unresolved episodes mostly unconsulted: q = 14/16 > A|R = 60/73, so A|R < U.
    expect_stop("D1 with q above A|R (Fig. 1 caption)",
                lambda mm: (res(mm, "d1", "strict|DF1")["counts"].__setitem__("no_consult", 74),
                            res(mm, "d1", "strict|DF1").__setitem__("unresolved_no_consult", 14),
                            res(mm, "d1", "strict|DF1")["unresolved_no_consult_by_code"].__setitem__("DF3", 12)),
                "Fig. 1:")
    # No unresolved unconsulted episode (b = 0): q < A|R and A|R > U still hold, only b > 0 fails.
    expect_stop("D1 with no unresolved unconsulted episode (Fig. 1 caption)",
                lambda mm: (res(mm, "d1", "strict|DF1")["counts"].__setitem__("no_consult", 60),
                            res(mm, "d1", "strict|DF1").__setitem__("unresolved_no_consult", 0),
                            res(mm, "d1", "strict|DF1").__setitem__(
                                "unresolved_no_consult_by_code",
                                {k: 0 for k in res(mm, "d1", "strict|DF1")["unresolved_no_consult_by_code"]})),
                "Fig. 1:")
    with DERIVED.open(encoding="utf-8", newline="") as f:
        rows0 = list(csv.DictReader(f))
    flip = next(i for i, x in enumerate(rows0) if x["end_code"] == "DF3" and x["consulted_strict"] == "0")
    for name, rows in (
            ("derived table with one unresolved episode recoded as DF1",
             [dict(x, end_code="DF1") if i == flip else x for i, x in enumerate(rows0)]),
            ("derived table with one episode missing", rows0[1:]),
            ("derived table with an unknown end code that leaves the counts unchanged",
             [dict(x, end_code="DF9") if i == flip else x for i, x in enumerate(rows0)]),
            ("derived table with a blank consultation flag",
             [dict(x, consulted_ot2="") if x["consulted_ot2"] == "1" and i == next(
                 j for j, y in enumerate(rows0) if y["consulted_ot2"] == "1") else x
              for i, x in enumerate(rows0)])):
        try:
            derived_table(m, rows)
            print(f"  [FAIL] {name} -- not stopped")
            failures.append(name)
        except SystemExit as e:
            ok = "derived D1 table" in str(e)
            print(f"  [{'PASS' if ok else 'FAIL'}] {name} -- stopped: {e}")
            if not ok:
                failures.append(name)

    print(f"make_results selftest: {'OK' if not failures else str(len(failures)) + ' FAILED'}")
    return 1 if failures else 0


def main() -> int:
    m = json.loads(METRICS.read_text(encoding="utf-8"))
    if "--selftest" in sys.argv[1:]:
        return selftest(m)
    text = render(build(m))
    if "--stdout" in sys.argv[1:]:
        sys.stdout.buffer.write(text.encode("utf-8"))
    else:
        OUT.write_bytes(text.encode("utf-8"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
