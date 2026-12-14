"""Second pass for Part 1 renewals with no volume: the half-year from the numbering.

    python link_part1_neighbours.py <repo>

Renewal numbers were given in date order, and each half-year's Part 1 volume
lists that half-year's numbers. A Stanford record with no date and no NYPL
match is placed in the half-year of the nearest Part 1 renewals on either side
of it in the numbering that are placed (by NYPL), when both sides agree, and
linked to that volume's renewals section.
"""
import csv, sys, glob, re, bisect
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
from link_part1 import VOL, url, GUT


def main(repo):
    D = Path(repo) / "data"
    files = sorted(glob.glob(str(D / "renewals" / "*.csv")))
    data = {f: list(csv.DictReader(open(f, encoding="utf-8"))) for f in files}
    cols = csv.DictReader(open(files[0], encoding="utf-8")).fieldnames
    placed = sorted((int(r["renewal_key"][1:]), r["catalog_year"], r["catalog_half"]) for v in data.values() for r in v
                    if re.fullmatch(r"R\d+", r["renewal_key"]) and r.get("link_scope") == "page"
                    and (r["source"].startswith("Stanford") or r["source"].startswith("NYPL")))
    nums = [p[0] for p in placed]
    n = 0
    for f, v in data.items():
        for r in v:
            if not (r["source"].startswith("Stanford") or r["source"].startswith("NYPL")) or (r["link"] and "github.com" not in r["link"]):
                continue
            if not re.fullmatch(r"R\d+", r["renewal_key"]):
                continue
            k = int(r["renewal_key"][1:]); i = bisect.bisect_left(nums, k)
            if i == 0 or i >= len(nums):
                continue
            a, b = placed[i - 1], placed[i]
            if (a[1], a[2]) != (b[1], b[2]) or b[0] - a[0] > 2000 or not a[1].isdigit():
                continue
            v_ = VOL.get((int(a[1]), 1 if a[2] == "JanJun" else 2))
            if not v_:
                continue
            kind, vid, start, gut = v_
            r["catalog_year"], r["catalog_half"] = a[1], a[2]
            r["link"], r["link_scope"] = url(kind, vid, start), "section"
            r["transcription_link"] = GUT.format(n=gut) if gut else ""
            r["notes"] = (r["notes"] + "; " if r["notes"] else "") + f"half-year from the numbering: R{a[0]} and R{b[0]} on either side are both in the {a[1]} {a[2]} volume"
            n += 1
    for f, v in data.items():
        with open(f, "w", encoding="utf-8", newline="") as fh:
            w = csv.DictWriter(fh, cols); w.writeheader(); w.writerows(v)
    print("placed by the numbering:", n)


if __name__ == "__main__":
    main(sys.argv[1])
