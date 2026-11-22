# Second implementation of the D1 counts

`recount.py` is a second, separately written implementation of the D1 counts. It was written on 2026-11-21 by a separate instance of an LLM-based assistant (Claude Sonnet 5.5). That instance was given only three things: the shared coding (`rowData.json`), the codebook (`codingBook.pdf`), and the paragraphs of the manuscript that describe episode extraction, outcome, consultation and defect origin (Sect. 4.1). It was not given the analysis code, `config.json`, the results or the rest of the manuscript. It is not independent in the sense of a human recount, and the author has not read this script either.

```bash
python -I audit/independent-recount/recount.py raw/rowData.json > audit/independent-recount/output.txt
```

`output.txt` is the output of the command above. Compared with `results/metrics.json`:

- **Agree:**
  - the numbers of episodes (89), sessions (15) and developers (11; the script groups sessions by repository, because the data have no developer field);
  - the number of activities (2,136);
  - the outcome codes of the episodes (DF1 73, DF2 2, DF3 12, DF5 2);
  - all eight 2×2 tables (four consultation rules × two resolution definitions);
  - the outcome codes of the ten unresolved, unconsulted episodes (DF3 8, DF2 1, DF5 1);
  - the units and unresolved, unconsulted units per developer;
  - the committed/fresh split, and the 2×2 table within each;
  - the median durations per cell. The analysis sums the block durations of a merged episode, which is the script's "sum" column.
- **Differ:** how many DF3 episodes are the last debugging episode of their session. The script finds 3, of which 1 is unconsulted; the analysis finds 4, of which 2 are unconsulted. The script orders blocks as they appear in the file, while the analysis orders them by start time. In one session (Video8) the file order is not chronological, and the DF3 episode that starts last appears before another block in the file. The paragraphs given to the instance did not say how blocks are ordered; the manuscript now states (Sect. 4.1) that the analysis orders them by start time.

The script is not run by `run.sh` and is not an input to any result.

The paragraphs given to the instance state some of the values compared above (the numbers of episodes, activities, sessions and developers, the committed/fresh split and the outcome codes), so agreement on these is a check against stated targets. The 2×2 tables, the outcome codes of the unresolved, unconsulted episodes, the per-developer distribution, the tables within each defect origin and the durations are not stated there. For durations the script reports both the sum of block durations and the span from first start to last end; only the sum, which the analysis uses, agrees. The exact instructions given to the instance were not kept.

## D2: recount by the author

D2 has no second implementation. On 2026-11-22 the author recounted the 2×2 tables of D2 by hand from `data/li-coblenz-2026/transcription_a.csv` and `text_external.csv`, without seeing the values computed by the code: N = 17, S = 13, a = 9, b = 2 from the tables, and N = 17, S = 13, a = 8, b = 1 with the text-described consultations (the two rows for P1TA counted as one task). These equal `results/metrics.json` (`d2.results.<mode>.counts`). The recount checks the counting, not the transcription; the transcription was checked against the PDF on 2026-09-28 (`data/li-coblenz-2026/README.md`).
