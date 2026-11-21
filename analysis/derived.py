"""Episode-level table derived from the D1 coding (results/d1_episodes.csv).

The D1 coding is shared through private figshare links, which can disappear. This table keeps
what the D1 measures need, so that they can be recomputed without the original packages:
one row per episode (after merging interrupted and resumed blocks, as in d1.build_episodes),
with outcome and consultation codes, duration, number of activities, defect origin and
anonymous developer and session indices.

It contains no names, no video or repository addresses, no session identifiers of the source
and no timestamps (only the order of the episodes within a session). Derived from the
replication packages of Alaboudi and LaToza (CC BY 4.0); see DATA.md for the attribution.
Added in 2026-11 (NOTES.md, Deviations 9); it does not enter any result.
"""

from __future__ import annotations

import csv
import io

import d1

FIELDS = ("episode", "developer", "session", "order_in_session", "last_in_session",
          "duration_s", "activities", "origin", "end_code",
          "consulted_strict", "consulted_u", "consulted_ot2", "consulted_ot2u")


def _end_code(ep: dict) -> str:
    codes = sorted(d1.last_codes(ep) & d1.DF_OUTCOME)
    return "DF" + "/".join(map(str, codes)) if codes else "none"


def episode_rows(episodes: list[dict]) -> list[dict]:
    """Rows in the order developer, session, first block start. Indices are assigned in
    the order in which developers and sessions first appear in the episode list."""
    dev_ix: dict[str, int] = {}
    ses_ix: dict[str, int] = {}
    for ep in episodes:
        dev_ix.setdefault(ep["cluster"], len(dev_ix) + 1)
        ses_ix.setdefault(ep["session"], len(ses_ix) + 1)
    ordered = sorted(episodes, key=lambda e: (dev_ix[e["cluster"]], ses_ix[e["session"]],
                                              e["blocks"][0]["start"]))
    last_start: dict[str, int] = {}
    for ep in episodes:
        last_start[ep["session"]] = max(last_start.get(ep["session"], -1), ep["blocks"][0]["start"])
    rows, order = [], {}
    for i, ep in enumerate(ordered, 1):
        order[ep["session"]] = order.get(ep["session"], 0) + 1
        row = {
            "episode": f"E{i:03d}",
            "developer": f"D{dev_ix[ep['cluster']]:02d}",
            "session": f"S{ses_ix[ep['session']]:02d}",
            "order_in_session": order[ep["session"]],
            "last_in_session": int(ep["blocks"][0]["start"] == last_start[ep["session"]]),
            "duration_s": d1.episode_seconds(ep),
            "activities": sum(len(b["subs"]) for b in ep["blocks"]),
            "origin": "committed" if d1.is_committed(ep) else "fresh",
            "end_code": _end_code(ep),
        }
        for mode in d1.CONSULT_MODES:
            row[f"consulted_{mode}"] = int(bool(d1.consult_subs(ep, mode)))
        rows.append(row)
    return rows


def to_csv(rows: list[dict]) -> str:
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=FIELDS, lineterminator="\n")
    w.writeheader()
    w.writerows(rows)
    return buf.getvalue()


def from_csv(text: str) -> list[dict]:
    rows = list(csv.DictReader(io.StringIO(text)))
    for r in rows:
        for k in ("order_in_session", "last_in_session", "duration_s", "activities") + tuple(
                f"consulted_{m}" for m in d1.CONSULT_MODES):
            r[k] = int(r[k])
    return rows


def recount(rows: list[dict], mode: str, resolved_codes: tuple[str, ...]) -> dict:
    """The 2 x 2 counts of the main analysis, from the table alone."""
    res = [any(c in r["end_code"].replace("DF", "").split("/") for c in
               [x[2:] for x in resolved_codes]) for r in rows]
    con = [bool(r[f"consulted_{mode}"]) for r in rows]
    return {"n": len(rows), "resolved": sum(res), "no_consult": sum(not c for c in con),
            "resolved_no_consult": sum(r and not c for r, c in zip(res, con))}


def mismatches(rows: list[dict], d1_results: dict, resolved_sets: dict) -> list[str]:
    """Cells whose counts recomputed from the table differ from the main analysis."""
    bad = []
    for cell, r in d1_results.items():
        mode, res_name = cell.split("|")
        got = recount(rows, mode, tuple(resolved_sets[res_name]))
        if got != {k: r["counts"][k] for k in got}:
            bad.append(f"{cell}: table {got} != analysis {r['counts']}")
    return bad
