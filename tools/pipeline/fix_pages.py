"""Repair misread printed page numbers from the scan sequence, and recount coverage.

    python fix_pages.py <repo>

Within a scanned volume the printed page is the scan leaf plus a constant. Where a
row's page doesn't fit (the running head "1975" read as the page number, say) and
its scan leaf is known, the page is set from the leaf. coverage.csv's counts are
then recomputed from data/renewals (rows transcribed here or from Gutenberg).
"""
import csv, glob, gzip, re, sys, collections
from pathlib import Path


def leafnum(s):
    m = re.fullmatch(r"n(\d+)|(\d+)\.(?:jpe?g|png)|pdf p(\d+)", s or "")
    return int(next(g for g in m.groups() if g)) if m else None


def main(repo):
    D = Path(repo) / "data"
    scan = {}
    for f in glob.glob(str(D / "entries" / "*.csv.gz")):
        for e in csv.DictReader(gzip.open(f, "rt", encoding="utf-8")):
            scan[e["entry_id"]] = (e["source"], leafnum(e["scan"]))
    files = {}
    offs = collections.defaultdict(collections.Counter)
    for f in sorted(glob.glob(str(D / "renewals" / "*.csv"))):
        rd = csv.DictReader(open(f, encoding="utf-8")); files[f] = (rd.fieldnames, list(rd))
        for r in files[f][1]:
            s, n = scan.get(r["entry_id"], (None, None))
            if n is not None and r["printed_page"].isdigit():
                offs[s][int(r["printed_page"]) - n] += 1
    fixed = 0
    for f, (cols, rows) in files.items():
        for r in rows:
            s, n = scan.get(r["entry_id"], (None, None))
            if n is None or not offs[s]:
                continue
            off, cnt = offs[s].most_common(1)[0]
            if cnt < 20:
                continue
            want = n + off
            if not r["printed_page"].isdigit() or abs(int(r["printed_page"]) - want) > 2:
                r["printed_page"] = str(want); fixed += 1
        with open(f, "w", encoding="utf-8", newline="") as fh:
            w = csv.DictWriter(fh, cols); w.writeheader(); w.writerows(rows)
    c = collections.Counter()
    for cols, rows in files.values():
        for r in rows:
            if not r["source"].startswith(("Stanford", "NYPL")):
                c[(r["catalog_year"], r["catalog_volume"])] += 1
    rd = csv.DictReader(open(D / "coverage.csv", encoding="utf-8-sig")); cols = rd.fieldnames; cov = list(rd)
    for r in cov:
        k = (r["year"], r["class"])
        if k in c:
            r["counted"] = str(c[k])
        if r["reported"] and r["counted"]:
            r["difference"] = str(int(r["counted"]) - int(r["reported"]))
            r["pct"] = f"{100 * int(r['counted']) / int(r['reported']):.1f}"
    with open(D / "coverage.csv", "w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, cols); w.writeheader(); w.writerows(cov)
    print(f"page numbers repaired: {fixed}")


if __name__ == "__main__":
    main(sys.argv[1])
