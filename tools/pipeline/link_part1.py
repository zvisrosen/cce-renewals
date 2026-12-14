"""Link the Part 1 renewals (Stanford's books, NYPL's contributions to periodicals)
to the scanned catalog volumes listed on the Online Books Page.

    python link_part1.py <repo> <NYPL cce-renewals data dir>

NYPL's transcription gives each renewal's volume, number (1 = January-June,
2 = July-December) and printed page, so a renewal NYPL has is linked to its
page: Google Books (&pg=PA<page>) or the Internet Archive (/page/<page>). A
Stanford record NYPL does not have is linked to the start of the renewals
section of the volume for its half-year. The column link_scope says which
("page" or "section"), and transcription_link points to the Project Gutenberg
transcription of the same half-year.

Volume table: from https://onlinebooks.library.upenn.edu/cce/ (Dec 2026).
"""
import csv, sys, glob, re, collections
from pathlib import Path

G = "https://books.google.com/books?id={id}&pg=PA{page}"
IA = "https://archive.org/details/{id}/page/{page}/mode/1up"
# (year, half) -> (kind, id, first page of the renewals section, Gutenberg ebook number)
VOL = {
    (1950, 1): ("ia", "catalogofcopyri3414libr", 1, 11801), (1950, 2): ("ia", "catalogofcopyri3414libr", 61, 11802),
    (1951, 1): ("g", "2kYhAQAAIAAJ", 243, 11803), (1951, 2): ("g", "2kYhAQAAIAAJ", 633, 11804),
    (1952, 1): ("g", "CBYhAQAAIAAJ", 265, 11805), (1952, 2): ("g", "CBYhAQAAIAAJ", 691, 11806),
    (1953, 1): ("g", "whYhAQAAIAAJ", 303, 11807), (1953, 2): ("g", "ZRchAQAAIAAJ", 715, 11808),
    (1954, 1): ("g", "JBghAQAAIAAJ", 683, 11809), (1954, 2): ("g", "1RghAQAAIAAJ", 1523, 11810),
    (1955, 1): ("g", "oRkhAQAAIAAJ", 677, 11811), (1955, 2): ("g", "QRohAQAAIAAJ", 1497, 11812),
    (1956, 1): ("g", "qxshAQAAIAAJ", 675, 11813), (1956, 2): ("g", "qxshAQAAIAAJ", 1463, 11814),
    (1957, 1): ("g", "5hwhAQAAIAAJ", 687, 11815), (1957, 2): ("g", "5hwhAQAAIAAJ", 1559, 11816),
    (1958, 1): ("g", "ZB0hAQAAIAAJ", 713, 11817), (1958, 2): ("g", "MR4hAQAAIAAJ", 1597, 11818),
    (1959, 1): ("g", "TSEhAQAAIAAJ", 715, 11819), (1959, 2): ("g", "aCIhAQAAIAAJ", 1623, 11820),
    (1960, 1): ("g", "lNcgAQAAIAAJ", 771, 11821), (1960, 2): ("g", "lNcgAQAAIAAJ", 1753, 11822),
    (1961, 1): ("g", "pyMhAQAAIAAJ", 807, 11823), (1961, 2): ("g", "2iQhAQAAIAAJ", 1843, 11824),
    (1962, 1): ("g", "XiYhAQAAIAAJ", 855, 11825), (1962, 2): ("g", "8ychAQAAIAAJ", 1965, 11826),
    (1963, 1): ("g", "RhwhAQAAIAAJ", 919, 11827), (1963, 2): ("g", "DB0hAQAAIAAJ", 2157, 11828),
    (1964, 1): ("g", "jh0hAQAAIAAJ", 959, 11829), (1964, 2): ("g", "_x0hAQAAIAAJ", 2203, 11830),
    (1965, 1): ("ia", "catalogofcopy19653191lib", None, 11831), (1965, 2): ("g", "dyIhAQAAIAAJ", 2323, 11832),
    (1966, 1): ("g", "AyQhAQAAIAAJ", 1113, 11833), (1966, 2): ("g", "XSUhAQAAIAAJ", 2549, 11834),
    (1967, 1): ("g", "SCghAQAAIAAJ", 1129, 11835), (1967, 2): ("g", "2johAQAAIAAJ", 2575, 11836),
    (1968, 1): ("g", "7dkgAQAAIAAJ", 1241, 11837), (1968, 2): ("g", "CCshAQAAIAAJ", 2749, 11838),
    (1969, 1): ("g", "mSwhAQAAIAAJ", 1219, 11839), (1969, 2): ("g", "Vy4hAQAAIAAJ", 2737, 11840),
    (1970, 1): ("g", "fTAhAQAAIAAJ", 1417, 11841), (1970, 2): ("g", "ijIhAQAAIAAJ", 3183, 11842),
    (1971, 1): ("ia", "catalogofco1971325112libr", 1541, 11843), (1971, 2): ("ia", "catalogofcop197132511l", 3661, 11844),
    (1972, 1): ("g", "Hj4hAQAAIAAJ", 1677, 11845), (1972, 2): ("g", "3T8hAQAAIAAJ", 3791, 11846),
    (1973, 1): ("ia", "catalogofco1973327112libr", 1745, 11847), (1973, 2): ("g", "K0MhAQAAIAAJ", 3645, 11848),
    (1974, 1): ("g", "QUMhAQAAIAAJ", 2809, 11849), (1974, 2): ("g", "jkchAQAAIAAJ", 5559, 11850),
    (1975, 1): ("g", "Z0whAQAAIAAJ", 3084, None), (1975, 2): ("g", "tUIhAQAAIAAJ", 2840, None),
    (1976, 1): ("g", "YkghAQAAIAAJ", 3099, 11853), (1976, 2): ("g", "_kshAQAAIAAJ", 3203, 11854),
    (1977, 1): ("g", "3jwhAQAAIAAJ", 3242, 11855), (1977, 2): ("g", "vkAhAQAAIAAJ", 3678, 11856),
}
# 1951-53: contributions to periodicals (class B) are in Part 1B, a separate scan
PART1B = {(1951, 1): ("ia", "catalogofcopyrig351libr", 339), (1951, 2): ("ia", "catalogofcopyrig351libr", 667),
          (1952, 1): ("ia", "catalogofcopyrig361libr", 551), (1952, 2): ("ia", "catalogofcopyrig361libr", 1139),
          (1953, 1): ("g", "whYhAQAAIAAJ", 595)}
GUT = "https://onlinebooks.library.upenn.edu/webbin/gutbook/lookup?num={n}"


def url(kind, vid, page):
    if page is None:
        return f"https://archive.org/details/{vid}" if kind == "ia" else f"https://books.google.com/books?id={vid}"
    return (IA if kind == "ia" else G).format(id=vid, page=page)


def main(repo, nypl):
    D = Path(repo) / "data"
    where = {}
    for f in glob.glob(f"{nypl}/19[5-7]?-*.tsv"):
        if "from-db" in f:
            continue
        for r in csv.DictReader(open(f, encoding="utf-8"), delimiter="\t"):
            m = re.fullmatch(r"R0*(\d+)", (r.get("id") or "").strip())
            if m and r["volume"].isdigit() and r["number"].isdigit() and r["page"].isdigit():
                where.setdefault(f"R{m.group(1)}", (1946 + int(r["volume"]), int(r["number"]), int(r["page"]), r["part"]))
    st = collections.Counter()
    for f in sorted(glob.glob(str(D / "renewals" / "*.csv"))):
        rd = csv.DictReader(open(f, encoding="utf-8")); cols = rd.fieldnames; rows = list(rd)
        for c in ("link_scope", "transcription_link"):
            if c not in cols:
                cols.append(c)
        for r in rows:
            r.setdefault("link_scope", ""); r.setdefault("transcription_link", "")
            if r["link"] and "github.com" not in r["link"]:
                r["link_scope"] = r["link_scope"] or "page"
                continue
            if not (r["source"].startswith("Stanford") or r["source"].startswith("NYPL")):
                continue
            w = where.get(r["renewal_key"])
            if w:
                y, half, page, part = w
            else:
                if not (r["catalog_year"].isdigit() and r["catalog_half"] in ("JanJun", "JulDec")):
                    st["no volume known"] += 1; continue
                y, half, page, part = int(r["catalog_year"]), 1 if r["catalog_half"] == "JanJun" else 2, None, ""
            v = VOL.get((y, half))
            if not v:
                st["no volume known"] += 1; continue
            kind, vid, start, gut = v
            if part == "1B" or (r["class_1909"] == "B" and (y, half) in PART1B and part != "1A"):
                b = PART1B.get((y, half))
                if b:
                    kind, vid, start = b
            if page:
                r["link"], r["link_scope"], r["printed_page"] = url(kind, vid, page), "page", str(page)
                st["linked to its page"] += 1
            else:
                r["link"], r["link_scope"] = url(kind, vid, start), "section"
                st["linked to the renewals section of its volume"] += 1
            if gut:
                r["transcription_link"] = GUT.format(n=gut)
            if r["catalog_year"] != str(y) or r["catalog_half"] != ("JanJun" if half == 1 else "JulDec"):
                if w:
                    r["catalog_year"], r["catalog_half"] = str(y), "JanJun" if half == 1 else "JulDec"
        with open(f, "w", encoding="utf-8", newline="") as fh:
            wr = csv.DictWriter(fh, cols); wr.writeheader(); wr.writerows(rows)
    print(dict(st))


if __name__ == "__main__":
    main(*sys.argv[1:3])
