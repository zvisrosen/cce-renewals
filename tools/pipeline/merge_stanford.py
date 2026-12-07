"""Merge the Stanford Copyright Renewal Database into data/.

    python merge_stanford.py 20170427-copyright-renewals-records.csv <repo>

Stanford's file covers Class A (book) renewals received 1950-1992, transcribed
from Part 1 of the Catalog (1950-77) and the Copyright Office's online records
(1978-92). Only the 1950-77 R numbers are merged; the RE numbers are already in
the Copyright Office data.

* Renewals not already in data/renewals are added with source "Stanford
  Copyright Renewal Database".
* Renewals already there (the 1950 combined volume, and some books listed in
  the class parts) keep our reading; Stanford's registration, date and title
  are added to `notes`, and disagreements on the registration number go to
  data/rechecks.csv.
Also strips catalog section headings ("RENEWAL REGISTRATIONS ... interfiled.")
that the parser attached to the first title on a page.
"""
import csv, re, sys, glob, collections
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
from parse_entries import iso, reg_key, claimants, CODES, tidy

SRC = "Stanford Copyright Renewal Database"
SPLIT = re.compile(r"\s*(?:,\s(?!(?:Inc|Ltd|Co|Corp|Jr|Sr|S\.A|GmbH|G\.m\.b\.H|Limited|LLC|Esq|et al|a\s|an\s|the\s|as\s|division|successor|subsidiary)\b)|\s&\s|\sand\s)")
BOILER = re.compile(r"(?s)^.*(?:interfiled\.|in each entry\.|interlined\.|by this (?:catalog|issue)\.|for which renewal registrations[^.]*\.|"
                    r"RENEWAL (?:COPYRIGHT )?REGISTRATIONS(?:\s*[-—–]\s*[A-Z ,]+?(?=\s[A-Z][a-z]|\s[A-Z]{2,}\s)|(?:\s+[A-Z][a-z]+\s+(?=[A-Z])))?)\s*")


def persons(name):
    if re.search(r"\b(?:Inc|Ltd|Co|Corp|Company|Corporation|Publishing|Pictures|Music|Press|Society|Trust|Productions)\b", name):
        return [name]
    parts = [tidy(p) for p in SPLIT.split(name) if tidy(p)]
    return parts if all(len(p.split()) >= 2 for p in parts) else [name]


def rk(s):
    m = re.match(r"\s*([A-Z]+)\s*0*(\d+)", s or "")
    return f"{m.group(1)}{int(m.group(2))}" if m else ""


def num(k):
    return (k.startswith("RR"), int(re.sub(r"\D", "", k) or 0))


def main(stan, repo):
    repo = Path(repo); D = repo / "data"
    files = {Path(f).stem: f for f in glob.glob(str(D / "renewals" / "*.csv"))}
    data, cols = {}, None
    for y, f in files.items():
        with open(f, encoding="utf-8", newline="") as fh:
            r = csv.DictReader(fh); cols = r.fieldnames
            data[y] = list(r)
    ours = {row["renewal_key"]: row for rows in data.values() for row in rows}

    stripped = 0
    for row in ours.values():
        t = row["title"]
        if re.search(r"RENEWAL (?:COPYRIGHT )?REGISTRATIONS|renewal registrations during|interfiled\.", t):
            new = tidy(BOILER.sub("", t))
            new = re.sub(r"^(?:\d{1,4}\s+)?(?:[A-Z]\s+(?=[A-Z0-9(\"']))?", "", new)   # page number, section letter
            if new and new != t:
                row["title"] = new; stripped += 1
                row["notes"] = "; ".join(x for x in (row["notes"], "catalog section heading removed from title") if x)

    srows = [x for x in csv.DictReader(open(stan, encoding="utf-8", errors="replace")) if not x["ID"].startswith("RE")]
    # Series whose renewal numbers mostly collide with other works already read from the
    # catalog (e.g. 2,257 "Superman (In New York post ...)" strips in 1974): the numbers
    # in Stanford's file are not reliable for these, so the rest are flagged.
    grp = collections.defaultdict(lambda: [0, 0])
    def gkey(x):
        return (re.split(r"\s*[(,.:]", x["TITLE"].strip())[0][:40].lower(), x["DATE"])
    for x in srows:
        g = grp[gkey(x)]; g[0] += 1
        o = ours.get(rk(x["ID"]))
        if o and iso(x["DREG"]) != o["renewal_date"]:
            g[1] += 1
    suspect = {k for k, (n, c) in grp.items() if n >= 20 and c / n > 0.25}
    added, agree, differ, dup = [], 0, [], 0
    seen = {}
    new_claim = []
    for x in srows:
        k = rk(x["ID"])
        if not k:
            continue
        reg = re.sub(r"[\s-]", "", x["OREG"]).upper()      # "A5-4844" -> "A54844", as in our data
        reg = reg_key(rk(reg)) if re.match(r"[A-Z]+\d", reg) else ""
        title = tidy(x["TITLE"]); author = tidy(x["AUTHOR"].replace("\\,", ","))
        if k in seen:
            dup += 1
            if seen[k]["reg_key"] != reg:
                seen[k]["notes"] += f"; Stanford also lists {k} for {reg} ({title[:60]})"
            continue
        if k in ours:
            o = ours[k]
            note = f"Stanford database: {reg or '-'}, {iso(x['ODAT']) or x['ODAT']}, {title[:80]}"
            if reg and o["reg_key"] == reg:
                agree += 1; note = "agrees with Stanford database"
            else:
                differ.append((o, reg, x["ODAT"], title))
            o["notes"] = "; ".join(v for v in (o["notes"], note) if v)
            continue
        rd, od = iso(x["DREG"]), iso(x["ODAT"])
        cl = claimants(x["CLNA"]) if x["CLNA"] else []
        cat = (rd or x["DATE"])[:4]
        half = "JanJun" if rd and int(rd[5:7]) <= 6 else ("JulDec" if rd else "")
        row = {c: "" for c in cols}
        row.update({"renewal_key": k, "renewal_date": rd, "renewal_year": rd[:4] if rd else x["DATE"],
                    "reg_key": reg, "reg_date": od, "reg_year": od[:4] if od else "",
                    "class_1909": reg[:1] if reg else "A", "class": "books", "catalog_volume": "books (Part 1)",
                    "title": title, "statement": author,
                    "claimants": "; ".join(n for n, c, o in cl),
                    "claimant_codes": "; ".join(c + (f" of {o}" if o else "") for n, c, o in cl),
                    "claimant_text": x["CLNA"], "catalog_year": cat, "catalog_half": half, "source": SRC,
                    "parse": "full" if (rd and reg and od and cl) else "partial",
                    "notes": "from the Stanford Copyright Renewal Database (data file of 2017-04-27)"})
        dc = []
        if rd and od and not (25 <= int(rd[:4]) - int(od[:4]) <= 30):
            dc.append(f"renewed {int(rd[:4]) - int(od[:4])} years after ©")
        row["date_check"] = "; ".join(dc)
        if gkey(x) in suspect:
            row["notes"] += "; renewal number suspect: most of this series' numbers in Stanford's file belong to other works"
            row["parse"] = "partial"
        seen[k] = row
        added.append(row)
        for n, c, o in cl:
            for p in persons(n):
                new_claim.append([k, cat, p, n, c, CODES.get(c, ""), o])

    for row in added:
        y = row["catalog_year"]
        data.setdefault(y, []).append(row)
    for y, rows in data.items():
        rows.sort(key=lambda r: num(r["renewal_key"]))
        with open(D / "renewals" / f"{y}.csv", "w", encoding="utf-8", newline="") as fh:
            w = csv.DictWriter(fh, cols); w.writeheader(); w.writerows(rows)

    with open(D / "claimants.csv", "a", encoding="utf-8", newline="") as fh:
        csv.writer(fh).writerows(new_claim)

    rc = list(csv.DictReader(open(D / "rechecks.csv", encoding="utf-8")))
    rcols = list(rc[0].keys())
    for o, reg, od, title in differ:
        rc.append({"priority": "medium", "renewal_key": o["renewal_key"], "catalog_year": o["catalog_year"],
                   "catalog_half": o["catalog_half"], "class": o["class"], "source": o["source"],
                   "printed_page": o["printed_page"], "link": o["link"], "reason": "differs from Stanford database",
                   "detail": f"ours {o['reg_key'] or '-'} / {o['title'][:60]}; Stanford {reg or '-'} {od} / {title[:60]}"})
    for row in added:
        if row["parse"] != "full" or row["date_check"]:
            rc.append({"priority": "medium" if "suspect" in row["notes"] else "low", "renewal_key": row["renewal_key"], "catalog_year": row["catalog_year"],
                       "catalog_half": row["catalog_half"], "class": "books", "source": SRC, "printed_page": "",
                       "link": "", "reason": "Stanford record " + ("suspect renewal number" if "suspect" in row["notes"] else "incomplete" if row["parse"] != "full" else "date check"),
                       "detail": row["date_check"] or ("renewal number collides with other works for most of this series" if "suspect" in row["notes"] else "missing field in Stanford's record")})
    pr = {"high": 0, "medium": 1, "low": 2}
    rc.sort(key=lambda r: pr.get(r["priority"], 3))
    with open(D / "rechecks.csv", "w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, rcols); w.writeheader(); w.writerows(rc)

    print(f"suspect series: {sorted(suspect)}")
    print(f"section headings stripped from titles: {stripped}")
    print(f"Stanford pre-1978 rows: {len(srows):,}; duplicates in Stanford's file: {dup}")
    print(f"added: {len(added):,} (full {sum(r['parse']=='full' for r in added):,})")
    print(f"already ours: agree {agree:,}, differ {len(differ):,}")
    print(f"total renewals now: {sum(len(v) for v in data.values()):,}")
    print(collections.Counter(r["catalog_year"] for r in added).most_common(5))


if __name__ == "__main__":
    main(*sys.argv[1:3])
