"""Merge transcriptions of page images by a vision model (one CSV per page),
checking each field against the other readings already collected.

    python merge_vision_reads.py <repo> <year> <source prefix> <csv dir> <reader name> <reader specs as in vote_readers.py> [--seqoff=N]

A field from the vision reading is used if it agrees with at least one other
reading of that entry, or, where the dataset has no value, if it passes the
structural checks (© date 26-29 years before the catalog year, renewal date
where its neighbours in the numbering are). A row whose renewal number,
registration, © date and renewal date are each backed by the vision reading
plus one other reading is confirmed and its recheck dropped; other changed
rows are flagged low. Fields with '?' in them are ignored.
"""
import csv, re, sys, os, glob, bisect, collections, difflib
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import parse_entries as P
from vote_readers import load_reader, normnum, close


def main(argv):
    repo, year, prefix, vdir, vname = argv[:5]
    seqoff = 0; specs = []
    for a in argv[5:]:
        if a.startswith("--seqoff="): seqoff = int(a.split("=")[1])
        else: specs.append(a)
    D = Path(repo) / "data"; f = D / "renewals" / f"{year}.csv"
    rd = csv.DictReader(open(f, encoding="utf-8")); cols = rd.fieldnames; rows = list(rd)
    have = {}
    for g in glob.glob(str(D / "renewals" / "*.csv")):
        for r in csv.DictReader(open(g, encoding="utf-8")):
            if re.fullmatch(r"R\d{1,6}", r["renewal_key"]): have[int(r["renewal_key"][1:])] = r["renewal_date"]
    ks = sorted(have); m12 = lambda x: int(x[:4]) * 12 + int(x[5:7])
    def fits(n, iso):
        i = bisect.bisect_left(ks, n)
        nb = [have[ks[j]] for j in range(max(0, i - 5), min(len(ks), i + 5)) if ks[j] != n and len(have[ks[j]]) == 10]
        return bool(iso) and (not nb or min(abs(m12(iso) - m12(x)) for x in nb) <= 1)
    first = min(int(r["printed_page"]) for r in rows if r["source"].startswith(prefix))
    readers = {}
    for s in specs:
        name, rest = s.split("=", 1); kind, path = rest.split(":", 1)
        readers[name] = load_reader(kind, path, 2608 if kind != "seqdir" else 0, seqoff, year, "music")
    def iso(d):
        return P.iso(re.sub(r"\s", "", d or "")) if "?" not in (d or "") else ""
    st = collections.Counter(); confirmed = set(); touched = set()
    by_page = collections.defaultdict(list)
    for r in rows:
        if r["source"].startswith(prefix): by_page[r["printed_page"]].append(r)
    for cf in sorted(glob.glob(os.path.join(vdir, "*.csv"))):
        page = os.path.basename(cf)[:-4]
        for v in csv.DictReader(open(cf, encoding="utf-8")):
            vk = normnum(v["renewal_number"]) if "?" not in v["renewal_number"] else ""
            vreg = normnum(v["registration"]) if "?" not in v["registration"] else ""
            vcd, vrd = iso(v["copyright_date"]), iso(v["renewal_date"])
            o = next((r for r in by_page[page] if r["renewal_key"] == vk), None)
            if o is None and vreg:
                c = [r for r in by_page[page] if r["reg_key"] and close(r["reg_key"], vreg)]
                o = c[0] if len(c) == 1 else None
            if o is None and v["title"]:
                c = [r for r in by_page[page] if difflib.SequenceMatcher(None, r["title"][:25].upper(), v["title"][:25].upper()).ratio() >= 0.8]
                o = c[0] if len(c) == 1 else None
            if o is None:
                st["no matching row"] += 1; continue
            # other readings of this entry
            others = collections.defaultdict(set)
            for name, pages in readers.items():
                for r in pages.get(int(page), []):
                    if normnum(r["r"]) in (o["renewal_key"], vk) or (r.get("reg") and vreg and close(normnum(r["reg"]), vreg)):
                        others["r"].add(normnum(r["r"])); others["reg"].add(normnum(r.get("reg") or ""))
                        others["cd"].add(P.iso(r.get("copyright_date") or "")); others["rd"].add(P.iso(r.get("renewal_date") or ""))
            others["reg"].add(o["reg_key"]); others["cd"].add(o["reg_date"]); others["rd"].add(o["renewal_date"]); others["r"].add(o["renewal_key"])
            backed = {}; changes = []
            for fld, col, val, ok in (("reg", "reg_key", vreg, bool(vreg)),
                                      ("cd", "reg_date", vcd, bool(vcd) and 26 <= int(year) - int(vcd[:4]) <= 29),
                                      ("rd", "renewal_date", vrd, bool(vrd) and fits(int(o["renewal_key"][1:]), vrd))):
                if not val:
                    backed[fld] = False; continue
                agree = val in others[fld]
                if agree or (not o[col] and ok):
                    if o[col] != val:
                        changes.append(f"{col} {o[col] or '-'}"); o[col] = val
                    backed[fld] = agree
                else:
                    backed[fld] = False; st[f"{fld}: vision reading not used"] += 1
            if vk and vk != o["renewal_key"]:
                st["vision reads a different renewal number"] += 1
            if v["title"] and (not o["title"] or "LightOn" not in o["notes"]):
                o["title"] = v["title"].strip(); o["statement"] = v["credits"].strip()
            if v["claimant"] and "?" not in v["claimant"]:
                o["claimant_text"] = v["claimant"].strip()
                cl = P.claimants(o["claimant_text"])
                if cl:
                    o["claimants"] = "; ".join(x for x, c, w in cl); o["claimant_codes"] = "; ".join(c + (f" of {w}" if w else "") for x, c, w in cl)
            o["class_1909"] = o["reg_key"][:1]; o["reg_year"] = o["reg_date"][:4]; o["renewal_year"] = o["renewal_date"][:4]
            ok_all = bool(o["reg_key"] and o["reg_date"] and o["renewal_date"] and o["claimants"])
            o["parse"] = "full" if ok_all else "partial"
            note = f"read by {vname} from the page image"
            if changes:
                note += f" (changed {', '.join(changes)})"
            if ok_all and vk == o["renewal_key"] and all(backed.values()):
                note += "; numbers and dates agree with another reading"; confirmed.add(o["renewal_key"]); st["confirmed"] += 1
            else:
                st["updated, not confirmed"] += 1
            o["notes"] += "; " + note; touched.add(o["renewal_key"])
    with open(f, "w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, cols); w.writeheader(); w.writerows(rows)
    rc = list(csv.DictReader(open(D / "rechecks.csv", encoding="utf-8"))); n0 = len(rc)
    rc = [r for r in rc if not (r["renewal_key"] in confirmed and r["reason"].startswith("from HathiTrust"))]
    for r in rc:
        if r["renewal_key"] in touched and r["reason"].startswith("from HathiTrust") and r["priority"] == "medium":
            o = next(x for x in rows if x["renewal_key"] == r["renewal_key"])
            if o["parse"] == "full":
                r["priority"], r["detail"] = "low", f"read by {vname}; not every number matched by another reading"
    with open(D / "rechecks.csv", "w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, list(rc[0].keys())); w.writeheader(); w.writerows(rc)
    print(dict(st), f"rechecks {n0} -> {len(rc)}")


if __name__ == "__main__":
    main(sys.argv[1:])
