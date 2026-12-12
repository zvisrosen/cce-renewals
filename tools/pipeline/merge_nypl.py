"""Merge NYPL's cce-renewals data (Part 1 of the Catalog, 1950-77) into data/.

    python merge_nypl.py <repo> <nypl-checkout>/data

NYPL parsed Project Gutenberg's transcriptions of the book volumes (Part 1,
which also lists renewals of contributions to periodicals, class B) into one
row per renewal/registration pair, unrolling ranges and keeping interim (AI)
and foreign (AF) registrations as separate rows. Here:

* Renewals not yet in the dataset are added (mostly B contributions), with
  source "NYPL cce-renewals".
* Book renewals from Stanford's file take NYPL's registration number and dates
  where the two differ (NYPL unrolls ranges and pairs numbers with their own
  dates); Stanford's value is kept in notes.
* Renewals transcribed here by OCR (the 1950 combined volume, and B
  contributions also listed in the periodicals sections) are compared: where
  NYPL agrees with our reading, Stanford disagreements are cleared; where NYPL
  differs, the proofread value is used if it passes the date checks and ours
  is kept in notes.
* A renewal number whose registration class differs from ours (e.g. an E
  music registration here, an A book there) is a misread number in one source;
  both are kept and the collision is listed.
* Stanford rows flagged as having suspect renewal numbers are cleared if NYPL
  has the same number for the same registration.
Additional registrations of a renewal (an AI before its A) go in notes.
"""
import csv, re, sys, glob, collections
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
from parse_entries import reg_key, CODES
from merge_stanford import persons, num
from merge_gutenberg import CLASS_1909, ok_rdate, ok_cdate

csv.field_size_limit(10**9)
SRC = "NYPL cce-renewals"
LINK = "https://github.com/NYPL/cce-renewals"


def rk(s):
    m = re.match(r"\s*([A-Z]+)\s*0*(\d+)$", s or "")
    return f"{m.group(1)}{int(m.group(2))}" if m else ""


def nreg(s):
    s = re.sub(r"[\s-]", "", s or "").upper()
    return reg_key(s) if re.match(r"[A-Z]+\d", s) else ""


def claims(s):
    out = []
    for part in (s or "").split("||"):
        bits = part.split("|")
        code = bits[-1].strip() if len(bits) > 1 else ""
        names = [b.strip() for b in bits[:-1]] if len(bits) > 1 else [bits[0].strip()]
        names = [n for n in names if n]
        if not names and out and code:            # "A|B|||A": the code belongs to the names before
            out = [(n, code if not c else c) for n, c in out]; continue
        for n in names:
            out.append((n, code))
    return [(n, c) for n, c in out if n]


def main(repo, nydir):
    D = Path(repo) / "data"
    data, cols = {}, None
    for f in sorted(glob.glob(str(D / "renewals" / "*.csv"))):
        with open(f, encoding="utf-8", newline="") as fh:
            r = csv.DictReader(fh); cols = r.fieldnames; data[Path(f).stem] = list(r)
    ours = {row["renewal_key"]: row for rows in data.values() for row in rows}

    ny = collections.OrderedDict()
    for f in sorted(glob.glob(str(Path(nydir) / "19[5-7]?-1*.tsv"))):
        for r in csv.DictReader(open(f, encoding="utf-8"), delimiter="\t"):
            k = rk(r["id"])
            if k:
                r["_file"] = Path(f).name
                ny.setdefault(k, []).append(r)

    st, add, rc_new, confirmed, unflag, new_claim = collections.Counter(), [], [], set(), set(), []
    perB = collections.Counter()
    for k, rows in ny.items():
        regs = []
        for r in rows:
            g = nreg(r["oreg"])
            if g and (g, r["odat"]) not in regs:
                regs.append((g, r["odat"]))
        if not regs:
            st["no registration"] += 1
            continue
        # primary: the regular registration, not an interim/foreign one
        prim = next(((g, d) for g, d in regs if not re.match(r"A[IF]|AD", g)), regs[-1])
        others = [f"{g} {d}" for g, d in regs if (g, d) != prim]
        r0 = rows[0]
        rd = r0["rdat"]
        cat = r0["_file"][:4]                      # the catalog year is the volume's, not the (sometimes misprinted) date's
        o = ours.get(k)
        if o is None:
            row = {c: "" for c in cols}
            c19 = prim[0][:1]
            cl = claims(r0["claimants"])
            row.update({"renewal_key": k, "renewal_date": rd, "renewal_year": rd[:4], "reg_key": prim[0],
                        "reg_date": prim[1], "reg_year": prim[1][:4], "class_1909": c19,
                        "class": CLASS_1909.get(c19, "books"), "catalog_volume": "books (Part 1)",
                        "title": re.sub(r"\s+", " ", r0["title"]).strip(), "statement": r0["author"].strip(),
                        "claimants": "; ".join(n for n, c in cl), "claimant_codes": "; ".join(c for n, c in cl),
                        "claimant_text": "; ".join(f"{n} ({c})" if c else n for n, c in cl),
                        "catalog_year": cat, "catalog_half": ("JanJun" if rd[5:7] <= "06" else "JulDec") if rd[:4] == cat else "",
                        "source": SRC, "printed_page": r0["page"], "link": LINK,
                        "parse": "full" if rd and prim[1] and cl else "partial",
                        "notes": "; ".join(x for x in [f"from NYPL's parse of the Project Gutenberg transcription "
                                                       f"(vol. {r0['volume']}, pt. {r0['part']}, no. {r0['number']})",
                                                       ("also registered " + ", ".join(others)) if others else ""] if x)})
            if rd and prim[1] and not (25 <= int(rd[:4]) - int(prim[1][:4]) <= 30):
                row["date_check"] = f"renewed {int(rd[:4]) - int(prim[1][:4])} years after ©"
            add.append(row); st["added"] += 1
            if c19 == "B":
                perB[cat] += 1
            for n, c in cl:
                for p in persons(n):
                    new_claim.append([k, cat, p, n, c, CODES.get(c.split(" ")[0], ""), ""])
            continue

        nyregs = {g for g, d in regs}
        if prim[0].startswith("LABEL") and o["label_no"] and prim[0] == "LABEL" + o["label_no"]:
            nyregs.add(o["reg_key"])                       # commercial label in the 1950 combined volume
        ny_cls = "labels" if prim[0].startswith("LABEL") else CLASS_1909.get(prim[0][:1], "books")
        compatible = (o["class"] == ny_cls or o["class"].startswith("nonmusic")
                      or (ny_cls == "labels" and o["class"] == "prints"))
        if o["reg_key"] not in nyregs and ((o["class_1909"] and o["class_1909"] != prim[0][:1]) or not compatible):
            st["number collision"] += 1
            rc_new.append((o, "collision", f"renewal number also in NYPL's Part 1 data for {prim[0]} "
                                            f"{re.sub(r'\s+', ' ', r0['title'])[:50]}"))
            continue
        stan = o["source"].startswith("Stanford")
        if o["reg_key"] in nyregs:
            st["agree " + ("Stanford" if stan else "OCR")] += 1
            confirmed.add(k)
            if "suspect" in o["notes"]:
                unflag.add(k)
                o["notes"] = re.sub(r";?\s*renewal number suspect:[^;]*", "", o["notes"]).strip("; ")
                o["parse"] = "full" if o["renewal_date"] and o["reg_date"] and o["claimants"] else o["parse"]
            o["notes"] = "; ".join(x for x in (o["notes"], "registration number confirmed by NYPL's data",
                                               ("also registered " + ", ".join(others)) if others else "") if x)
            if not o["renewal_date"] and rd:
                o["renewal_date"], o["renewal_year"] = rd, rd[:4]
            continue
        # differ
        st["differ " + ("Stanford" if stan else "OCR")] += 1
        old = f"{o['reg_key'] or '-'} {o['reg_date']}"
        use_rd = rd if rd and (ok_rdate(rd, o["catalog_year"]) or not ok_rdate(o["renewal_date"], o["catalog_year"])) else o["renewal_date"]
        if ok_cdate(prim[1], use_rd) or not ok_cdate(o["reg_date"], use_rd):
            o["reg_key"], o["reg_date"], o["reg_year"], o["class_1909"] = prim[0], prim[1], prim[1][:4], prim[0][:1]
            o["renewal_date"], o["renewal_year"] = use_rd, use_rd[:4]
            o["notes"] = "; ".join(x for x in (o["notes"], f"registration from NYPL's data; {'Stanford' if stan else 'OCR'} read {old}",
                                               ("also registered " + ", ".join(others)) if others else "") if x)
            confirmed.add(k)
            rc_new.append((o, "differ", f"{'Stanford' if stan else 'OCR'} {old}; NYPL {prim[0]} {prim[1]} (NYPL used)"))
        else:
            o["notes"] = "; ".join(x for x in (o["notes"], f"NYPL's data has {prim[0]} {prim[1]} (not used: date check)") if x)
            rc_new.append((o, "differ", f"NYPL {prim[0]} {prim[1]} not used (date check)"))

    for row in add:
        data.setdefault(row["catalog_year"], []).append(row)
    for y, rows in data.items():
        rows.sort(key=lambda r: num(r["renewal_key"]))
        with open(D / "renewals" / f"{y}.csv", "w", encoding="utf-8", newline="") as fh:
            w = csv.DictWriter(fh, cols); w.writeheader(); w.writerows(rows)
    with open(D / "claimants.csv", "a", encoding="utf-8", newline="") as fh:
        csv.writer(fh).writerows(new_claim)

    rc = list(csv.DictReader(open(D / "rechecks.csv", encoding="utf-8")))
    rcols = list(rc[0].keys()); before = len(rc)
    clear = {"differs from Stanford database", "Stanford record incomplete", "Stanford record suspect renewal number"}
    rc = [r for r in rc if not (r["renewal_key"] in confirmed and (r["reason"] in clear or r["reason"] == "incomplete"))]
    dropped = before - len(rc)
    for o, kind, det in rc_new:
        rc.append({"priority": "medium" if kind == "collision" else "low", "renewal_key": o["renewal_key"],
                   "catalog_year": o["catalog_year"], "catalog_half": o["catalog_half"], "class": o["class"],
                   "source": o["source"], "printed_page": o["printed_page"], "link": o["link"],
                   "reason": "renewal number also in NYPL data" if kind == "collision" else "differs from NYPL data",
                   "detail": det})
    for row in add:
        if row["parse"] != "full" or row["date_check"]:
            rc.append({"priority": "low", "renewal_key": row["renewal_key"], "catalog_year": row["catalog_year"],
                       "catalog_half": row["catalog_half"], "class": row["class"], "source": SRC,
                       "printed_page": row["printed_page"], "link": LINK,
                       "reason": "NYPL record " + ("incomplete" if row["parse"] != "full" else "date check"),
                       "detail": row["date_check"] or "missing field in NYPL's record"})
    pr = {"high": 0, "medium": 1, "low": 2}
    rc.sort(key=lambda r: pr.get(r["priority"], 3))
    with open(D / "rechecks.csv", "w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, rcols); w.writeheader(); w.writerows(rc)
    print(dict(st))
    print("added B contributions by year:", sorted(perB.items()))
    print(f"Stanford suspect flags cleared: {len(unflag)}; rechecks dropped {dropped}, added {len(rc_new)}; total {len(rc):,}")
    print(f"total renewals: {sum(len(v) for v in data.values()):,}")


if __name__ == "__main__":
    main(*sys.argv[1:3])
