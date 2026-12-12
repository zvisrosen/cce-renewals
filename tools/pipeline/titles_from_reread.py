"""Take titles, credits and claimants from a second OCR of the same pages where
its entry is clearly the same one (same renewal number and a registration
number within one digit, or the same © date), leaving numbers and dates alone.

    python titles_from_reread.py <repo> <dir of NNNNNNNN.txt> <seq->page offset> <year> <class> <source prefix> <reader name>

Used for HathiTrust pages where LightOn 4B reads text well but invents
numbers on a degraded scan, while Google's OCR reads numbers well but can
scramble word order.
"""
import csv, glob, re, sys, os, collections
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import parse_entries as P


def close(a, b):
    da, db = re.sub(r"\D", "", a), re.sub(r"\D", "", b)
    return a[:2] == b[:2] and len(da) == len(db) and sum(x != y for x, y in zip(da, db)) <= 1


def main(repo, d, off, year, cls, prefix, reader):
    off = int(off); D = Path(repo) / "data"
    f = D / "renewals" / f"{year}.csv"
    rd = csv.DictReader(open(f, encoding="utf-8")); cols = rd.fieldnames; rows = list(rd)
    target = {r["renewal_key"]: r for r in rows if r["source"].startswith(prefix)}
    alt = collections.defaultdict(list)
    for p in glob.glob(os.path.join(d, "*.txt")):
        t = open(p, encoding="utf-8").read()
        for r in P.parse_entry({"text": t, "class": cls, "r_numbers": "", "year": year}):
            alt[r["r"]].append(r)
    st = collections.Counter(); done = set()
    for k, o in target.items():
        cands = [a for a in alt.get(k, []) if (a.get("reg") and o["reg_key"] and close(P.reg_key(a["reg"]), o["reg_key"]))
                 or (o["reg_date"] and P.iso(a.get("copyright_date") or "") == o["reg_date"])]
        if len(cands) != 1:
            st["no clear match"] += 1; continue
        a = cands[0]
        title, statement, xr = P.split_desc(a.get("description", ""), cls)
        if not title:
            st["no title"] += 1; continue
        o["title"], o["statement"] = title, statement
        if a.get("claimant_text"):
            o["claimant_text"] = a["claimant_text"]
        o["notes"] += f"; title, credits and claimant text from {reader} (numbers and dates from Google's OCR)"
        st["titles replaced"] += 1; done.add(k)
    with open(f, "w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, cols); w.writeheader(); w.writerows(rows)
    rc = list(csv.DictReader(open(D / "rechecks.csv", encoding="utf-8"))); n0 = len(rc)
    rc = [r for r in rc if not (r["renewal_key"] in done and r["priority"] == "low" and r["detail"] == "check title word order")]
    for r in rc:
        if r["renewal_key"] in done and r["detail"] == "fields incomplete or failed checks":
            r["detail"] = "fields incomplete or failed checks (title from a second reading)"
    with open(D / "rechecks.csv", "w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, list(rc[0].keys())); w.writeheader(); w.writerows(rc)
    print(dict(st), f"rechecks {n0} -> {len(rc)}")


if __name__ == "__main__":
    main(*sys.argv[1:8])
