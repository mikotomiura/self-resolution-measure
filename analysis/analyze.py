#!/usr/bin/env python3
"""Unconsulted share vs unaided-resolution share on two public debugging datasets.

    python analysis/analyze.py --out results          # gates, then all results
    python analysis/analyze.py --selftest             # do the gates and controls bite?

Definitions: config.json (committed before this code produced results/; most point estimates
were known earlier from exploratory work, see NOTES.md, 'Freeze'). The manuscript calls the
measures U (R0 here), A (R0_prime) and A|R (R1).
Standard library only.
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import d1  # noqa: E402
import d2  # noqa: E402
import derived  # noqa: E402
import post_review  # noqa: E402
from stats import (Unit, counts, measures_from_counts, cluster_bootstrap,  # noqa: E402
                   bootstrap_draws, summarise, MEASURES, INTERVAL)

ROOT = Path(__file__).resolve().parent.parent
RESOLVED_SETS = {"DF1": ("DF1",), "DF1+DF2": ("DF1", "DF2")}

# The submitted version (tag submission-2026-09-29). Analyses added later live under
# config 'post_review_additions' and results 'post_review'; everything else must stay as it was.
# FROZEN_CONFIG_SHA256: config.json without '_comment' and 'post_review_additions', serialised
# by frozen_config_digest(). SUBMITTED_METRICS_SHA256: results/metrics.json of that tag.
FROZEN_CONFIG_SHA256 = "36f925963a6f6c1ec0433d51bcfae1fc8aaf71e708ec0b1e0f34795131a77986"
SUBMITTED_METRICS_SHA256 = "f13cd9e462f3fe1bd879be814d0e9ce82c8d3b1dcae3d13eefb28b2efff7b8fe"
POST_KEY = "post_review"


def frozen_config_digest(cfg: dict) -> str:
    frozen = {k: v for k, v in cfg.items() if k not in ("_comment", "post_review_additions")}
    return hashlib.sha256(json.dumps(frozen, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()


def metrics_text(metrics: dict) -> str:
    return json.dumps(metrics, indent=2, sort_keys=True, ensure_ascii=False) + "\n"


def submitted_fields_unchanged(metrics: dict) -> bool:
    """True if the metrics without the post-review key are byte-identical to the submitted file."""
    frozen = {k: v for k, v in metrics.items() if k != POST_KEY}
    return hashlib.sha256(metrics_text(frozen).encode("utf-8")).hexdigest() == SUBMITTED_METRICS_SHA256


def load_config() -> tuple[dict, str]:
    cfg = json.loads((ROOT / "config.json").read_text(encoding="utf-8"))
    seed = (ROOT / cfg["seed_file"]).read_text(encoding="utf-8").strip()
    return cfg, seed


def check_config(cfg: dict) -> list[str]:
    """The frozen config and the code constants must say the same thing (fail closed)."""
    c1, c2, b = cfg["d1"], cfg["d2"], cfg["bootstrap"]
    want_resolved = [c1["resolved"]["primary"]] + c1["resolved"]["sensitivity"]
    problems = []
    if [list(v) for v in RESOLVED_SETS.values()] != want_resolved:
        problems.append(f"resolved sets {list(RESOLVED_SETS.values())} != config {want_resolved}")
    if list(d1.CONSULT_MODES) != [c1["consultation"]["primary"]] + c1["consultation"]["sensitivity"]:
        problems.append("d1 consultation modes differ from config")
    if list(d2.CONSULT_MODES) != [c2["consultation"]["primary"]] + c2["consultation"]["sensitivity"]:
        problems.append("d2 consultation modes differ from config")
    if c1["episode"]["top_level_title"] != d1.TOP_LEVEL_TITLE:
        problems.append("episode top-level title differs from config")
    if b["interval"] != INTERVAL:
        problems.append("bootstrap interval differs from config")
    if b["resampling_unit"] != "developer" or d1.CLUSTER_KEY not in c1["cluster"] \
            or c2["cluster"] != d2.CLUSTER_COLUMN:
        problems.append("cluster keys differ from config")
    if c2["resolved"] != f"resolved == '{d2.RESOLVED_VALUE}'":
        problems.append("d2 resolved rule differs from config")
    if set(cfg["measures"]) != set(MEASURES):
        problems.append("measure names differ from config")
    if frozen_config_digest(cfg) != FROZEN_CONFIG_SHA256:
        problems.append("the frozen part of config.json differs from the submitted version")
    return problems


def load_sessions(cfg: dict) -> list:
    path = ROOT / cfg["d1"]["input"]
    data = path.read_bytes()
    got = hashlib.sha256(data).hexdigest()
    if got != cfg["d1"]["input_sha256"]:
        raise SystemExit(f"input hash mismatch for {path}: {got}")
    return json.loads(data.decode("utf-8"))


def clean(x):
    """Round floats and turn NaN into null so that the JSON is stable and valid."""
    if isinstance(x, float):
        return None if math.isnan(x) else round(x, 6)
    if isinstance(x, dict):
        return {k: clean(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [clean(v) for v in x]
    return x


# ---------------------------------------------------------------------------
# D1
# ---------------------------------------------------------------------------
def run_d1(cfg: dict, seed: str, sessions: list) -> tuple[dict, list[dict]]:
    c1 = cfg["d1"]
    diag: dict = {}
    episodes = d1.build_episodes(sessions, diag)
    checks = d1.gate_v1(episodes, diag, c1["gate_v1"], sessions)
    if not all(c["ok"] for c in checks):
        return {}, checks

    boot = cfg["bootstrap"]
    results = {}
    for mode in d1.CONSULT_MODES:
        for rlabel, rcodes in RESOLVED_SETS.items():
            units = d1.to_units(episodes, mode, rcodes)
            summary = summarise(units, boot["replicates"], f"{seed}:d1:{mode}:{rlabel}", boot["level"])
            # Added after the 2026-09-28 manuscript review (NOTES.md, Deviations 7): which
            # outcome codes end the unresolved, unconsulted episodes. Descriptive only.
            by_code = _outcome_codes([e for e in episodes
                                      if not d1.is_resolved(e, rcodes) and not d1.consult_subs(e, mode)])
            if sum(by_code.values()) != summary["unresolved_no_consult"]:
                raise SystemExit(f"{mode}|{rlabel}: end-code breakdown does not add up")
            summary["unresolved_no_consult_by_code"] = by_code
            results[f"{mode}|{rlabel}"] = summary
    out = {
        "primary": f"{c1['consultation']['primary']}|DF1",
        "results": results,
        "strata_by_origin": {m: d1.strata(episodes, m, ("DF1",)) for m in d1.CONSULT_MODES},
        "reproduce_emse2023": d1.reproduce_emse(episodes, c1["reproduce_emse2023"],
                                                c1["short_long_quartile"]["short_n"],
                                                c1["short_long_quartile"]["long_n"]),
        "outcome_codes": _outcome_codes(episodes),
        "developers": len({e["cluster"] for e in episodes}),
        "diagnostics": {
            "same_start_debugging_blocks": diag["same_start_debugging_blocks"],
            "zero_length_episodes": sum(d1.episode_seconds(e) == 0 for e in episodes),
        },
    }
    return out, checks


def _outcome_codes(episodes: list[dict]) -> dict:
    tally: dict[str, int] = {}
    for ep in episodes:
        codes = sorted(d1.last_codes(ep) & d1.DF_OUTCOME)
        key = "DF" + "/".join(map(str, codes)) if codes else "none"
        tally[key] = tally.get(key, 0) + 1
    return dict(sorted(tally.items()))


# ---------------------------------------------------------------------------
# D2
# ---------------------------------------------------------------------------
def run_d2(cfg: dict, seed: str) -> tuple[dict, list[dict], list[str]]:
    c2 = cfg["d2"]
    a_path, b_path = (ROOT / p for p in c2["transcriptions"])
    rows_a, rows_b = d2.read_rows(a_path), d2.read_rows(b_path)
    diffs = d2.compare(rows_a, rows_b)
    if diffs:
        return {}, [], diffs
    text_rows = d2.read_text_external_rows(ROOT / c2["text_external"])
    text_ids = {r["task_id"] for r in text_rows}
    checks = d2.gate(rows_a, text_ids, c2["gate"], text_rows)
    if not all(c["ok"] for c in checks):
        return {}, checks, []

    boot = cfg["bootstrap"]
    results = {}
    for mode in d2.CONSULT_MODES:
        units = d2.to_units(rows_a, mode, text_ids)
        results[mode] = summarise(units, boot["replicates"], f"{seed}:d2:{mode}", boot["level"])
    streamer_min = sum(int(r["task_time_min"]) for r in rows_a if r["group"] == "streamer")
    out = {
        "primary": c2["consultation"]["primary"],
        "results": results,
        "text_described_tasks": sorted(text_ids),
        "report_only": {
            "streamer_minutes_table4": streamer_min,
            "streamer_hours_stated": c2["report_only"]["streamer_hours"]["value"],
            "total_minutes_table4": sum(int(r["task_time_min"]) for r in rows_a),
        },
        "developers": len({r["developer_id"] for r in rows_a}),
    }
    return out, checks, []


def run_post(cfg: dict, seed: str, sessions: list) -> dict:
    """Analyses added after the submitted version (post_review.py). Called only after the gates."""
    c2 = cfg["d2"]
    rows = d2.read_rows(ROOT / c2["transcriptions"][0])
    text_ids = {r["task_id"] for r in d2.read_text_external_rows(ROOT / c2["text_external"])}
    return {
        "_note": cfg["post_review_additions"]["_comment"],
        "d1": post_review.d1_post(cfg, seed, d1.build_episodes(sessions), RESOLVED_SETS),
        "d2": post_review.d2_post(cfg, seed, rows, text_ids),
    }


# ---------------------------------------------------------------------------
# Self-test: gates must turn red on absent / broken input; controls must recover truth
# ---------------------------------------------------------------------------
def _t(sec: int) -> str:
    return f"{sec // 3600}:{sec % 3600 // 60:02d}:{sec % 60:02d}"


def synthetic_sessions(rf: int, rc: int, uf: int, uc: int) -> list:
    """rf/rc = resolved without/with consultation; uf/uc = unresolved without/with.

    The first resolved-without-consultation episode is split by an interruption
    (DF4 ... DF7) so the control also exercises the merge step.
    """
    kinds = ["rf"] * rf + ["rc"] * rc + ["uf"] * uf + ["uc"] * uc
    sessions = []
    for s_idx in range(0, len(kinds), 10):
        anns, t = [], 10
        for j, kind in enumerate(kinds[s_idx:s_idx + 10]):
            outcome = "DF1" if kind[0] == "r" else "DF3"
            subs = [{"title": "Testing the program and reading the outputs", "description": "O2",
                     "duration": {"start": {"time": _t(t)}, "end": {"time": _t(t + 5)}}}]
            if kind[1] == "c":
                subs.append({"title": d1.SEEKING, "description": "U1 U6",
                             "duration": {"start": {"time": _t(t + 5)}, "end": {"time": _t(t + 20)}}})
            if s_idx == 0 and j == 0 and kind == "rf":
                anns.append({"title": "Debugging", "description": "DF6 DF4 DF9", "subAnnotations": subs,
                             "duration": {"start": {"time": _t(t)}, "end": {"time": _t(t + 30)}}})
                anns.append({"title": "Development", "description": "",
                             "duration": {"start": {"time": _t(t + 30)}, "end": {"time": _t(t + 60)}}})
                anns.append({"title": "Debugging", "description": f"DF7 {outcome}", "subAnnotations": [],
                             "duration": {"start": {"time": _t(t + 60)}, "end": {"time": _t(t + 90)}}})
                t += 100
                continue
            anns.append({"title": "Debugging", "description": f"DF6 {outcome} DF9", "subAnnotations": subs,
                         "duration": {"start": {"time": _t(t)}, "end": {"time": _t(t + 30)}}})
            t += 40
        sessions.append({"id": f"s{s_idx}", "githubURL": f"dev{s_idx // 20}", "annotations": anns[::-1]})
    return sessions


def selftest(cfg: dict, seed: str, sessions: list) -> int:
    failures = []

    def expect(name: str, ok: bool, detail: str = "") -> None:
        print(f"  [{'PASS' if ok else 'FAIL'}] {name}{(' -- ' + detail) if detail else ''}")
        if not ok:
            failures.append(name)

    print("Config")
    problems = check_config(cfg)
    expect("frozen config and code constants agree", not problems, "; ".join(problems))

    g = cfg["d1"]["gate_v1"]
    consult_items = {"consultations per episode (max)", "consultation share of episode time (mean)",
                     "consultation share of episode time (max)", "seconds per consultation (mean)"}
    activity_items = {"debugging activities", "activities per episode (mean)"}
    print("D1 gate")
    diag: dict = {}
    checks = d1.gate_v1(d1.build_episodes(sessions, diag), diag, g, sessions)
    expect("normal data: every item green", all(c["ok"] for c in checks), f"{len(checks)} items")

    # Absent: relabel consultations (activity count unchanged), so only the
    # consultation items can turn red.
    relabelled = copy.deepcopy(sessions)
    for s in relabelled:
        for a in s["annotations"]:
            for x in a.get("subAnnotations") or []:
                if x.get("title") == d1.SEEKING:
                    x["title"] = "Relabelled"
    diag = {}
    red = {c["name"] for c in d1.gate_v1(d1.build_episodes(relabelled, diag), diag, g) if not c["ok"]}
    expect("absent: consultations relabelled -> consultation items red, activity items green",
           consult_items <= red and not (activity_items & red), f"red: {sorted(red)}")

    diag = {}
    eps = d1.build_episodes(sessions, diag, merge=False)
    red = {c["name"] for c in d1.gate_v1(eps, diag, g) if not c["ok"]}
    expect("broken: merge disabled -> episode count red", "episodes" in red and len(eps) == 109,
           f"episodes={len(eps)}, {len(red)} red")

    print("Consultation definitions (truth table)")
    cases = [
        ({"title": d1.SEEKING, "description": ""}, {"strict": 1, "u": 1, "ot2": 1, "ot2u": 1}),
        ({"title": d1.OTHERS, "description": "U3: issue tracker"}, {"strict": 0, "u": 1, "ot2": 0, "ot2u": 1}),
        ({"title": d1.OTHERS, "description": "OT2: Issue tracker"}, {"strict": 0, "u": 0, "ot2": 1, "ot2u": 1}),
        ({"title": d1.OTHERS, "description": "OT2 U1"}, {"strict": 0, "u": 1, "ot2": 1, "ot2u": 1}),
        ({"title": d1.OTHERS, "description": "OT12 OT21 OT5"}, {"strict": 0, "u": 0, "ot2": 0, "ot2u": 0}),
        ({"title": d1.OTHERS, "description": "notes"}, {"strict": 0, "u": 0, "ot2": 0, "ot2u": 0}),
        ({"title": "Interacting with a file of code(None)", "description": "U1 OT2"},
         {"strict": 0, "u": 0, "ot2": 0, "ot2u": 0}),
    ]
    bad = [(c["title"], c["description"], m) for c, want in cases for m in d1.CONSULT_MODES
           if d1.is_consult(c, m) != bool(want[m])]
    expect("is_consult matches the truth table for all 4 definitions", not bad, str(bad))
    probe = [{"id": "p", "annotations": [{"title": "Debugging", "description": "DF6 DF1",
              "duration": {"start": {"time": "0:00:01"}, "end": {"time": "0:00:09"}},
              "subAnnotations": [{"title": d1.OTHERS, "description": "OT-2 and U 3"}]}]}]
    expect("unrecognised code-like tokens are counted", d1.code_token_misses(probe) == 1)

    print("D2 transcription and gate")
    c2 = cfg["d2"]
    rows_a = d2.read_rows(ROOT / c2["transcriptions"][0])
    b_path = ROOT / c2["transcriptions"][1]
    rows_b = d2.read_rows(b_path) if b_path.exists() else []
    expect("normal: transcriptions A and B agree", b_path.exists() and not d2.compare(rows_a, rows_b),
           "B missing" if not b_path.exists() else f"{len(d2.compare(rows_a, rows_b))} diffs")
    tampered = copy.deepcopy(rows_a)
    tampered[4]["resolved"] = "Y" if tampered[4]["resolved"] == "N" else "N"
    expect("broken: one flipped cell is detected", len(d2.compare(rows_a, tampered)) == 1)
    text_rows = d2.read_text_external_rows(ROOT / c2["text_external"])
    text_ids = {r["task_id"] for r in text_rows}
    expect("normal: D2 gate green", all(c["ok"] for c in d2.gate(rows_a, text_ids, c2["gate"], text_rows)))
    red = [c["name"] for c in d2.gate(tampered, text_ids, c2["gate"], text_rows) if not c["ok"]]
    expect("broken: flipped Resolved -> D2 gate red", bool(red), f"{len(red)} red")
    flipped_text = copy.deepcopy(text_rows)
    flipped_text[0]["in_table5"] = "1" if flipped_text[0]["in_table5"] == "0" else "0"
    red = [c["name"] for c in d2.gate(rows_a, text_ids, c2["gate"], flipped_text) if not c["ok"]]
    expect("broken: in_table5 disagreeing with Table 5 -> D2 gate red",
           "text_external in_table5 agrees with Table 5" in red)
    odd = copy.deepcopy(rows_a)
    odd[0]["web_sources"] = "yes"
    red = [c["name"] for c in d2.gate(odd, text_ids, c2["gate"], text_rows) if not c["ok"]]
    expect("broken: out-of-domain flag -> D2 gate red", "values: Table 5 flags in {0, 1}" in red)

    print("Controls (synthetic, through the full D1 path)")
    diag = {}
    eps = d1.build_episodes(synthetic_sessions(60, 10, 20, 10), diag)
    m = measures_from_counts(counts(d1.to_units(eps, "strict", ("DF1",))))
    want = {"R0": 0.80, "R1": 60 / 70, "R0_prime": 0.60, "numerator_effect": 0.20,
            "denominator_only_effect": 0.60 - 60 / 70, "conditioning_effect": 0.80 - 60 / 70}
    expect("positive: known 2x2 recovered exactly (incl. one merged episode)",
           len(eps) == 100 and all(abs(m[k] - v) < 1e-12 for k, v in want.items()),
           f"episodes={len(eps)} " + ", ".join(f"{k}={m[k]:.4f}" for k in want))
    expect("positive: identity R0 - R1 = numerator + denominator-only",
           abs(m["conditioning_effect"] - m["numerator_effect"] - m["denominator_only_effect"]) < 1e-12)
    expect("positive: merge invariants hold on synthetic data",
           diag["max_open_episodes"] == 1 and diag["orphan_resumes"] == 0
           and diag["unresumed_interruptions"] == 0 and diag["temporal_violations"] == 0, str(diag))
    orphan = synthetic_sessions(10, 0, 0, 0)
    orphan[0]["annotations"].append({"title": "Debugging", "description": "DF7 DF1", "subAnnotations": [],
                                     "duration": {"start": {"time": "0:00:01"}, "end": {"time": "0:00:05"}}})
    diag = {}
    d1.build_episodes(orphan, diag)
    expect("positive: a session that starts with DF7 is counted as an orphan", diag["orphan_resumes"] == 1)
    eps = d1.build_episodes(synthetic_sessions(70, 30, 0, 0))
    m = measures_from_counts(counts(d1.to_units(eps, "strict", ("DF1",))))
    expect("negative: nothing unresolved -> numerator effect 0, R0 == R0'",
           m["numerator_effect"] == 0 and m["R0"] == m["R0_prime"])
    expect("negative: nothing unresolved -> denominator-only and conditioning effects 0",
           m["denominator_only_effect"] == 0 and m["conditioning_effect"] == 0)

    print("Bootstrap")
    one = [Unit("only", r, c) for r, c in [(True, False)] * 6 + [(False, False)] * 2 + [(True, True)] * 2]
    b = cluster_bootstrap(one, 200, "t")
    p = measures_from_counts(counts(one))
    expect("single cluster -> interval collapses to the point",
           all(abs(b["intervals"][k][0] - p[k]) < 1e-12 and abs(b["intervals"][k][1] - p[k]) < 1e-12
               for k in p))
    # Cluster A = 1 unit without consultation, cluster B = 9 units with consultation.
    # Resampling whole clusters can only give R0 in {1 (AA), 0.1 (AB), 0 (BB)};
    # resampling units would give other values.
    two = [Unit("A", True, False)] + [Unit("B", True, True)] * 9
    r0 = set(round(v, 12) for v in bootstrap_draws(two, 400, "c")["R0"])
    expect("whole clusters are resampled (R0 draws in {0, 0.1, 1})", r0 == {0.0, 0.1, 1.0}, str(sorted(r0)))
    # Clusters of different sizes and consultation shares, so that R0 varies across replicates.
    many = [Unit(f"c{k}", True, j < k // 2) for k in range(1, 8) for j in range(k)]
    expect("same seed label -> identical draws (within a run; run.sh Step 3 checks across runs)",
           bootstrap_draws(many, 300, "x") == bootstrap_draws(many, 300, "x"))
    expect("different seed labels -> different draws",
           bootstrap_draws(many, 300, "x")["R0"] != bootstrap_draws(many, 300, "y")["R0"])
    none_resolved = [Unit("A", False, False), Unit("B", True, True)]
    und = cluster_bootstrap(none_resolved, 400, "n")["undefined_replicates"]
    expect("undefined R1 is dropped for R1 only", und["R1"] > 0 and und["R0"] == 0, str(und))

    print("Post-review additions (NOTES.md, Deviations 8)")
    expect("frozen part of config.json matches the submitted version",
           frozen_config_digest(cfg) == FROZEN_CONFIG_SHA256)
    changed = copy.deepcopy(cfg)
    changed["bootstrap"]["replicates"] += 1
    expect("broken: a changed frozen config field is detected", frozen_config_digest(changed) != FROZEN_CONFIG_SHA256)
    moved = copy.deepcopy(cfg)
    moved["post_review_additions"]["d2"]["study_period_end_ids"] = ["S3TA"]
    moved["_comment"] = "changed"
    expect("post-review section and _comment are outside the frozen digest",
           frozen_config_digest(moved) == FROZEN_CONFIG_SHA256)
    unres = cfg["post_review_additions"]["d2"]["unresolved_in_study_period_ids"]
    expect("positive: the D2 censoring set is exactly the source's list of unresolved tasks (d2.gate)",
           sorted(unres) == sorted(cfg["d2"]["gate"]["unresolved_ids"]), str(unres))
    expect("broken: a censoring set with one task missing is detected",
           sorted(unres[1:]) != sorted(cfg["d2"]["gate"]["unresolved_ids"]))
    expect("broken: results with a changed submitted field are refused",
           not submitted_fields_unchanged({"seed": seed, "d1": {}}))
    # Synthetic: 60 resolved/unconsulted, 10 resolved/consulted, 20 unresolved/unconsulted,
    # 10 unresolved/consulted; every unresolved episode ends with DF3.
    syn_cfg = copy.deepcopy(cfg)
    syn_cfg["bootstrap"]["replicates"] = 50
    eps = d1.build_episodes(synthetic_sessions(60, 10, 20, 10))
    post = post_review.d1_post(syn_cfg, "t", eps, RESOLVED_SETS)
    drop = post["censoring"]["no_DF3"]["strict|DF1"]["point"]
    expect("positive: dropping DF3 leaves only resolved episodes (numerator effect 0, R0 = 60/70)",
           drop["numerator_effect"] == 0 and abs(drop["R0"] - 60 / 70) < 1e-12, str(drop["R0"]))
    rec = post["recount"]["DF3_as_resolved"]["strict|DF1"]["point"]
    expect("positive: counting DF3 as resolved gives R0' = R0 = 0.80",
           abs(rec["R0_prime"] - 0.80) < 1e-12 and abs(rec["R0"] - 0.80) < 1e-12, str(rec["R0_prime"]))
    cl = post["clusters"]["strict|DF1"]
    expect("positive: cluster profile counts every numerator unit once",
           sum(r[1] for r in cl["units_and_numerator_units_per_cluster"]) == 20
           and sum(r[0] for r in cl["units_and_numerator_units_per_cluster"]) == 100, str(cl["k"]))
    tw = post["time_weighted"]["strict|DF1"]
    # Every synthetic episode lasts 30 s except the merged one (two 30 s blocks), which is
    # resolved and unconsulted: R0' = (59 * 30 + 60) / (99 * 30 + 60).
    expect("positive: time-weighted R0' follows the episode durations",
           abs(tw["R0_prime"] - (59 * 30 + 60) / (99 * 30 + 60)) < 1e-12, str(tw["R0_prime"]))
    # Leave one developer out (Deviations 10): cluster "a" holds both unresolved, unconsulted
    # units, so dropping it must give a numerator effect of 0 and dropping "b" must give 2/6.
    lu = ([Unit("a", False, False)] * 2 + [Unit("a", True, False)] * 2
          + [Unit("b", True, False)] * 4 + [Unit("b", False, True)]
          + [Unit("c", True, True)] * 2)
    lo = post_review._lodo(lu)
    by_n = {r[0]: r for r in lo["rows"]}
    expect("positive: leaving out the developer with all unresolved, unconsulted units gives 0",
           lo["clusters_dropped"] == 3 and lo["numerator_effect_min"] == 0 and by_n[7][4] == 0,
           str(lo["rows"]))
    expect("positive: leaving out another developer keeps them (2/6, b/(a+b) = 2/4; 2/9)",
           abs(by_n[6][4] - 2 / 6) < 1e-12 and abs(by_n[6][5] - 0.5) < 1e-12
           and abs(by_n[9][4] - 2 / 9) < 1e-12
           and abs(lo["numerator_effect_max"] - 2 / 6) < 1e-12, str(by_n))
    tq = [post_review.t_quantile(0.975, 10), post_review.t_quantile(0.975, 1), post_review.t_quantile(0.975, 30)]
    expect("t quantiles match tables (2.228139, 12.706205, 2.042272)",
           all(abs(a - b) < 1e-5 for a, b in zip(tq, (2.228139, 12.706205, 2.042272))), str(tq))
    vals = [1.0] * 7 + [0.0] * 13
    single = post_review.cr2_bm_mean(vals, [f"c{i}" for i in range(20)])
    s2 = sum((v - 0.35) ** 2 for v in vals) / 19
    expect("positive: CR2-BM with clusters of size 1 -> df = N - 1 and se = s / sqrt(N)",
           abs(single["df"] - 19) < 1e-9 and abs(single["se"] - math.sqrt(s2 / 20)) < 1e-12,
           f"df={single['df']:.6f}")
    j1 = post_review.cv3_mean(vals, [f"c{i}" for i in range(20)])
    expect("positive: CV3 with clusters of size 1 -> se = s / sqrt(N), df = N - 1",
           abs(j1["se"] - math.sqrt(s2 / 20)) < 1e-12 and j1["df"] == 19, f"se={j1['se']:.6f}")
    # Hand-computed: values 1,0 (cluster a), 0 (b), 1 (c); leave-one-out means 1/2, 2/3, 1/3;
    # V = (2/3) * (0 + 1/36 + 1/36) = 1/27.
    j2 = post_review.cv3_mean([1.0, 0.0, 0.0, 1.0], ["a", "a", "b", "c"])
    expect("positive: CV3 on a hand-computed example (V = 1/27, df = 2)",
           abs(j2["se"] ** 2 - 1 / 27) < 1e-12 and j2["df"] == 2, f"V={j2['se'] ** 2:.6f}")
    # Hand-computed, with the mean of the leave-one-out means (7/12) different from the full mean
    # (3/5): values 1,1,0 (a), 0 (b), 1 (c); leave-one-out means 1/2, 3/4, 1/2;
    # V = (2/3) * (1/100 + 9/400 + 1/100) = 17/600 (centring on 7/12 would give 1/36).
    j3 = post_review.cv3_mean([1.0, 1.0, 0.0, 0.0, 1.0], ["a", "a", "a", "b", "c"])
    expect("positive: CV3 is centred on the full-sample mean (V = 17/600, not 1/36)",
           abs(j3["se"] ** 2 - 17 / 600) < 1e-12, f"V={j3['se'] ** 2:.6f}")
    expect("broken: CV3 with the clusters relabelled as units differs on that example",
           abs(post_review.cv3_mean([1.0, 0.0, 0.0, 1.0], ["a", "b", "c", "d"])["se"] ** 2 - 1 / 27) > 1e-6)
    uneven = post_review.cr2_bm_mean(vals, ["a"] * 14 + ["b", "c", "d", "e", "f", "g"])
    expect("positive: one dominant cluster lowers the Bell-McCaffrey df below K - 1",
           uneven["df"] < 6, f"df={uneven['df']:.3f}")

    # Derived episode table (Deviations 9): it must give back the analysis counts, must
    # notice a corrupted row, and must not carry source identifiers.
    real = d1.build_episodes(sessions)
    rows = derived.episode_rows(real)
    res_real = {f"{m}|{r}": {"counts": counts(d1.to_units(real, m, codes))}
                for m in d1.CONSULT_MODES for r, codes in RESOLVED_SETS.items()}
    expect("positive: the derived table recomputes all eight D1 cells",
           not derived.mismatches(rows, res_real, RESOLVED_SETS))
    back = derived.from_csv(derived.to_csv(rows))
    expect("positive: the derived table survives the CSV round trip",
           not derived.mismatches(back, res_real, RESOLVED_SETS))
    broken = copy.deepcopy(rows)
    broken[0]["consulted_strict"] = 1 - broken[0]["consulted_strict"]
    expect("broken: one flipped consultation flag -> mismatch",
           bool(derived.mismatches(broken, res_real, RESOLVED_SETS)))
    broken = copy.deepcopy(rows)
    broken[0]["end_code"] = "DF3" if broken[0]["end_code"] == "DF1" else "DF1"
    expect("broken: one changed end code -> mismatch",
           bool(derived.mismatches(broken, res_real, RESOLVED_SETS)))
    text = derived.to_csv(rows)
    leaks = sorted({s[k] for s in sessions for k in ("id", d1.CLUSTER_KEY) if str(s[k]) in text})
    expect("positive: no session id or repository address of the source appears in the table",
           not leaks and "http" not in text and "github" not in text.lower(), str(leaks[:3]))

    print(f"selftest: {'OK' if not failures else str(len(failures)) + ' FAILED'}")
    return 1 if failures else 0


# ---------------------------------------------------------------------------
# Report
# ---------------------------------------------------------------------------
def pct(x) -> str:
    return "n/a" if x is None else f"{100 * x:.1f}"


def ci(pair) -> str:
    return "n/a" if not pair or pair[0] is None else f"[{pct(pair[0])}, {pct(pair[1])}]"


def result_rows(results: dict) -> list[str]:
    lines = ["| definition | n | R0 | R1 | R0′ | numerator effect R0 − R0′ (bootstrap 95%) "
             "| denominator-only effect R0′ − R1 (bootstrap 95%) | conditioning effect R0 − R1 (bootstrap 95%) "
             "| ((K − k)/K)^K |",
             "|---|---|---|---|---|---|---|---|---|"]
    for key, r in results.items():
        c, p, bi = r["counts"], r["point"], r["cluster_bootstrap"]["intervals"]
        lines.append(
            f"| {key} | {c['n']} | {pct(p['R0'])} ({c['no_consult']}/{c['n']}) "
            f"| {pct(p['R1'])} ({c['resolved_no_consult']}/{c['resolved']}) "
            f"| {pct(p['R0_prime'])} ({c['resolved_no_consult']}/{c['n']}) "
            f"| **{pct(p['numerator_effect'])}** ({r['unresolved_no_consult']}/{c['n']}) {ci(bi['numerator_effect'])} "
            f"| {pct(p['denominator_only_effect'])} {ci(bi['denominator_only_effect'])} "
            f"| {pct(p['conditioning_effect'])} {ci(bi['conditioning_effect'])} "
            f"| {pct(r['p_replicate_without_numerator_units'])}% |")
    return lines


def write_report(path: Path, m: dict) -> None:
    L = ["# Results", "",
         "Generated by `run.sh`. Percentages; bootstrap intervals resample developers "
         f"({m['bootstrap']['replicates']} replicates, seed `{m['seed']}`).",
         "R0 − R1 = (R0 − R0′) + (R0′ − R1): the conditioning effect is the sum of the numerator effect "
         "and the denominator-only effect. Percentages are rounded independently, so the three may not "
         "add up in the last digit.",
         "With only 11 (D1) or 12 (D2) developers, percentile cluster-bootstrap intervals tend to cover "
         "less than the nominal 95%; read them as a lower bound on uncertainty. The last column of each "
         "table, ((K − k)/K)^K, is the share of replicates that draw none of the k developers with an "
         "unresolved, unconsulted unit; when it exceeds 2.5% the numerator-effect interval starts at 0.", ""]
    L += ["## Gates", ""]
    for name in ("d1_gate_v1", "d2_gate"):
        ok = sum(c["ok"] for c in m[name])
        L.append(f"- {name}: {ok}/{len(m[name])} green")
    L += ["- D2 transcriptions A and B: identical", ""]

    d = m["d1"]
    L += ["## D1 — Alaboudi & LaToza (episodes; developers = "
          f"{d['developers']}; primary `{d['primary']}`)", ""]
    L += result_rows(d["results"]) + [""]
    L += ["Outcome codes at episode end: " + ", ".join(f"{k} {v}" for k, v in d["outcome_codes"].items()) + ".",
          "Unresolved, unconsulted episodes by outcome code: "
          + "; ".join(f"{key}: " + ", ".join(f"{k} {v}" for k, v in r["unresolved_no_consult_by_code"].items())
                      for key, r in d["results"].items()) + ".",
          "Diagnostics: " + ", ".join(f"{k} = {v}" for k, v in d["diagnostics"].items()) + ".", ""]
    L += ["### By defect origin (resolved = DF1)", "",
          "| consultation | origin | n | consulted among resolved | consulted among unresolved | R0 − R0′ |",
          "|---|---|---|---|---|---|"]
    for mode, st in d["strata_by_origin"].items():
        for origin, s in st.items():
            a, b = s["consulted_among_resolved"], s["consulted_among_unresolved"]
            L.append(f"| {mode} | {origin} | {s['counts']['n']} | {a[0]}/{a[1]} | {b[0]}/{b[1]} "
                     f"| {pct(s['point']['numerator_effect'])} |")
    L += ["", "### Can the EMSE 2023 figures be reproduced from the shared public coding?", "",
          "| item | reported | " + " | ".join(d["reproduce_emse2023"]) + " |",
          "|---|---|" + "---|" * len(d["reproduce_emse2023"])]
    items = [r["item"] for r in next(iter(d["reproduce_emse2023"].values()))["rows"]]
    for i, item in enumerate(items):
        cells = []
        for mode, rep in d["reproduce_emse2023"].items():
            r = rep["rows"][i]
            cells.append(f"{r['observed_text']} {'✓' if r['match'] else '✗'}")
        reported = d["reproduce_emse2023"]["strict"]["rows"][i]["reported"]
        L.append(f"| {item} | {reported} | " + " | ".join(cells) + " |")
    L.append("| matched | | " + " | ".join(f"{rep['matched']}/{rep['items']}"
                                          for rep in d["reproduce_emse2023"].values()) + " |")

    e = m["d2"]
    L += ["", f"## D2 — Li & Coblenz (tasks; developers = {e['developers']}; primary `{e['primary']}`)", ""]
    L += result_rows(e["results"]) + [""]
    L += [f"Text-described consultations added in `table5_plus_text`: {', '.join(e['text_described_tasks'])}.", ""]
    ro = e["report_only"]
    L += [f"Report only: Table 4 streamer tasks sum to {ro['streamer_minutes_table4']} min "
          f"({ro['streamer_minutes_table4'] / 60:.2f} h) against {ro['streamer_hours_stated']} h stated in Sec. 4; "
          f"all tasks sum to {ro['total_minutes_table4']} min ({ro['total_minutes_table4'] / 60:.2f} h).", ""]
    if POST_KEY in m:
        L += post_report_lines(m[POST_KEY])
    path.write_text("\n".join(L) + "\n", encoding="utf-8", newline="\n")


def post_report_lines(p: dict) -> list[str]:
    L = ["## Added after the submitted version (NOTES.md, Deviations 8)", "",
         "Not part of the frozen analysis. Every field above is unchanged from the submitted version.", "",
         "### D1: endings treated as censored, and DF3 counted as resolved", ""]
    for name, res in list(p["d1"]["censoring"].items()) + list(p["d1"]["recount"].items()):
        L += [f"`{name}`", ""] + result_rows(res) + [""]
    pos = p["d1"]["df3_position"]
    L += [f"DF3 episodes: {pos['df3_episodes']} ({pos['last_in_session']} are the last debugging episode of "
          f"their session; {pos['sessions_with_df3']} sessions, {pos['developers_with_df3']} developers). "
          f"Unconsulted under `strict`: {pos['df3_unconsulted_strict']} "
          f"({pos['df3_unconsulted_strict_last_in_session']} last in session).", ""]
    for ds in ("d1", "d2"):
        L += [f"### {ds.upper()}: developers and supplementary CR2 / Bell-McCaffrey intervals", "",
              "| definition | K | k | units and numerator units per developer | numerator effect CR2-BM 95% (df) "
              "| R0′ CR2-BM 95% | R0 CR2-BM 95% |", "|---|---|---|---|---|---|---|"]
        for cell, cl in p[ds]["clusters"].items():
            cb = p[ds]["cr2_bm"][cell]
            L.append(f"| {cell} | {cl['K']} | {cl['k']} | "
                     + " ".join(f"{a}/{b}" for a, b in cl["units_and_numerator_units_per_cluster"])
                     + f" | {ci(cb['numerator_effect']['interval'])} ({cb['numerator_effect']['df']:.2f}) "
                     f"| {ci(cb['R0_prime']['interval'])} | {ci(cb['R0']['interval'])} |")
        L += ["", f"### {ds.upper()}: leaving out one developer at a time (Deviations 10)", "",
              "| definition | numerator effect, min–max | rows: units left, numerator units left, numerator "
              "effect, b/(a+b) |", "|---|---|---|"]
        for cell, lo in p[ds]["lodo"].items():
            L.append(f"| {cell} | {pct(lo['numerator_effect_min'])}–{pct(lo['numerator_effect_max'])} | "
                     + "; ".join(f"{r[0]}, {r[1]}, {pct(r[4])}, {pct(r[5])}" for r in lo["rows"]) + " |")
        L += ["", f"### {ds.upper()}: weighted by duration", "",
              "| definition | R0 | R0′ | R1 | numerator effect | median duration by cell (rf, rc, uf, uc) |",
              "|---|---|---|---|---|---|"]
        for cell, tw in p[ds]["time_weighted"].items():
            md = tw["median_by_cell"]
            L.append(f"| {cell} | {pct(tw['R0'])} | {pct(tw['R0_prime'])} | {pct(tw['R1'])} "
                     f"| {pct(tw['numerator_effect'])} | "
                     + ", ".join("n/a" if md[k] is None else f"{md[k]:g}" for k in
                                 ("resolved_no_consult", "resolved_consult", "unresolved_no_consult",
                                  "unresolved_consult")) + " |")
        L.append("")
    L += ["### D2: the study-period ending treated as censored, and P1TA not counted as consulted", ""]
    L += result_rows(p["d2"]["censoring"]["no_study_period_end"]) + [""]
    L += ["All four tasks not resolved within the study period (P4TA, S3TA, S4TB, S5TA) removed:", ""]
    L += result_rows(p["d2"]["censoring"]["no_unresolved_in_study_period"]) + [""]
    L += result_rows({f"table5_plus_text, {k}": v for k, v in p["d2"]["text_drop"].items()}) + [""]
    L += ["Durations: D1 in seconds, D2 in minutes (Table 4).", ""]
    return L


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="results")
    ap.add_argument("--selftest", action="store_true")
    args = ap.parse_args()

    cfg, seed = load_config()
    sessions = load_sessions(cfg)
    if args.selftest:
        return selftest(cfg, seed, sessions)

    problems = check_config(cfg)
    if problems:
        print("config and code disagree: " + "; ".join(problems))
        return 1
    d1_out, d1_checks = run_d1(cfg, seed, sessions)
    for c in d1_checks:
        if not c["ok"]:
            print(f"D1 gate red: {c['name']} observed={c['observed']} expected={c['expected']}")
    d2_out, d2_checks, diffs = run_d2(cfg, seed)
    for dline in diffs:
        print(f"D2 transcription mismatch: {dline}")
    for c in d2_checks:
        if not c["ok"]:
            print(f"D2 gate red: {c['name']} observed={c['observed']} expected={c['expected']}")
    if not d1_out or not d2_out:
        print("Gates failed; no results written.")
        return 1

    metrics = clean({"seed": seed, "bootstrap": cfg["bootstrap"], "d1_gate_v1": d1_checks,
                     "d2_gate": d2_checks, "d1": d1_out, "d2": d2_out})
    if not submitted_fields_unchanged(metrics):
        print("a field of the submitted results changed; no results written (see NOTES.md, Deviations 8)")
        return 1
    metrics[POST_KEY] = clean(run_post(cfg, seed, sessions))
    # Derived episode table (NOTES.md, Deviations 9): written only if it gives back the
    # counts of every D1 cell and the number of activities.
    rows = derived.episode_rows(d1.build_episodes(sessions))
    bad = derived.mismatches(rows, d1_out["results"], RESOLVED_SETS)
    n_act = {c["name"]: c["observed"] for c in d1_checks}["debugging activities"]
    if sum(r["activities"] for r in rows) != n_act:
        bad.append(f"activities: table {sum(r['activities'] for r in rows)} != {n_act}")
    if bad:
        print("derived table disagrees with the analysis; no results written: " + "; ".join(bad))
        return 1
    out = ROOT / args.out
    out.mkdir(parents=True, exist_ok=True)
    (out / "metrics.json").write_text(metrics_text(metrics), encoding="utf-8", newline="\n")
    write_report(out / "report.md", metrics)
    (out / "d1_episodes.csv").write_text(derived.to_csv(rows), encoding="utf-8", newline="\n")
    print(f"wrote {out / 'metrics.json'}, {out / 'report.md'} and {out / 'd1_episodes.csv'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
