import sys, pickle, csv, re, collections, zipfile
sys.path.insert(0, "/home/claude/r4"); sys.path.insert(0, "/home/claude")
from parse_entries import split_desc, iso, reg_key, CODES, tidy
best = pickle.load(open("/tmp/best.pkl", "rb"))
CLASS_1909 = {"A": "books", "B": "periodicals", "C": "lectures", "D": "drama", "E": "music", "F": "maps", "G": "art",
              "H": "art", "I": "art", "J": "art", "K": "prints", "L": "film", "M": "film", "N": "sound_recordings"}
VOL = {"14B_music": "music", "14A_nonmusic": "nonmusic (1947-50 combined volume)", "performing_arts": "drama",
       "visual_arts": "art", "serials": "periodicals"}
SPLIT = re.compile(r"\s*(?:,\s(?!(?:Inc|Ltd|Co|Corp|Jr|Sr|S\.A|GmbH|G\.m\.b\.H|Limited|LLC|Esq|et al|a\s|an\s|the\s|as\s|division|successor|subsidiary)\b)|\s&\s|\sand\s)")


def persons(name):
    if re.search(r"\b(?:Inc|Ltd|Co|Corp|Company|Corporation|Publishing|Pictures|Music|Press|Society|Trust|Productions)\b", name):
        return [name]
    parts = [tidy(p) for p in SPLIT.split(name) if tidy(p)]
    return parts if all(len(p.split()) >= 2 for p in parts) else [name]


cols = ["renewal_key", "renewal_date", "renewal_year", "reg_key", "reg_date", "reg_year", "label_no", "class_1909", "class",
        "catalog_volume", "title", "heading", "statement", "claimants", "claimant_codes", "claimant_text", "cross_refs",
        "catalog_year", "catalog_half", "source", "printed_page", "link", "entry_id", "parse", "date_check", "notes"]
names_rows = []
rows = []
for k in sorted(best, key=lambda x: (x.startswith("RR"), int(re.sub(r"\D", "", x) or 0))):
    r = best[k]; e = r["e"]
    t, rest, xr = split_desc(r["description"], e["class"])
    rg = reg_key(r["reg"]) if r["reg"] else ""
    c19 = ("K" if r["label"] else "") or (rg[:1] if rg else "")
    cat = int(e["year"])
    dc = []
    if r["renewal_date"] and abs(1900 + int(r["renewal_date"][-2:]) - cat) > 1:
        dc.append("renewal date outside the catalog year")
    if r["copyright_date"] and r["renewal_date"] and not 26 <= int(r["renewal_date"][-2:]) - int(r["copyright_date"][-2:]) <= 29:
        dc.append("copyright date not ~28 years before renewal")
    cl = r["claimants"]
    row = {"renewal_key": k, "renewal_date": iso(r["renewal_date"]), "renewal_year": iso(r["renewal_date"])[:4],
           "reg_key": rg, "reg_date": iso(r["copyright_date"]), "reg_year": iso(r["copyright_date"])[:4],
           "label_no": r["label"], "class_1909": c19, "class": CLASS_1909.get(c19, VOL.get(e["class"], e["class"])),
           "catalog_volume": VOL.get(e["class"], e["class"]), "title": t, "heading": r["heading"], "statement": rest,
           "claimants": "; ".join(n for n, c, o in cl), "claimant_codes": "; ".join(c + (f" of {o}" if o else "") for n, c, o in cl),
           "claimant_text": r["claimant_text"], "cross_refs": xr, "catalog_year": e["year"], "catalog_half": e["half"],
           "source": e["source"], "printed_page": e["printed_page"], "link": e["link"], "entry_id": e["entry_id"],
           "parse": r["parse"], "date_check": "; ".join(dc), "notes": "; ".join(r.get("notes", []))}
    rows.append(row)
    for n, c, o in cl:
        for p in persons(n):
            names_rows.append({"renewal_key": k, "name": p, "as_printed": n, "code": c, "basis": CODES.get(c, ""), "of": o})
D = "/home/claude/"
with open(D + "cce_renewals_parsed.csv", "w", encoding="utf-8-sig", newline="") as f:
    w = csv.DictWriter(f, cols); w.writeheader(); w.writerows(rows)
with open(D + "cce_renewal_claimants.csv", "w", encoding="utf-8-sig", newline="") as f:
    w = csv.DictWriter(f, ["renewal_key", "name", "as_printed", "code", "basis", "of"]); w.writeheader(); w.writerows(names_rows)
# combined with the Copyright Office's 1978- renewals
com = ["dataset", "renewal_key", "renewal_date", "renewal_year", "reg_key", "reg_date", "reg_year", "class_1909", "class",
       "title", "claimants", "authors_or_statement", "link_or_record"]
n_co = 0
with open(D + "renewals_1947_present.csv", "w", encoding="utf-8-sig", newline="") as f:
    w = csv.DictWriter(f, com); w.writeheader()
    for r in rows:
        w.writerow({"dataset": "CCE 1947-77", "renewal_key": r["renewal_key"], "renewal_date": r["renewal_date"],
                    "renewal_year": r["renewal_year"], "reg_key": r["reg_key"], "reg_date": r["reg_date"], "reg_year": r["reg_year"],
                    "class_1909": r["class_1909"], "class": r["class"],
                    "title": " — ".join(x for x in (r["heading"], r["title"]) if x),
                    "claimants": r["claimants"], "authors_or_statement": r["statement"], "link_or_record": r["link"]})
    for r in csv.DictReader(open("/tmp/co/co_renewals.csv", encoding="utf-8")):
        n_co += 1
        w.writerow({"dataset": "Copyright Office 1978-", "renewal_key": r["renewal_key"], "renewal_date": r["renewal_date"],
                    "renewal_year": r["renewal_year"], "reg_key": r["reg_key"], "reg_date": r["reg_date"], "reg_year": r["reg_year"],
                    "class_1909": r["class_1909"], "class": r["class"], "title": r["title"],
                    "claimants": "; ".join(x for x in (r["claimants"], r["names_no_role"]) if x),
                    "authors_or_statement": r["authors"], "link_or_record": r["control_no"]})
print("CCE rows", len(rows), "claimant names", len(names_rows), "CO rows", n_co)
print(collections.Counter(r["parse"] for r in rows))
print(collections.Counter(r["class"] for r in rows).most_common())
print("date checks", collections.Counter(r["date_check"] for r in rows if r["date_check"]).most_common(3))
