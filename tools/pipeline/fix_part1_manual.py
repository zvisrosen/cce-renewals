"""Part 1 renewals settled by hand against the page (Dec 13, 2026).

    python fix_part1_manual.py <repo>
"""
import csv, sys, glob
from pathlib import Path

DROP = {
    # Stanford's R25 is a garbled copy of R256538 (Hoover and his times, A56147): the
    # catalog (1960 Jan-Jun, p. 791) prints only R256538, Gwendolen B. Penniman (C),
    # 12Apr60, with a cross-reference to R244152.
    "R25": "R256538",
}
SET = {
    "R676323": {  # added from the page readings without a link or volume
        "catalog_volume": "periodicals", "link": "https://archive.org/details/1977periodicalsj3312libr/page/487/mode/1up",
        "link_scope": "page", "notes_add": "link added by hand from the printed page",
    },
    "R182615": {  # BURNET, JOHN. Platonism: 1957 Jan-Jun, p. 696 (cross-referenced in the volume before)
        "renewal_date": "1956-11-23", "renewal_year": "1956", "catalog_year": "1957", "catalog_half": "JanJun",
        "printed_page": "696", "link": "https://archive.org/details/catalogofcopyrig3111lib/page/696/mode/1up",
        "link_scope": "page", "transcription_link": "https://onlinebooks.library.upenn.edu/webbin/gutbook/lookup?num=11815",
        "parse": "full",
        "notes_add": "date, page and link checked against the page by hand; the catalog prints \"ends 23Nov56 (17USC sec.216)\" for the renewal date",
    },
}


def main(repo):
    D = Path(repo) / "data"
    for f in sorted(glob.glob(str(D / "renewals" / "*.csv"))):
        rd = csv.DictReader(open(f, encoding="utf-8")); cols = rd.fieldnames; rows = list(rd)
        out = []
        for r in rows:
            if r["renewal_key"] in DROP:
                continue
            if r["renewal_key"] in SET:
                s = dict(SET[r["renewal_key"]]); add = s.pop("notes_add")
                r.update(s); r["notes"] = (r["notes"] + "; " if r["notes"] else "") + add
            out.append(r)
        if len(out) != len(rows) or any(r["renewal_key"] in SET for r in rows):
            with open(f, "w", encoding="utf-8", newline="") as fh:
                w = csv.DictWriter(fh, cols); w.writeheader(); w.writerows(out)
    for name in ("claimants.csv", "rechecks.csv"):
        p = D / name
        rd = csv.DictReader(open(p, encoding="utf-8")); cols = rd.fieldnames
        rows = [r for r in rd if r["renewal_key"] not in DROP]
        with open(p, "w", encoding="utf-8", newline="") as fh:
            w = csv.DictWriter(fh, cols); w.writeheader(); w.writerows(rows)
    print("done")


if __name__ == "__main__":
    main(sys.argv[1])
