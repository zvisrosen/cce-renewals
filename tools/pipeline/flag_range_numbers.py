"""Mark renewals whose number was recovered from a printed range or list and check
them against the renewal-number sequence.

    python flag_range_numbers.py <repo> <data dir from before the range fix>

Renewal numbers were assigned in date order, so a recovered number whose renewal
date is more than 45 days outside those of its ten nearest neighbours is listed
in rechecks.csv ("recovered renewal number out of sequence").
"""
import csv, glob, bisect, datetime, sys, collections
from pathlib import Path

EXT = ("Stanford", "NYPL", "Project")


def dt(s):
    try:
        return datetime.date.fromisoformat(s)
    except Exception:
        return None


def main(repo, old_dir):
    D = Path(repo) / "data"
    old = set()
    for f in glob.glob(str(Path(old_dir) / "renewals" / "*.csv")):
        for r in csv.DictReader(open(f, encoding="utf-8")):
            if not r["source"].startswith(EXT):
                old.add(r["renewal_key"])
    data, cols = {}, None
    for f in sorted(glob.glob(str(D / "renewals" / "*.csv"))):
        rd = csv.DictReader(open(f, encoding="utf-8")); cols = rd.fieldnames; data[f] = list(rd)
    rows = {r["renewal_key"]: r for v in data.values() for r in v}
    ref = sorted((int(k[1:]), dt(r["renewal_date"])) for k, r in rows.items()
                 if k in old and k[1:].isdigit() and k.startswith("R") and dt(r["renewal_date"]))
    nums = [n for n, _ in ref]
    flag, st = [], collections.Counter()
    for k, r in rows.items():
        if r["source"].startswith(EXT) or k in old or not k[1:].isdigit():
            continue
        if "Internet Archive's OCR" not in r["notes"]:
            r["notes"] = "; ".join(x for x in (r["notes"], "renewal number recovered from a printed range or list") if x)
        i = bisect.bisect_left(nums, int(k[1:]))
        neigh = [ref[j][1] for j in range(max(0, i - 5), min(len(ref), i + 5))]
        d = dt(r["renewal_date"])
        pad = datetime.timedelta(days=45)
        if not d or not (min(neigh) - pad <= d <= max(neigh) + pad):
            flag.append(r); st["flagged"] += 1
        else:
            st["fits sequence"] += 1
    for f, v in data.items():
        with open(f, "w", encoding="utf-8", newline="") as fh:
            w = csv.DictWriter(fh, cols); w.writeheader(); w.writerows(v)
    rc = list(csv.DictReader(open(D / "rechecks.csv", encoding="utf-8")))
    rcols = list(rc[0].keys())
    for r in flag:
        rc.append({"priority": "medium", "renewal_key": r["renewal_key"], "catalog_year": r["catalog_year"],
                   "catalog_half": r["catalog_half"], "class": r["class"], "source": r["source"],
                   "printed_page": r["printed_page"], "link": r["link"],
                   "reason": "recovered renewal number out of sequence" if "Internet Archive" not in r["notes"] else "renewal from IA OCR out of sequence",
                   "detail": f"renewal date {r['renewal_date'] or '-'} doesn't fit the numbers around it"})
    pr = {"high": 0, "medium": 1, "low": 2}
    rc.sort(key=lambda r: pr.get(r["priority"], 3))
    with open(D / "rechecks.csv", "w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, rcols); w.writeheader(); w.writerows(rc)
    print(dict(st))


if __name__ == "__main__":
    main(*sys.argv[1:3])
