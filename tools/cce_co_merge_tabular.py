"""Merge the Copyright Office's tabular renewal export into co_renewals.csv.

The Office publishes renewal records two ways. The MARC-style file
(renewal_YYYY_MM.csv: record_id, tag, subfield, value) has the original
registration number and date but titles for only about 2% of records. The
tabular file (one row per record, 188 columns) has the title and the claimants
with their basis of claim ("New York News, Inc. (PWH)") but not the original
registration. This script joins the two on the renewal number.

    python cce_co_merge_tabular.py co/co_renewals.csv renewal_tabular.csv --out co

Writes co_renewals_full.csv (co_renewals.csv plus tabular columns, prefixed
tab_) and co_renewal_claimants.csv (one row per claimant, with the code split
out), and reports records found in only one file.
"""
import argparse, csv, re, sys
from pathlib import Path

csv.field_size_limit(10**9)
CODE = re.compile(r"\s*\(([A-Za-z][A-Za-z .&,]{0,40})\)\s*$")


def rkey(raw):
    m = re.match(r"\s*([A-Z]+)0*(\d+)", raw or "")
    return f"{m.group(1)}{int(m.group(2))}" if m else ""


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("co_renewals", help="co_renewals.csv from cce_co_renewals.py")
    ap.add_argument("tabular", help="the Office's tabular renewal CSV")
    ap.add_argument("--out", default=".")
    a = ap.parse_args()
    out = Path(a.out); out.mkdir(parents=True, exist_ok=True)

    tab = {}
    with open(a.tabular, encoding="utf-8", errors="replace", newline="") as fh:
        for row in csv.DictReader(fh):
            k = rkey(row["reg_num"])
            authors = [row.get(f"author_{i}_name", "") for i in range(1, 11)]
            claim = [row.get(f"claimant_{i}_name", "") for i in range(1, 11)]
            tab[k] = {
                "tab_record_id": row["record_id"],
                "tab_title": row["title"].strip(),
                "tab_alternate_title": row.get("alternate_title", "").strip(),
                "tab_work_type": row.get("work_type", ""),
                "tab_authors": "; ".join(x for x in authors if x),
                "tab_claimants": "; ".join(x for x in claim if x),
                "tab_bibliographic_note": row.get("bibliographic_note", "").strip(),
                "tab_statement": row.get("statement_of_responsibility", "").strip(),
                "_claim": [(x, row.get(f"claimant_{i+1}_org_indiv", ""),
                            row.get(f"claimant_{i+1}_transfer_statement", "")) for i, x in enumerate(claim) if x],
            }
    print(f"Tabular records : {len(tab):,}")

    tcols = ["tab_record_id", "tab_title", "tab_alternate_title", "tab_work_type", "tab_authors",
             "tab_claimants", "tab_bibliographic_note", "tab_statement"]
    seen, both = set(), 0
    with open(a.co_renewals, encoding="utf-8", newline="") as fi, \
            open(out / "co_renewals_full.csv", "w", encoding="utf-8", newline="") as fo, \
            open(out / "co_renewal_claimants.csv", "w", encoding="utf-8", newline="") as fc:
        r = csv.DictReader(fi)
        w = csv.DictWriter(fo, r.fieldnames + ["title_best"] + tcols)
        w.writeheader()
        wc = csv.writer(fc)
        wc.writerow(["renewal_key", "name", "as_printed", "code", "kind", "transfer_statement"])
        for rec in r:
            t = tab.get(rec["renewal_key"])
            if t:
                both += 1
                seen.add(rec["renewal_key"])
                rec.update({c: t[c] for c in tcols})
                for name, kind, tr in t["_claim"]:
                    m = CODE.search(name)
                    wc.writerow([rec["renewal_key"], name[:m.start()].strip() if m else name.strip(),
                                 name, m.group(1).strip() if m else "", kind, tr])
            rec["title_best"] = (t["tab_title"] if t and t["tab_title"] else rec.get("title", ""))
            w.writerow(rec)
    only_tab = [k for k in tab if k not in seen]
    with open(out / "co_tabular_only.csv", "w", encoding="utf-8", newline="") as fh:
        ww = csv.writer(fh); ww.writerow(["renewal_key", "tab_record_id", "tab_title"])
        for k in only_tab:
            ww.writerow([k, tab[k]["tab_record_id"], tab[k]["tab_title"]])
    print(f"Matched         : {both:,}")
    print(f"Tabular only    : {len(only_tab):,} (co_tabular_only.csv)")


if __name__ == "__main__":
    main()
