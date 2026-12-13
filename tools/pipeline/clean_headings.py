"""Strip what doesn't belong to a periodical's heading.

    python clean_headings.py <repo>

The parser carried into some headings the page's running head ("Jan. - Dec.")
and the one-line "X. Consult Copyright Office." cross-references and section
letters printed above the real heading ("TWO-GUN WESTERN NOVELS MAGAZINE.
Consult Copyright Office. U U.S.A. COMICS. Consult Copyright Office. UNITED
FEATURE COMICS."). The real heading is what follows the last of them.
"""
import csv, sys, glob, re
from pathlib import Path


def fix(h):
    o = h
    h = re.sub(r"^(Jan\.?|July)\s*[-—]+\s*(June|Dec)\.?\s*", "", h)
    if re.search(r"Consult\s+(?:the\s+)?Copyright\s+Office", h):
        h = re.split(r"Consult\s+(?:the\s+)?Copyright\s+Office\.?", h)[-1].strip()
        h = re.sub(r"^[A-Z]\s+(?=[A-Z][A-Za-z])", "", h)       # a section letter
    h = h.strip()
    return h if h else o


def main(repo):
    n = 0
    for f in sorted(glob.glob(str(Path(repo) / "data" / "renewals" / "*.csv"))):
        rd = csv.DictReader(open(f, encoding="utf-8")); cols = rd.fieldnames; rows = list(rd); ch = 0
        for r in rows:
            h = fix(r["heading"])
            if h != r["heading"]:
                r["heading"] = h; ch += 1
        if ch:
            with open(f, "w", encoding="utf-8", newline="") as fh:
                w = csv.DictWriter(fh, cols); w.writeheader(); w.writerows(rows)
        n += ch
    print("headings cleaned:", n)


if __name__ == "__main__":
    main(sys.argv[1])
