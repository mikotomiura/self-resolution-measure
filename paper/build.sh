#!/usr/bin/env bash
# Build the manuscript (paper/main-jss.pdf) with Tectonic (developed with 0.17.0; it fetches
# TeX packages, including the Elsevier elsarticle class, from its pinned bundle over the network
# on first use). Stops (exit != 0) if make_results.py's self-test fails, if a qualitative
# statement checked in make_results.py no longer holds, if paper/results.tex is stale with
# respect to results/metrics.json, if LaTeX reports an undefined citation or reference, if the
# class or bibliography style is not the version the manuscript was checked with, if the
# PDF reaches the journal's page limit, or if check_frontmatter.py finds the abstract,
# keywords, highlights or declarations out of the journal's rules, or forbidden wording.
#
#   bash paper/build.sh                  # check results.tex, build
#   UPDATE_RESULTS=1 bash paper/build.sh # rewrite results.tex after an intended change of results/
#   TECTONIC=/path/to/tectonic bash paper/build.sh
#
# The text lives in abstract.tex, body.tex and declarations.tex; main-jss.tex is the frame for
# the Journal of Systems and Software.
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$HERE"

MAIN="main-jss"
CLASS_LINE="Document Class: elsarticle 2020/11/20, 3.3: Elsevier Ltd"
BST_LINE="The style file: elsarticle-harv.bst"
# Journal of Systems and Software, guide for authors: "full-length papers of less than 36 pages
# single-column".
MAX_PAGES=35

PY="${PYTHON:-$(command -v python3 || command -v python || true)}"
[ -n "$PY" ] || { echo "python3 / python not found" >&2; exit 1; }
export PYTHONUTF8=1 PYTHONDONTWRITEBYTECODE=1

echo "Step 1: results.tex must equal a fresh rendering of results/metrics.json"
"$PY" make_results.py --selftest > selftest.log 2>&1 || { cat selftest.log >&2; exit 1; }
"$PY" make_results.py --stdout > results.tex.new
if cmp -s results.tex.new results.tex; then
  rm -f results.tex.new
  echo "  ok"
elif [ "${UPDATE_RESULTS:-0}" = "1" ]; then
  mv -f results.tex.new results.tex
  echo "  UPDATED (UPDATE_RESULTS=1)"
else
  rm -f results.tex.new
  echo "paper/results.tex is stale: results/metrics.json changed. Re-run with UPDATE_RESULTS=1 after checking." >&2
  exit 1
fi

echo "Step 2: front matter and wording (abstract, keywords, highlights, declarations)"
"$PY" check_frontmatter.py --selftest > frontmatter-selftest.log 2>&1 || { cat frontmatter-selftest.log >&2; exit 1; }
"$PY" check_frontmatter.py || exit 1

echo "Step 3: LaTeX"
TEC="${TECTONIC:-$(command -v tectonic || true)}"
[ -n "$TEC" ] || { echo "tectonic not found (set TECTONIC=/path/to/tectonic)" >&2; exit 1; }
"$TEC" --version > build.log 2>&1 || { echo "cannot run $TEC --version" >&2; cat build.log >&2; exit 1; }
# Remove old logs first: the checks below must read this run's log, never an earlier one.
rm -f "$MAIN.log" "$MAIN.blg"
"$TEC" -X compile --keep-logs "$MAIN.tex" >> build.log 2>&1 || { tail -30 build.log >&2; exit 1; }
[ -s "$MAIN.log" ] || { echo "$MAIN.log was not produced; cannot check for undefined citations" >&2; exit 1; }
# Tectonic wraps log lines at 79 characters, so a long per-citation warning can be split;
# the summary line "There were undefined ..." is what makes this check reliable.
if grep -E "(Citation|Reference) .* undefined|There were undefined (references|citations)" "$MAIN.log" > /dev/null; then
  grep -E "(Citation|Reference) .* undefined" "$MAIN.log" >&2 || true
  echo "undefined citations or references" >&2; exit 1
fi
[ -s "$MAIN.blg" ] || { echo "$MAIN.blg was not produced; cannot check the bibliography" >&2; exit 1; }
if grep -E "^Warning--" "$MAIN.blg" > /dev/null; then
  grep -E "^Warning--" "$MAIN.blg" >&2; echo "BibTeX warnings (incomplete or malformed entries in refs.bib)" >&2; exit 1
fi
if grep -E "^! " "$MAIN.log" > /dev/null; then
  grep -E -A3 "^! " "$MAIN.log" >&2; exit 1
fi
grep -F -x "$CLASS_LINE" "$MAIN.log" > /dev/null \
  || { echo "class version changed; expected the line: $CLASS_LINE" >&2; exit 1; }
grep -F -x "$BST_LINE" "$MAIN.blg" > /dev/null \
  || { echo "bibliography style changed; expected the line: $BST_LINE" >&2; exit 1; }
PAGES="$(sed -n 's/^Output written on .* (\([0-9][0-9]*\) pages\{0,1\}, .*/\1/p' "$MAIN.log" | tail -1)"
[ -n "$PAGES" ] || { echo "cannot read the page count from $MAIN.log" >&2; exit 1; }
[ "$PAGES" -le "$MAX_PAGES" ] || { echo "$PAGES pages; the journal asks for fewer than 36" >&2; exit 1; }
echo "  ok: paper/$MAIN.pdf ($PAGES pages)"
