<div align="center">

# When "no help" is not "solved"

**Unconsulted shares and unaided resolution in two public debugging datasets**

Replication package for the manuscript by Mikoto Miura

[![DOI](https://zenodo.org/badge/DOI/10.5281/zenodo.25247257.svg)](https://doi.org/10.5281/zenodo.25247257)
[![Code: Apache-2.0](https://img.shields.io/badge/code-Apache--2.0-blue.svg)](LICENSE)
[![Data and text: CC BY 4.0](https://img.shields.io/badge/data%20and%20text-CC%20BY%204.0-lightgrey.svg)](LICENSE-DATA)
[![Python 3.11+, standard library only](https://img.shields.io/badge/python-3.11%2B%2C%20stdlib%20only-3776AB.svg)](ENV.md)

</div>

---

## Overview

Observational studies of debugging report how often developers consult documentation, the web or other people. The complement, debugging without consultation, is easily read as problems resolved without help. That reading requires every unit without consultation to end in a fix. In the two public, human-coded datasets of professional debugging reanalysed here, however, a unit also ends when the developer stops, and in one of them when observation ends.

This repository defines an **unconsulted share** U, an **unaided-resolution share** A and an **unaided-resolution rate among resolved units** A|R, decomposes their differences exactly, and estimates them under several operational definitions of consultation and resolution. All analysis results reported in the manuscript are produced by the code in this repository.

## The measures

| Measure (manuscript) | Key in `metrics.json` | Definition |
|---|---|---|
| U, unconsulted share | `R0` | units that ended with no consultation of external resources / all units |
| A, unaided-resolution share | `R0_prime` | resolved units with no consultation / all units |
| A\|R, unaided-resolution rate among resolved units | `R1` | resolved units with no consultation / resolved units |
| unresolved-unconsulted share | `numerator_effect` | U − A = units that ended **unresolved and without consultation** / all units |
| denominator difference | `denominator_only_effect` | A − A\|R (same numerator; denominator all → resolved) |
| conditioning difference | `conditioning_effect` | U − A\|R = unresolved-unconsulted share + denominator difference |

The keys in `metrics.json` keep the names of the first version so that the frozen results stay byte-identical.

Units are debugging episodes in D1 and debugging tasks in D2.

## Data

| | Source | What is used |
|---|---|---|
| **D1** | Alaboudi & LaToza: 89 debugging episodes by 11 developers in live-streamed open-source work (arXiv:2105.02162v1; *Empirical Software Engineering* 28:117, 2023) | The shared coding (`rowData.json`); the replication packages linked from the two versions carry the same, byte-identical coding |
| **D2** | Li & Coblenz: 17 debugging tasks by 7 professional developers and 5 streamers (*Proc. ACM Softw. Eng.* 3(FSE):FSE049, 2026) | Table 4, three rows of Table 5 and three sentences of the text, transcribed |

Both sources are released under CC BY 4.0. No raw data is committed: [DATA.md](DATA.md) gives the source of every input and, for D1, its SHA-256 hashes and how to obtain it; `results/provenance.txt` records the hashes of every input and script used in a run.

## Quick start

```bash
git clone https://github.com/mikotomiura/self-resolution-measure.git
cd self-resolution-measure
# D1: download either figshare package in a browser and put the zip in raw/
#     (DATA.md, "How to obtain"; figshare blocks curl and wget with a bot challenge)
bash run.sh
```

Requirements: Python 3.11 or later (standard library only), `bash`, and `sha256sum` or `shasum` ([ENV.md](ENV.md)). Outputs: `results/metrics.json`, `results/report.md` and `results/d1_episodes.csv`.

### What `run.sh` checks

1. The SHA-256 hashes of the D1 input (the figshare zip and the extracted `rowData.json`) and the presence of the D2 transcriptions.
2. A self-test: the data gates must fail on relabelled or broken input, the consultation rules must match a truth table, and synthetic controls must recover known values.
3. The analysis itself.
4. A second run under another hash seed, which must be byte-identical.
5. Equality of the output with the bundled `results/` (compared with `cmp`, so git is not needed; set `ALLOW_RESULT_CHANGE=1` only after an intended change).
6. A record of the hashes of every input and script in `results/provenance.txt`.

### Rebuilding the manuscript

`bash paper/build.sh` regenerates `paper/results.tex` from `results/metrics.json` and requires it to equal the committed file, and builds `paper/main-jss.pdf` with Tectonic (developed with 0.17.0; it fetches TeX packages, including the Elsevier `elsarticle` class, over the network on first use, and stops if the class or bibliography style is not the version checked). Every analysis number in the text is taken from `results.tex`, and the qualitative statements are checked by `paper/make_results.py` (`--selftest` shows that the checks stop on falsified metrics).

## Freeze and provenance

- The commit history shows that the analysis configuration (`config.json`) was first committed before the analysis code and the results. [NOTES.md](NOTES.md) lists what was known before the freeze (Freeze) and the later changes to the analysis (Deviations).
- The D2 tables were transcribed twice by separate instances of an LLM-based assistant; the two transcriptions are byte-identical and were checked against totals in the paper and against the PDF by the author ([data/li-coblenz-2026/README.md](data/li-coblenz-2026/README.md)).
- An archived copy of version `submission-jss-2026-12-16b` (the revised manuscript) is on Zenodo: <https://doi.org/10.5281/zenodo.25247257>. The earlier version `submission-2026-09-29` remains at <https://doi.org/10.5281/zenodo.23029603>; <https://doi.org/10.5281/zenodo.23029602> resolves to the latest version.
- A preprint of the revised manuscript is on Zenodo: <https://doi.org/10.5281/zenodo.25247276>.

## Repository layout

| Path | Contents |
|---|---|
| [`config.json`](config.json) | Analysis definitions, first committed before the analysis code and the results |
| [`run.sh`](run.sh) | One-command reproduction and checks |
| [`analysis/`](analysis) | `d1.py` (episode extraction, gate, reproduction of the journal version's figures), `d2.py` (transcriptions, gate), `stats.py` (measures, Wilson intervals, cluster bootstrap), `analyze.py` (entry point) |
| [`data/li-coblenz-2026/`](data/li-coblenz-2026) | Transcriptions of the D2 tables and the three quoted sentences used in a sensitivity analysis |
| [`results/`](results) | `metrics.json`, `report.md`, `d1_episodes.csv` (derived D1 episode table; [DATA.md](DATA.md)), `provenance.txt` |
| [`audit/`](audit) | A second implementation of the D1 counts, written from the manuscript's description and the codebook only, with its output and a comparison (not run by `run.sh`) |
| [`supplement/literature-search/`](supplement/literature-search) | The search for published instances of the reading (Sect. 2.5): criterion, queries, and the judgement for every work found; read by `paper/make_results.py` |
| [`paper/`](paper) | Manuscript source (`abstract.tex`, `body.tex`, `declarations.tex`, the journal frame `main-jss.tex`, `refs.bib`), generated `results.tex`, and its build |
| [`NOTES.md`](NOTES.md) | Question, what is not new, the freeze, deviations |
| [`DATA.md`](DATA.md) | Provenance of every input; hashes and how to obtain D1 |
| [`ENV.md`](ENV.md) | Environment |

## Citation

If you use this package, please cite the archived copy:

```bibtex
@misc{miura2026selfresolution,
  author    = {Miura, Mikoto},
  title     = {Replication package for "When 'no help' is not 'solved': unconsulted shares and unaided resolution in two public debugging datasets"},
  year      = {2026},
  publisher = {Zenodo},
  version   = {submission-jss-2026-12-16b},
  doi       = {10.5281/zenodo.25247257}
}
```

## Licence

| Part | Licence |
|---|---|
| Code: `analysis/`, `run.sh`, `paper/build.sh`, `paper/make_results.py` | Apache License 2.0 ([LICENSE](LICENSE)) |
| Data derived here (`data/`, `results/`, `paper/results.tex`), `config.json`, the documentation and the manuscript (`paper/*.tex` except `results.tex`, `paper/refs.bib`) | CC BY 4.0 ([LICENSE-DATA](LICENSE-DATA)) |
| Sentences and passages quoted from other works (in `config.json`, `results/`, `data/` and the manuscript) | Their original terms |

Third-party sources keep their own licences and must be attributed: the Alaboudi & LaToza replication packages (CC BY 4.0; not redistributed here) and the Li & Coblenz paper (CC BY 4.0; its tables are transcribed in [`data/li-coblenz-2026/`](data/li-coblenz-2026/README.md)).
