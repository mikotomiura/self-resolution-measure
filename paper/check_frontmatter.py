#!/usr/bin/env python3
"""Checks of the journal's front matter rules and of wording the manuscript must not use.

    python check_frontmatter.py            # exit 1 with a message if a rule is broken
    python check_frontmatter.py --selftest # each mutation must be caught

Rules (Journal of Systems and Software, guide for authors): abstract of at most 250 words;
1 to 7 keywords; 3 to 5 highlights of at most 85 characters each, including spaces; the
declaration of generative AI placed directly before the reference list. Numbers are expanded
from results.tex before counting, as they appear in the PDF.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
MAX_ABSTRACT_WORDS = 250
KEYWORDS = (1, 7)
HIGHLIGHTS = (3, 5)
MAX_HIGHLIGHT_CHARS = 85
AI_HEADING = "Declaration of generative AI and AI-assisted technologies in the manuscript preparation process"
# Wording found wrong or too strong in the pre-submission review, and internal names.
FORBIDDEN = (
    "over-state",
    "overstates unaided resolution by",
    "changed the measure by only",
    "every number in this paper",
    "frozen before results were computed",
    "frozen BEFORE",
    "other project",
    "numerator effect",
    "denominator effect",
)
TEXT_FILES = ("abstract.tex", "body.tex", "declarations.tex", "highlights.tex")

RESULT_RE = re.compile(r"\\expandafter\\def\\csname r@([^\\]+)\\endcsname\{(.*)\}$", re.M)
R_RE = re.compile(r"\\R\{([^}]+)\}")
SYMBOL_RE = re.compile(r"\\(Rzp|Rz|Ro)(\{\})?")


def results(text: str) -> dict[str, str]:
    return dict(RESULT_RE.findall(text))


def plain(tex: str, res: dict[str, str]) -> str:
    """Approximate the printed text: expand numbers and symbols, drop markup."""
    def value(m: re.Match) -> str:
        if m.group(1) not in res:
            raise SystemExit(f"unknown results key {m.group(1)!r}")
        return res[m.group(1)]
    out = R_RE.sub(value, tex)
    out = SYMBOL_RE.sub(lambda m: {"Rz": "U", "Rzp": "A", "Ro": "A|R"}[m.group(1)], out)
    out = out.replace("\\ensuremath{-}", "-").replace("\\%", "%").replace("{,}", ",")
    out = re.sub(r"\$2 \\times 2\$", "2x2", out)
    out = re.sub(r"\\[A-Za-z]+\*?", "", out)
    out = out.replace("{", "").replace("}", "").replace("~", " ").replace("``", '"').replace("''", '"')
    return re.sub(r"\s+", " ", out).strip()


def highlights(tex: str) -> list[str]:
    body = re.search(r"\\begin\{highlights\}(.*)\\end\{highlights\}", tex, re.S)
    if not body:
        return []
    return [h.strip() for h in re.split(r"\\item", body.group(1)) if h.strip()]


def check(files: dict[str, str]) -> list[str]:
    errors = []
    res = results(files["results.tex"])
    words = plain(files["abstract.tex"], res).split()
    if len(words) > MAX_ABSTRACT_WORDS:
        errors.append(f"abstract has {len(words)} words (at most {MAX_ABSTRACT_WORDS})")
    kw = re.search(r"\\begin\{keyword\}(.*?)\\end\{keyword\}", files["main-jss.tex"], re.S)
    n_kw = len([k for k in kw.group(1).split("\\sep") if k.strip()]) if kw else 0
    if not KEYWORDS[0] <= n_kw <= KEYWORDS[1]:
        errors.append(f"{n_kw} keywords (1 to 7)")
    hl = highlights(files["highlights.tex"])
    if not HIGHLIGHTS[0] <= len(hl) <= HIGHLIGHTS[1]:
        errors.append(f"{len(hl)} highlights (3 to 5)")
    for h in hl:
        p = plain(h, res)
        if len(p) > MAX_HIGHLIGHT_CHARS:
            errors.append(f"highlight of {len(p)} characters (at most {MAX_HIGHLIGHT_CHARS}): {p}")
    heads = re.findall(r"\\section\*\{([^}]*)\}", files["declarations.tex"])
    if not heads or heads[-1] != AI_HEADING:
        errors.append("the declaration of generative AI must be the last section of declarations.tex")
    frame = files["main-jss.tex"]
    order = [m.group(0) for m in re.finditer(r"\\input\{declarations\}|\\bibliography\{refs\}|\\input\{body\}", frame)]
    if order != ["\\input{body}", "\\input{declarations}", "\\bibliography{refs}"]:
        errors.append(f"main-jss.tex must input body, then declarations, then the bibliography: {order}")
    between = frame.split("\\input{declarations}", 1)[-1].split("\\bibliography{refs}", 1)[0]
    if re.search(r"\\(section|input|include)\b", between):
        errors.append("something stands between the declarations and the reference list")
    for name in TEXT_FILES:
        low = files[name].lower()
        for phrase in FORBIDDEN:
            if phrase.lower() in low:
                errors.append(f"{name}: forbidden wording {phrase!r}")
        # A result macro whose backslash was lost prints its key as text (seen once in editing).
        bare = re.findall(r"(?<![\\A-Za-z])(?:R|CI)\{[a-z0-9/]+", files[name])
        if bare:
            errors.append(f"{name}: result macro without backslash: {bare[:3]}")
    return errors


def read() -> dict[str, str]:
    names = TEXT_FILES + ("results.tex", "main-jss.tex")
    return {n: (HERE / n).read_text(encoding="utf-8") for n in names}


def selftest() -> int:
    base = read()
    if check(base):
        print("selftest: the unmodified files must pass:", check(base))
        return 1
    long_abstract = base["abstract.tex"] + " word" * MAX_ABSTRACT_WORDS
    mutations = {
        "abstract too long": ("abstract.tex", long_abstract),
        "8 keywords": ("main-jss.tex", re.sub(r"(\\begin\{keyword\})", r"\1 A \\sep B \\sep C \\sep D \\sep E \\sep F \\sep G \\sep", base["main-jss.tex"])),
        "2 highlights": ("highlights.tex", "\\begin{highlights}\n\\item One.\n\\item Two.\n\\end{highlights}\n"),
        "highlight too long": ("highlights.tex", base["highlights.tex"].replace("\\end{highlights}", "\\item " + "x" * 86 + "\n\\end{highlights}")),
        "AI section not last": ("declarations.tex", base["declarations.tex"] + "\n\\section*{Acknowledgements}\nNone.\n"),
        "section before references": ("main-jss.tex", base["main-jss.tex"].replace("\\input{declarations}", "\\input{declarations}\n\\section*{Extra}")),
        "forbidden wording": ("body.tex", base["body.tex"] + "\nThis reproduces every number in this paper.\n"),
        "macro without backslash": ("body.tex", base["body.tex"].replace("\\R{d1/developers}", "R{d1/developers}", 1)),
        "old sign phrase": ("abstract.tex", base["abstract.tex"].replace("\\Ro{} exceeded \\Rz{} by only", "\\Ro{} changed the measure by only")),
    }
    failures = []
    for name, (fname, text) in mutations.items():
        files = dict(base)
        files[fname] = text
        if text == base[fname] or not check(files):
            failures.append(name)
    if failures:
        print("selftest: mutations not caught:", failures)
        return 1
    print(f"selftest: ok ({len(mutations)} mutations caught)")
    return 0


def main() -> int:
    if "--selftest" in sys.argv[1:]:
        return selftest()
    errors = check(read())
    for e in errors:
        print(e, file=sys.stderr)
    if not errors:
        words = len(plain(read()["abstract.tex"], results(read()["results.tex"])).split())
        print(f"  ok: abstract {words} words; keywords, highlights, declarations, wording")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
