"""Convert the parsed Copyright Office renewal records (1978 on) into this
repository's layout.

    python tools/co_to_repo.py <folder with co_renewals_full.csv, co_renewal_claimants.csv, co_renewal_problems.csv>

Writes data/co_renewals/<renewal year>.csv, in the same columns as
data/renewals/*.csv plus co_control_no (the record's number in the Office's
system), and data/co_claimants/<decade>.csv in the layout of data/claimants.csv.
Records the parse flagged go into data/rechecks.csv.

Source: the U.S. Copyright Office's bulk data (registration records, MARC and
tabular exports of January 2026), joined on the renewal number by
tools/cce_co_merge_tabular.py and parsed with tools/cce_co_renewals.py.
"""
import csv, sys, re, os, glob, collections
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
D = ROOT / "data"
COLS = ["renewal_key", "renewal_date", "renewal_year", "reg_key", "reg_date", "reg_year", "label_no", "class_1909", "class",
        "catalog_volume", "title", "heading", "statement", "claimants", "claimant_codes", "claimant_text", "cross_refs",
        "catalog_year", "catalog_half", "source", "printed_page", "link", "entry_id", "parse", "date_check", "notes",
        "link_scope", "transcription_link", "co_control_no"]
SOURCE = "U.S. Copyright Office bulk data"
BASIS = {"A": "author", "W": "widow(er)", "Wr": "widow(er)", "C": "child", "E": "executor", "NK": "next of kin",
         "PWH": "proprietor of a work made for hire", "PCW": "proprietor of a composite work",
         "PPW": "proprietor of a posthumous work", "PCB": "proprietor of a work copyrighted by a corporate body"}


def tidy(t):
    return re.sub(r"\s*[/:;,]\s*$", "", (t or "").strip())


def main(src):
    csv.field_size_limit(10**9)
    cl = collections.defaultdict(list)
    for r in csv.DictReader(open(f"{src}/co_renewal_claimants.csv", encoding="utf-8")):
        cl[r["renewal_key"]].append(r)
    problems = collections.defaultdict(list)
    for r in csv.DictReader(open(f"{src}/co_renewal_problems.csv", encoding="utf-8")):
        problems[r["renewal_key"]].append(r["problem"])
    out = collections.defaultdict(list); claim_rows = []; seen = set(); st = collections.Counter()
    for r in csv.DictReader(open(f"{src}/co_renewals_full.csv", encoding="utf-8")):
        k = r["renewal_key"]
        if not k or k in seen:
            st["duplicate or blank renewal number"] += 1; continue
        seen.add(k)
        names = cl.get(k, [])
        codes = [c["code"] for c in names]
        notes = []
        for f, label in (("variant_title", "variant title"), ("new_matter", "new matter"), ("transfer", "transfer"),
                         ("notes", "note"), ("series", "series"), ("contents", "contents")):
            if r.get(f):
                notes.append(f"{label}: {r[f]}")
        notes.append("from the U.S. Copyright Office's bulk data (January 2026 export)")
        y = r["renewal_year"] if re.fullmatch(r"\d{4}", r["renewal_year"] or "") else "undated"
        title = tidy(r["title_best"] or r["title"] or r["tab_title"])
        row = {c: "" for c in COLS}
        row.update({
            "renewal_key": k, "renewal_date": r["renewal_date"], "renewal_year": r["renewal_year"],
            "reg_key": r["reg_key"], "reg_date": r["reg_date"], "reg_year": r["reg_year"],
            "class_1909": r["class_1909"], "class": r["class"] or "unknown", "catalog_volume": "Copyright Office records",
            "title": title, "statement": r["statement"] or r["authors"] or r["tab_authors"],
            "claimants": "; ".join(c["name"] for c in names), "claimant_codes": "; ".join(codes) if any(codes) else "",
            "claimant_text": r["tab_claimants"] or r["claimants"] or r["claimant_statement"],
            "catalog_year": r["renewal_year"], "source": SOURCE, "parse": "full", "notes": "; ".join(notes),
            "link_scope": "record", "co_control_no": r["control_no"],
        })
        out[y].append(row)
        for c in names:
            code = c["code"]
            base = code.split(" of ")[0].split(" ")[0] if code else ""
            of = code.split(" of ", 1)[1] if " of " in code else ""
            claim_rows.append([k, r["renewal_year"], c["name"], c["as_printed"], code, BASIS.get(base, ""), of])
        st["records"] += 1
    od = D / "co_renewals"
    od.mkdir(exist_ok=True)
    for f in glob.glob(str(od / "*.csv")):
        os.remove(f)
    for y, rows in out.items():
        rows.sort(key=lambda r: int(re.sub(r"\D", "", r["renewal_key"]) or 0))
        with open(od / f"{y}.csv", "w", encoding="utf-8", newline="") as fh:
            w = csv.DictWriter(fh, COLS); w.writeheader(); w.writerows(rows)
    # claimants, one file per decade (GitHub refuses files over 100 MB)
    cd = D / "co_claimants"
    cd.mkdir(exist_ok=True)
    for f in glob.glob(str(cd / "*.csv")):
        os.remove(f)
    byd = collections.defaultdict(list)
    for row in claim_rows:
        byd[row[1][:3] + "0s" if re.fullmatch(r"\d{4}", row[1] or "") else "undated"].append(row)
    for dec, rows in byd.items():
        with open(cd / f"{dec}.csv", "w", encoding="utf-8", newline="") as fh:
            w = csv.writer(fh); w.writerow(["renewal_key", "catalog_year", "name", "as_printed", "code", "basis", "of"]); w.writerows(rows)
    # problems into rechecks (replacing any earlier ones from this source)
    rd = csv.DictReader(open(D / "rechecks.csv", encoding="utf-8")); rf = rd.fieldnames
    rc = [r for r in rd if r.get("source") != SOURCE]
    for k, ps in problems.items():
        if k in seen:
            rc.append({"priority": "low", "renewal_key": k, "catalog_year": "", "catalog_half": "", "class": "", "source": SOURCE,
                       "printed_page": "", "link": "", "reason": "problem in the Copyright Office record", "detail": "; ".join(ps)})
    with open(D / "rechecks.csv", "w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, rf); w.writeheader(); w.writerows(rc)
    print(dict(st), {y: len(v) for y, v in sorted(out.items())} if len(out) < 5 else f"{len(out)} year files")


if __name__ == "__main__":
    main(sys.argv[1])
