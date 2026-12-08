"""Merge a Project Gutenberg transcription of a renewal section into data/.

    python merge_gutenberg.py <repo> <class> <ebook>=<file> [<ebook>=<file> ...]
    e.g.  merge_gutenberg.py . art 54152=54152-0.txt 54299=54299-0.txt 70611=70611-0.txt

Gutenberg's texts were proofread by Distributed Proofreaders, so where a
renewal is in both, the Gutenberg reading is used for the registration number,
dates, title, credits and claimants, unless its value fails a sanity check
(renewal date outside the catalog year +-1, copyright date not 24-32 years
before renewal) and ours passes. Our differing values are kept in `notes`,
and those renewals are listed in rechecks.csv as "OCR and Gutenberg differ".
Rechecks for renewals now confirmed by Gutenberg are dropped. Renewals only in
Gutenberg are added with source "Project Gutenberg ebook N".
"""
import csv, re, sys, glob, collections
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
from parse_entries import iso, reg_key, split_desc, CODES
from gutenberg_renewals import parse_file
from merge_stanford import persons, num

CLASS_1909 = {"A": "books", "B": "periodicals", "C": "lectures", "D": "drama", "E": "music", "F": "maps", "G": "art",
              "H": "art", "I": "art", "J": "art", "K": "prints", "L": "film", "M": "film", "N": "sound_recordings"}


def ok_rdate(d, cat):
    return bool(d) and abs(int(d[:4]) - int(cat)) <= 1


def ok_cdate(c, r):
    return bool(c) and (not r or 24 <= int(r[:4]) - int(c[:4]) <= 32)


def main(repo, cls, *files):
    D = Path(repo) / "data"
    data, cols = {}, None
    for f in sorted(glob.glob(str(D / "renewals" / "*.csv"))):
        with open(f, encoding="utf-8", newline="") as fh:
            r = csv.DictReader(fh); cols = r.fieldnames; data[Path(f).stem] = list(r)
    ours = {row["renewal_key"]: row for rows in data.values() for row in rows}

    grows = []
    for spec in files:
        eb, path = spec.split("=", 1)
        grows += parse_file(path, eb, cls)
    seen, stats, differ, confirmed, added, new_claim = set(), collections.Counter(), [], set(), [], []
    for g in grows:
        k = g["r"]
        if g["parse"] in ("cross-reference", "see also") or k in seen or not re.fullmatch(r"R\d{1,6}", k):
            if not re.fullmatch(r"R\d{1,6}", k or ""):
                stats["bad renewal number in Gutenberg"] += 1
            continue
        seen.add(k)
        cat = g["catalog_year"]
        greg = reg_key(g["reg"]) if g.get("reg") else ""
        gr, gc = iso(g.get("renewal_date", "")) or "", iso(g.get("copyright_date", "")) or ""
        title, statement, xr = split_desc(g.get("description", ""), cls)
        cl = [(re.sub(r"^[-–\d.,;\s]+(?=[A-Za-z])", "", n), c, w) for n, c, w in (g.get("claimants") or [])]
        src = f"Project Gutenberg ebook {g['ebook']}"
        o = ours.get(k)
        if o is not None and o["catalog_volume"] not in (cls,) and o["class"] not in (cls,):
            # same renewal number in another section: one of the two numbers is misread
            stats["number also used in another section"] += 1
            o["notes"] = "; ".join(x for x in (o["notes"], f"{src} lists {k} for {greg} {title[:50]}") if x)
            differ.append((o, f"renewal number also in {src}: {greg} {title[:50]}"))
            continue
        if o is None:
            row = {c: "" for c in cols}
            c19 = greg[:1] if greg else ""
            row.update({"renewal_key": k, "class_1909": c19, "class": CLASS_1909.get(c19, cls),
                        "catalog_volume": cls, "catalog_year": cat, "catalog_half": g["catalog_half"],
                        "source": src, "link": f"https://www.gutenberg.org/ebooks/{g['ebook']}",
                        "notes": "from the Project Gutenberg transcription"})
            o = row; added.append(row); stats["added"] += 1
        else:
            stats["matched"] += 1
        notes, diffs = [], []
        # registration number
        if greg and o["reg_key"] and greg != o["reg_key"]:
            diffs.append(f"reg. {o['reg_key']}")
        if greg:
            o["reg_key"] = greg; o["class_1909"] = greg[:1]
        # renewal date
        if gr and o["renewal_date"] != gr:
            if ok_rdate(gr, cat) or not ok_rdate(o["renewal_date"], cat):
                if o["renewal_date"]:
                    diffs.append(f"renewal date {o['renewal_date']}")
                o["renewal_date"] = gr
            else:
                notes.append(f"Gutenberg renewal date {gr} not used")
        # copyright date
        if gc and o["reg_date"] != gc:
            if ok_cdate(gc, o["renewal_date"]) or not ok_cdate(o["reg_date"], o["renewal_date"]):
                if o["reg_date"]:
                    diffs.append(f"© date {o['reg_date']}")
                o["reg_date"] = gc
            else:
                notes.append(f"Gutenberg © date {gc} not used")
        o["renewal_year"] = o["renewal_date"][:4]; o["reg_year"] = o["reg_date"][:4]
        if title:
            o["title"] = title
        if statement:
            o["statement"] = statement
        if g.get("heading_g"):
            o["heading"] = g["heading_g"]
        if cl:
            o["claimants"] = "; ".join(n for n, c, w in cl)
            o["claimant_codes"] = "; ".join(c + (f" of {w}" if w else "") for n, c, w in cl)
            o["claimant_text"] = re.sub(r"^[-–\d.,;\s]+(?=[A-Za-z])", "", g.get("claimant_text", ""))
            for n, c, w in cl:
                for p in persons(n):
                    new_claim.append([k, cat, p, n, c, CODES.get(c, ""), w])
        o["parse"] = g["parse"] if g["parse"] in ("full", "partial") else o["parse"]
        if g.get("note_g"):
            notes.append(g["note_g"])
        if o.get("source", "").startswith("Project Gutenberg"):
            pass
        else:
            notes.insert(0, f"title, numbers, dates and claimants from {src}")
            if diffs:
                notes.append("OCR read " + ", ".join(diffs))
        o["notes"] = "; ".join(x for x in [o["notes"]] + notes if x) if o not in added else "; ".join(
            x for x in [o["notes"]] + notes if x)
        dc = []
        if o["renewal_date"] and o["reg_date"] and not (25 <= int(o["renewal_date"][:4]) - int(o["reg_date"][:4]) <= 30):
            dc.append(f"renewed {int(o['renewal_date'][:4]) - int(o['reg_date'][:4])} years after ©")
        o["date_check"] = "; ".join(dc)
        if diffs:
            differ.append((o, "OCR read " + ", ".join(diffs)))
            stats["differ"] += 1
        confirmed.add(k)

    for row in added:
        data.setdefault(row["catalog_year"], []).append(row)
    for y, rows in data.items():
        rows.sort(key=lambda r: num(r["renewal_key"]))
        with open(D / "renewals" / f"{y}.csv", "w", encoding="utf-8", newline="") as fh:
            w = csv.DictWriter(fh, cols); w.writeheader(); w.writerows(rows)

    # claimants: replace rows for the renewals Gutenberg supplied claimants for
    redo = {c[0] for c in new_claim}
    cl_rows = [r for r in csv.reader(open(D / "claimants.csv", encoding="utf-8"))]
    head, body = cl_rows[0], [r for r in cl_rows[1:] if r and r[0] not in redo]
    with open(D / "claimants.csv", "w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh); w.writerow(head); w.writerows(body); w.writerows(new_claim)

    rc = list(csv.DictReader(open(D / "rechecks.csv", encoding="utf-8")))
    rcols = list(rc[0].keys())
    before = len(rc)
    rc = [r for r in rc if r["renewal_key"] not in confirmed]
    dropped = before - len(rc)
    for o, det in differ:
        rc.append({"priority": "low", "renewal_key": o["renewal_key"], "catalog_year": o["catalog_year"],
                   "catalog_half": o["catalog_half"], "class": o["class"], "source": o["source"],
                   "printed_page": o["printed_page"], "link": o["link"], "reason": "OCR and Gutenberg differ",
                   "detail": det + " (Gutenberg reading used)" if "also in" not in det else det})
    pr = {"high": 0, "medium": 1, "low": 2}
    rc.sort(key=lambda r: pr.get(r["priority"], 3))
    with open(D / "rechecks.csv", "w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, rcols); w.writeheader(); w.writerows(rc)
    print(dict(stats))
    print(f"rechecks dropped (confirmed by Gutenberg): {dropped}; added: {len(differ)}; total {len(rc):,}")
    print(f"total renewals: {sum(len(v) for v in data.values()):,}")


if __name__ == "__main__":
    main(*sys.argv[1:])
