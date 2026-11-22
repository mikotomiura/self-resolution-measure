# Literature search for instances of the reading

This folder records, work by work, the search described in Sect. 2.5 of the manuscript. It contains the search records only; the full texts that were read are not included (they are linked by URL or DOI).

## Criterion (fixed before searching, applied literally)

- **INSTANCE**: a passage that reads units (episodes, tasks, sessions) without recorded consultation of external resources as resolved, as resolved without help, or as not needing help, or that infers a low need for help from a low rate of consultation.
- **NEAR**: a passage that comes close but does not meet the criterion (the reason is given in `note`).
- **NONE**: the full text was obtained and searched with regular expressions, every hit was read in context, and nothing relevant was found (for two rows of `keyword-hits.tsv`, the full text of another version of the same work).
- **NOT-READ**: no free full text was found; the work was judged on its citation contexts or abstract only.
- **OFF-TOPIC** (keyword search only, screening stage): title and abstract show that the work is not about people debugging, programming or solving problems with possible help.

## Part A: works citing the datasets (2026-11-21), `citing-works.tsv`

- Sources: OpenAlex (`filter=cites:` for D1 and D2) and the Semantic Scholar Graph API (`/citations`) for both versions of D1 (arXiv 2105.02162 and DOI 10.1007/s10664-023-10352-5) and of D2 (DOI 10.1145/3797077 and arXiv 2602.11435).
- Duplicates: same DOI, same arXiv identifier, or the same title after lower-casing and removing everything but letters and digits. 121 records gave 70 distinct works (64 citing D1, 6 citing D2). One of them is D2 itself, which cites D1.
- Full texts: free versions only (arXiv, the open-access locations given by OpenAlex and Semantic Scholar, an arXiv title search for the rest). Text was extracted with `pdftotext` and searched with regular expressions for consultation, help seeking, "unaided", "without help", "on their own", "external resources" and "self-resolved", and for resource terms near a negation; every hit was read in context.
- Counts: 43 full texts searched (NONE 41, NEAR 2, INSTANCE 0) and 27 NOT-READ.
- An earlier run of the same search on the same day kept only its counts (58 works, 36 full texts). The difference from the 70 works here could not be explained; this folder records the later run.

## Part B: keyword queries (2026-11-21 and 2026-11-22), `keyword-queries.tsv` and `keyword-hits.tsv`

- Seven queries, each `debugging` combined with one quoted phrase: "without consulting", "without seeking help", "rarely consult", "resolved on their own", "unaided", "without external help", "self-resolved"; publications 2021–2026.
- 2026-11-21: OpenAlex refused the queries (HTTP 429, daily limit). A Semantic Scholar phrase search over titles and abstracts was run as a substitute (2 hits, both unrelated); its unquoted relevance search was also refused. These rows are kept in `keyword-queries.tsv` but are not the specified search.
- 2026-11-22: the seven OpenAlex queries ran as specified (`/works?search=<query>&filter=publication_year:2021-2026&per-page=50`, first page only, no API key). The first page of the seven queries held 173 records, 171 distinct records (`keyword-hits.tsv`, one row per record; two rows are other versions of a third work in the table). Screening on title and abstract kept 43 and marked 128 OFF-TOPIC. Of the 43, 27 full texts were searched (the two further rows that are other versions of one of them were judged on its text), giving INSTANCE 1, NEAR 1, NONE 27 and NOT-READ 14.
- In `note`, "txt line" refers to the line of the `pdftotext -layout` output of the file at `fulltext_url`.

## Limits

- Only free full texts were used; publisher pages that refused automated access were not circumvented.
- Only the first page (50 results) of each OpenAlex query was screened; for "unaided" this is 50 of 393 results and for "without consulting", the query that found the one INSTANCE, 50 of 185.
- OpenAlex search with a quoted phrase is a relevance search, not an exact phrase filter, so most results are unrelated.
- The full texts were searched with regular expressions. Two-column layouts can split sentences, and passages in other wording may have been missed.
- Screening was done by an LLM-based assistant; the INSTANCE and NEAR passages were checked against the full text before they were cited.
