"""Rows that are really book renewals.

    python borrowed_to_stanford.py <repo> <stanford csv> <keys file>

Some renewal numbers were placed in a music, drama, art, map or periodicals
volume because they fell in a gap of that volume's numbering, and took their
fields from a neighbouring entry or a local model. Renewal numbers are shared by
all classes, and these numbers are printed in none of our readings of that
volume, but the Stanford database (Part 1, books) has them. Such a row is
replaced by the Stanford record. <keys file> lists, one per line, the renewal
numbers printed in no reading of their volume.
"""
import csv, sys, glob, re, collections
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
from parse_entries import claimants, CODES, iso, reg_key
from merge_stanford import persons, tidy, num


def main(repo, stan, keysfile):
    D = Path(repo) / "data"
    unprinted = {l.strip() for l in open(keysfile) if l.strip()}
    data, cols = {}, None
    for f in sorted(glob.glob(str(D / "renewals" / "*.csv"))):
        rd = csv.DictReader(open(f, encoding="utf-8")); cols = rd.fieldnames; data[Path(f).stem] = list(rd)
    S = {}
    for x in csv.DictReader(open(stan, encoding="utf-8", errors="replace")):
        m = re.fullmatch(r"R0*(\d+)", x["ID"].strip())
        if m:
            S.setdefault(f"R{m.group(1)}", x)
    st = collections.Counter(); repl = {}; flagged = []
    for y, v in data.items():
        for i, r in enumerate(v):
            k = r["renewal_key"]
            if "not its entry text" not in r["notes"] or "Stanford database:" not in r["notes"] or k not in S:
                continue
            if k not in unprinted:
                flagged.append(r); st["printed in some reading: flagged"] += 1; continue
            x = S[k]
            reg = re.sub(r"[\s-]", "", x["OREG"]).upper()
            reg = reg_key(reg) if re.match(r"[A-Z]+\d", reg) else ""
            rd, od = iso(x["DREG"]), iso(x["ODAT"])
            cl = claimants(x["CLNA"]) if x["CLNA"] else []
            row = {c: "" for c in cols}
            row.update({"renewal_key": k, "renewal_date": rd, "renewal_year": rd[:4] if rd else "",
                        "reg_key": reg, "reg_date": od, "reg_year": od[:4] if od else "",
                        "class_1909": reg[:1] if reg else "A", "class": "books", "catalog_volume": "books (Part 1)",
                        "title": tidy(x["TITLE"]), "statement": tidy(x["AUTHOR"].replace("\\,", ",")),
                        "claimants": "; ".join(n for n, c, o in cl), "claimant_codes": "; ".join(c + (f" of {o}" if o else "") for n, c, o in cl),
                        "claimant_text": x["CLNA"], "catalog_year": (rd or y)[:4], "catalog_half": ("JanJun" if rd and int(rd[5:7]) <= 6 else "JulDec") if rd else "",
                        "source": "Stanford Copyright Renewal Database", "parse": "full" if (rd and reg and od and cl) else "partial",
                        "notes": f"from the Stanford Copyright Renewal Database; the number had been placed in the {r['catalog_year']} {r['class']} volume, "
                                 f"where it is not printed, with borrowed fields"})
            repl[k] = (y, i, row); st["replaced by the Stanford book record"] += 1
    for k, (y, i, row) in repl.items():
        data[y][i] = None
        data.setdefault(row["catalog_year"], []).append(row)
    for y in data:
        data[y] = [r for r in data[y] if r]
        data[y].sort(key=lambda r: (0, num(r["renewal_key"])) if re.fullmatch(r"R\d+", r["renewal_key"]) else (1, 0))
        with open(D / "renewals" / f"{y}.csv", "w", encoding="utf-8", newline="") as fh:
            w = csv.DictWriter(fh, cols); w.writeheader(); w.writerows(data[y])
    rd_ = csv.DictReader(open(D / "claimants.csv", encoding="utf-8")); cf = rd_.fieldnames
    out = [r for r in rd_ if r["renewal_key"] not in repl]
    for k, (_, _, row) in repl.items():
        for n, c, o in claimants(row["claimant_text"]) if row["claimant_text"] else []:
            for p in persons(n):
                out.append(dict(zip(cf, [k, row["catalog_year"], p, n, c, CODES.get(c, ""), o])))
    with open(D / "claimants.csv", "w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, cf); w.writeheader(); w.writerows(out)
    rd_ = csv.DictReader(open(D / "rechecks.csv", encoding="utf-8")); rf = rd_.fieldnames
    rc = [r for r in rd_ if r["renewal_key"] not in repl]
    for r in flagged:
        rc.append({"priority": "medium", "renewal_key": r["renewal_key"], "catalog_year": r["catalog_year"], "catalog_half": r["catalog_half"],
                   "class": r["class"], "source": r["source"], "printed_page": r["printed_page"], "link": r["link"],
                   "reason": "may be a book renewal", "detail": "borrowed fields; the Stanford database has this number for a book"})
    with open(D / "rechecks.csv", "w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, rf); w.writeheader(); w.writerows(rc)
    print(dict(st))


if __name__ == "__main__":
    main(*sys.argv[1:4])
