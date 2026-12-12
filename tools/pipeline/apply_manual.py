"""Apply renewals read by eye from page images, and strip the catalog's footer text.

    python apply_manual.py <repo> data/pages_read_by_eye.csv

A row read from the page replaces whatever the dataset had for that renewal
number (the earlier value is kept in notes); renewal numbers not yet present
are added. Rechecks for these renewals are dropped. Also removes the scanned
volumes' footer ("These entries alone may not reflect the complete Copyright
Office record ...") from titles, headings, statements and claimants.
"""
import csv, glob, re, sys, collections
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
from parse_entries import claimants, CODES
from merge_stanford import persons, num

HALF = {"1951": "JanJun", "1969": "Year", "1970": "Year", "1974": "JulDec", "1975": "JanJun"}
CLS = {"B": "periodicals", "E": "music"}
FOOT = re.compile(r"\s*These entries alone may not reflect.*?(?:may exist\.?|$)|\s*Contact the U\.?\s?S\.? Copyright Office for information about any additional records that may exist\.?", re.I | re.S)


def main(repo, manual):
    D = Path(repo) / "data"
    data, cols = {}, None
    for f in sorted(glob.glob(str(D / "renewals" / "*.csv"))):
        rd = csv.DictReader(open(f, encoding="utf-8")); cols = rd.fieldnames; data[Path(f).stem] = list(rd)
    ours = {r["renewal_key"]: r for v in data.values() for r in v}
    stripped = 0
    for r in ours.values():
        for f in ("title", "heading", "statement", "claimant_text", "claimants"):
            if "entries alone" in r[f] or "Copyright Office for information" in r[f]:
                r[f] = FOOT.sub("", r[f]).strip(" ;,"); stripped += 1
    man = list(csv.DictReader(open(manual, encoding="utf-8")))
    # page metadata from rows already on (or next to) each page
    meta = {}
    for m in man:
        key = (m["catalog_year"], m["printed_page"])
        if key in meta:
            continue
        cand = [r for r in data[m["catalog_year"]] if r["catalog_half"] == HALF[m["catalog_year"]]
                and r["printed_page"].isdigit() and abs(int(r["printed_page"]) - int(m["printed_page"])) <= 2
                and CLS[m["reg_key"][0]] in (r["class"], r["catalog_volume"]) and r["source"][:4].isdigit()]
        cand.sort(key=lambda r: abs(int(r["printed_page"]) - int(m["printed_page"])))
        base = cand[0]
        delta = int(m["printed_page"]) - int(base["printed_page"])
        link = re.sub(r"/page/n(\d+)", lambda k: f"/page/n{int(k.group(1)) + delta}", base["link"])
        meta[key] = (base["source"], link, base["catalog_volume"])
    st = collections.Counter(); new_claim = []
    for m in man:
        k = m["renewal_key"]; src, link, vol = meta[(m["catalog_year"], m["printed_page"])]
        cl = claimants(m["claimant_text"]) if m["claimant_text"] else []
        o = ours.get(k)
        if o is None:
            o = {c: "" for c in cols}; o["renewal_key"] = k; data[m["catalog_year"]].append(o); ours[k] = o
            prev = ""; st["added"] += 1
        else:
            prev = f"{o['reg_key'] or '-'} {o['reg_date']} {o['title'][:40]}".strip()
            st["replaced" if (o["reg_key"], o["reg_date"]) != (m["reg_key"], m["reg_date"]) else "confirmed"] += 1
        o.update({"renewal_date": m["renewal_date"], "renewal_year": m["renewal_date"][:4], "reg_key": m["reg_key"],
                  "reg_date": m["reg_date"], "reg_year": m["reg_date"][:4], "class_1909": m["reg_key"][0],
                  "class": CLS[m["reg_key"][0]], "catalog_volume": vol, "title": m["title"], "heading": m["heading"],
                  "statement": m["statement"], "claimant_text": m["claimant_text"],
                  "claimants": "; ".join(n for n, c, w in cl),
                  "claimant_codes": "; ".join(c + (f" of {w}" if w else "") for n, c, w in cl),
                  "catalog_year": m["catalog_year"], "catalog_half": HALF[m["catalog_year"]], "source": src,
                  "printed_page": m["printed_page"], "link": link, "parse": "full", "date_check": "",
                  "notes": "; ".join(x for x in ("read by eye from the page image",
                                                  m["note"], f"earlier reading: {prev}" if prev else "") if x)})
        for n, c, w in cl:
            for p in persons(n):
                new_claim.append([k, m["catalog_year"], p, n, c, CODES.get(c, ""), w])
    for y, rows in data.items():
        rows.sort(key=lambda r: num(r["renewal_key"]))
        with open(D / "renewals" / f"{y}.csv", "w", encoding="utf-8", newline="") as fh:
            w = csv.DictWriter(fh, cols); w.writeheader(); w.writerows(rows)
    keys = {m["renewal_key"] for m in man}
    cl_rows = list(csv.reader(open(D / "claimants.csv", encoding="utf-8")))
    with open(D / "claimants.csv", "w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh); w.writerow(cl_rows[0]); w.writerows(r for r in cl_rows[1:] if r and r[0] not in keys); w.writerows(new_claim)
    rc = list(csv.DictReader(open(D / "rechecks.csv", encoding="utf-8")))
    n0 = len(rc); rc = [r for r in rc if r["renewal_key"] not in keys]
    with open(D / "rechecks.csv", "w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, list(rc[0].keys())); w.writeheader(); w.writerows(rc)
    pr = list(csv.DictReader(open(D / "pages_to_review.csv", encoding="utf-8")))
    done = {(m["catalog_year"], m["printed_page"]) for m in man}
    pr = [r for r in pr if (r["catalog_year"], r["printed_page"]) not in done]
    with open(D / "pages_to_review.csv", "w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, list(pr[0].keys())); w.writeheader(); w.writerows(pr)
    print(dict(st), f"footer text stripped from {stripped} fields; rechecks dropped {n0 - len(rc)};",
          f"pages left to review {len(pr)}; total {sum(len(v) for v in data.values()):,}")


if __name__ == "__main__":
    main(*sys.argv[1:3])
