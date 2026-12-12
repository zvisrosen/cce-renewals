"""Add renewals from HathiTrust's copy of pages missing (unprinted) in the scan we used.

    python merge_hathi_pages.py <repo> <hathi pdf> <first printed page> <first seq> <catalog year> <half> <class>

Parses Google's OCR text layer of each page with the entry parser. A renewal is
added only if its number is missing from the dataset and falls in the renewal-
number sequence where it should (renewal date within a month of its neighbours);
rows are 'full' only if the © date, registration, renewal date and claimant all
pass checks. Google's reading order can scramble words within a title, so every
row is listed in rechecks (medium if incomplete, low otherwise).
"""
import csv, glob, re, sys, subprocess, bisect, collections
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import parse_entries as P
from merge_stanford import persons, num


def main(repo, pdf, first_page, first_seq, year, half, cls):
    first_page, first_seq = int(first_page), int(first_seq)
    D = Path(repo) / "data"
    data, cols = {}, None
    for f in sorted(glob.glob(str(D / "renewals" / "*.csv"))):
        rd = csv.DictReader(open(f, encoding="utf-8")); cols = rd.fieldnames; data[Path(f).stem] = list(rd)
    have = {int(r["renewal_key"][1:]): r["renewal_date"] for v in data.values() for r in v if re.fullmatch(r"R\d{1,6}", r["renewal_key"])}
    ks = sorted(have)
    item = re.search(r"hdl\.handle\.net/2027/([a-z0-9]+\.[\w$]+)", subprocess.run(["pdftotext", "-l", "1", pdf, "-"], capture_output=True, text=True).stdout)
    item = item.group(1) if item else ""
    npages = int(re.search(r"Pages:\s+(\d+)", subprocess.run(["pdfinfo", pdf], capture_output=True, text=True).stdout).group(1))
    m12 = lambda d: int(d[:4]) * 12 + int(d[5:7])
    def fits(n, iso):
        i = bisect.bisect_left(ks, n)
        nb = [have[ks[j]] for j in range(max(0, i - 5), min(len(ks), i + 5)) if len(have[ks[j]]) == 10]
        if not iso:
            return True                       # no renewal date read: accept the number (it fills a gap), as partial
        return not nb or min(abs(m12(iso) - m12(x)) for x in nb) <= 1
    found = {}
    for pi in range(2, npages + 1):
        page = first_page + pi - 2
        t = subprocess.run(["pdftotext", "-f", str(pi), "-l", str(pi), pdf, "-"], capture_output=True, text=True).stdout
        t = re.sub(r"(?m)^\s*(?:RENEWAL REGISTRATIONS|MUSIC|July\s*-\s*Dec\.?|\d{4})\s*$", "", t)
        t = re.sub(r" ([;,.)])", r"\1", t); t = re.sub(r"\( ", "(", t); t = re.sub(r"(\d) (\d)", r"\1\2", t)
        for r in P.parse_entry({"text": t, "class": cls, "r_numbers": "", "year": year}):
            m = re.fullmatch(r"R(\d+)", r["r"] or "")
            if not m or int(m.group(1)) in have:
                continue
            n = int(m.group(1)); rdi = P.iso(r.get("renewal_date") or ""); cdi = P.iso(r.get("copyright_date") or "")
            if not fits(n, rdi):
                continue                      # not where this number belongs: probably a misread
            yrs = int(year) - int(cdi[:4]) if cdi else None
            ok = bool(rdi) and bool(r.get("reg")) and yrs is not None and 26 <= yrs <= 29 and bool(r.get("claimants"))
            if n not in found or (ok and not found[n][1]):
                found[n] = (page, ok, r, cdi if yrs is not None and 26 <= yrs <= 29 else "", rdi)
    add, rc_new, new_claim = [], [], []
    for n, (page, ok, r, cdi, rdi) in sorted(found.items()):
        title, statement, xr = P.split_desc(r.get("description", ""), cls)
        cl = r.get("claimants") or []
        row = {c: "" for c in cols}
        reg = P.reg_key(r["reg"]) if r.get("reg") else ""
        row.update({"renewal_key": f"R{n}", "renewal_date": rdi, "renewal_year": rdi[:4], "reg_key": reg,
                    "reg_date": cdi, "reg_year": cdi[:4], "class_1909": reg[:1], "class": cls, "catalog_volume": cls,
                    "title": title, "statement": statement, "claimant_text": r.get("claimant_text", ""),
                    "claimants": "; ".join(x for x, c, w in cl), "claimant_codes": "; ".join(c + (f" of {w}" if w else "") for x, c, w in cl),
                    "catalog_year": year, "catalog_half": half, "source": f"HathiTrust {item}", "printed_page": str(page),
                    "link": f"https://babel.hathitrust.org/cgi/pt?id={item}&seq={first_seq + page - first_page}",
                    "parse": "full" if ok else "partial",
                    "notes": "from HathiTrust's copy of a page unprinted in the scan used elsewhere (Google OCR; word order in titles may be scrambled)"})
        add.append(row)
        rc_new.append({"priority": "low" if ok else "medium", "renewal_key": row["renewal_key"], "catalog_year": year,
                       "catalog_half": half, "class": cls, "source": row["source"], "printed_page": str(page), "link": row["link"],
                       "reason": "from HathiTrust page (Google OCR)", "detail": "check title word order" if ok else "fields incomplete or failed checks"})
        for x, c, w in cl:
            for p in persons(x):
                new_claim.append([row["renewal_key"], year, p, x, c, P.CODES.get(c, ""), w])
    data[year].extend(add)
    data[year].sort(key=lambda r: num(r["renewal_key"]))
    with open(D / "renewals" / f"{year}.csv", "w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, cols); w.writeheader(); w.writerows(data[year])
    with open(D / "claimants.csv", "a", encoding="utf-8", newline="") as fh:
        csv.writer(fh).writerows(new_claim)
    rc = list(csv.DictReader(open(D / "rechecks.csv", encoding="utf-8")))
    rc += rc_new
    pr = {"high": 0, "medium": 1, "low": 2}; rc.sort(key=lambda r: pr.get(r["priority"], 3))
    with open(D / "rechecks.csv", "w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, list(rc[0].keys())); w.writeheader(); w.writerows(rc)
    print(f"added {len(add)} ({sum(1 for a in add if a['parse'] == 'full')} full) from {item}, pages {first_page}-{first_page + npages - 2}")
    print(collections.Counter(a["printed_page"] for a in add).most_common())


if __name__ == "__main__":
    main(*sys.argv[1:8])
