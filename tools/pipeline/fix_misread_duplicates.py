"""Drop second copies of a renewal made by misreading its number.

    python fix_misread_duplicates.py <repo>

The suspect-number review showed a common failure: one printed entry becomes two
rows, one under its real number and one under a misread of it (a digit dropped,
added or changed: R34250 / R314250, R30467 / R30447). Such a pair has the same
registration number and renewal date, numbers one digit apart, and only one of
the two numbers sits among renewals of that date. The other row is dropped; if
the kept row had no entry text of its own (its number was found but its fields
were borrowed), it takes the dropped row's text. Pairs where the misfit is a
Stanford or NYPL record are left alone and flagged.
"""
import csv, sys, glob, re, bisect, collections, datetime as dt
from pathlib import Path

TEXT = ("title", "heading", "statement", "claimants", "claimant_codes", "claimant_text", "reg_date", "reg_year", "cross_refs")


def day(s):
    try:
        return dt.date.fromisoformat(s)
    except Exception:
        return None


def one_digit(a, b):
    if a == b:
        return False
    if len(a) == len(b):
        return sum(x != y for x, y in zip(a, b)) == 1
    if abs(len(a) - len(b)) != 1:
        return False
    s, l = sorted((a, b), key=len)
    return any(l[:i] + l[i + 1:] == s for i in range(len(l)))


def main(repo):
    D = Path(repo) / "data"
    data, cols = {}, None
    for f in sorted(glob.glob(str(D / "renewals" / "*.csv"))):
        rd = csv.DictReader(open(f, encoding="utf-8")); cols = rd.fieldnames; data[Path(f).stem] = list(rd)
    rows = [r for v in data.values() for r in v]
    num = lambda k: int(k[1:]) if re.fullmatch(r"R\d+", k) else None
    have = {num(r["renewal_key"]): r for r in rows if num(r["renewal_key"])}
    ks = sorted(have)

    def gap_days(n, d):
        i = bisect.bisect_left(ks, n)
        nb = [day(have[ks[j]]["renewal_date"]) for j in range(max(0, i - 6), min(len(ks), i + 7)) if ks[j] != n]
        nb = [x for x in nb if x]; d = day(d)
        return min(abs((x - d).days) for x in nb) if nb and d else None

    g = collections.defaultdict(list)
    for r in rows:
        if r["reg_key"] and num(r["renewal_key"]) and day(r["renewal_date"]):
            g[(r["reg_key"], r["renewal_date"])].append(r)
    drop, flag, st = {}, [], collections.Counter()
    for v in g.values():
        for i in range(len(v)):
            for j in range(i + 1, len(v)):
                a, b = v[i], v[j]
                if not one_digit(a["renewal_key"][1:], b["renewal_key"][1:]):
                    continue
                fa, fb = gap_days(num(a["renewal_key"]), a["renewal_date"]), gap_days(num(b["renewal_key"]), b["renewal_date"])
                if fa is None or fb is None or (fa <= 3) == (fb <= 3):
                    continue
                good, bad = (a, b) if fa <= 3 else (b, a)
                if bad["renewal_key"] in drop or good["renewal_key"] in drop:
                    continue
                if re.search(r"Stanford|NYPL", bad["source"]):
                    flag.append((bad, good)); st["left (Stanford/NYPL record)"] += 1; continue
                if "not its entry text" in good["notes"]:
                    for c in TEXT:
                        if bad[c]:
                            good[c] = bad[c]
                    good["notes"] = (good["notes"] + "; " if good["notes"] else "") + f"entry text from a second copy misread as {bad['renewal_key']}"
                    st["kept row given the entry text"] += 1
                else:
                    good["notes"] = (good["notes"] + "; " if good["notes"] else "") + f"a second copy misread as {bad['renewal_key']} was dropped"
                drop[bad["renewal_key"]] = good["renewal_key"]; st["dropped"] += 1
    for y in data:
        data[y] = [r for r in data[y] if r["renewal_key"] not in drop]
        with open(D / "renewals" / f"{y}.csv", "w", encoding="utf-8", newline="") as fh:
            w = csv.DictWriter(fh, cols); w.writeheader(); w.writerows(data[y])
    rd = csv.DictReader(open(D / "claimants.csv", encoding="utf-8")); cf = rd.fieldnames; cl = [r for r in rd if r["renewal_key"] not in drop]
    with open(D / "claimants.csv", "w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, cf); w.writeheader(); w.writerows(cl)
    rd = csv.DictReader(open(D / "rechecks.csv", encoding="utf-8")); rf = rd.fieldnames
    rc = [r for r in rd if r["renewal_key"] not in drop]
    for bad, good in flag:
        rc.append({"priority": "medium", "renewal_key": bad["renewal_key"], "catalog_year": bad["catalog_year"], "catalog_half": bad["catalog_half"],
                   "class": bad["class"], "source": bad["source"], "printed_page": bad["printed_page"], "link": bad["link"],
                   "reason": "possible misread duplicate", "detail": f"same registration and date as {good['renewal_key']}, which fits the numbering"})
    with open(D / "rechecks.csv", "w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, rf); w.writeheader(); w.writerows(rc)
    with open(D / "dropped_duplicates.csv", "w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh); w.writerow(["dropped", "kept"]); w.writerows(sorted(drop.items()))
    print(dict(st))


if __name__ == "__main__":
    main(sys.argv[1])
