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


def dl(a, b):
    """Damerau-Levenshtein distance (adjacent transpositions count once)."""
    d = [[0] * (len(b) + 1) for _ in range(len(a) + 1)]
    for i in range(len(a) + 1):
        d[i][0] = i
    for j in range(len(b) + 1):
        d[0][j] = j
    for i in range(1, len(a) + 1):
        for j in range(1, len(b) + 1):
            d[i][j] = min(d[i - 1][j] + 1, d[i][j - 1] + 1, d[i - 1][j - 1] + (a[i - 1] != b[j - 1]))
            if i > 1 and j > 1 and a[i - 1] == b[j - 2] and a[i - 2] == b[j - 1]:
                d[i][j] = min(d[i][j], d[i - 2][j - 2] + 1)
    return d[-1][-1]


def from_ia(r):
    return "page our OCR missed" in r["notes"] or r["notes"].startswith("from the Internet Archive's OCR (")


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
                nt = lambda t: re.sub(r"[^a-z]", "", t.lower())[:6]
                if (len(nt(bad["title"])) == 6 and len(nt(good["title"])) == 6 and nt(bad["title"]) != nt(good["title"])
                        and "not its entry text" not in good["notes"]):
                    flag.append((bad, good)); st["left (different titles)"] += 1; continue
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
    # Rows read only from the Internet Archive's OCR that repeat an entry we already
    # have from our own reading: same renewal date, the same registration (or the same
    # title with a registration one or two characters off), and a renewal number within
    # two digit-edits of ours (a digit dropped, added, changed or two swapped).
    norm = lambda t: re.sub(r"[^a-z]", "", t.lower())[:20]
    idx = collections.defaultdict(list)
    for r in rows:
        if not from_ia(r) and r["renewal_key"] not in drop:
            if r["reg_key"]:
                idx[("reg", r["reg_key"], r["renewal_date"])].append(r)
            if len(norm(r["title"])) >= 8:
                idx[("t", norm(r["title"]), r["renewal_date"])].append(r)
    for r in rows:
        if not from_ia(r) or r["renewal_key"] in drop or not num(r["renewal_key"]):
            continue
        cand = idx.get(("reg", r["reg_key"], r["renewal_date"]), []) if r["reg_key"] else []
        if len(norm(r["title"])) >= 8 and r["class"] != "periodicals":
            cand += [o for o in idx.get(("t", norm(r["title"]), r["renewal_date"]), []) if o["reg_key"] and r["reg_key"] and dl(o["reg_key"], r["reg_key"]) <= 2]
        for o in cand:
            a, b = r["renewal_key"][1:], o["renewal_key"][1:]
            if o["renewal_key"] == r["renewal_key"] or not num(o["renewal_key"]) or dl(a, b) > 2:
                continue
            if r["class"] == "periodicals" and abs(int(a) - int(b)) <= 20:
                continue   # runs of issues share registrations; too close to call
            ta, tb = norm(r["title"]), norm(o["title"])
            if len(ta) >= 6 and len(tb) >= 6 and ta[:6] != tb[:6]:
                continue   # one registration can cover several titles (a folio of songs)
            drop[r["renewal_key"]] = o["renewal_key"]
            o["notes"] = (o["notes"] + "; " if o["notes"] else "") + f"a second copy read from the Internet Archive's OCR as {r['renewal_key']} was dropped"
            st["dropped (IA OCR repeat of an entry we have)"] += 1
            break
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
