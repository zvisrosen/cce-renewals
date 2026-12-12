"""Settle renewals from a degraded scan by voting across several OCR readings.

    python vote_readers.py <repo> <year> <source prefix> <first page> <reader>=<kind>:<path> ...
      kind  pdf     the PDF's own text layer, one PDF page per printed page (page 1 = cover)
            seqdir  directory of NNNNNNNN.txt named by scan sequence; with --seqoff
            coldir  directory of pNN.txt (tesseract columns), NN = PDF page number

For each existing row from <source prefix>, each reader's entries on the same
page are matched to it (same renewal number, a registration number within one
digit, or a similar title). Each field takes the value at least two readers
agree on (after normalising I/l/O misreads in numbers); a row whose renewal
number, registration, © date and renewal date are each backed by two readers
is marked confirmed and its recheck dropped.
"""
import csv, re, sys, os, glob, subprocess, bisect, collections, difflib
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import parse_entries as P


def normnum(s):
    s = (s or "").upper()
    m = re.match(r"([A-Z]{1,3})(.*)", s)
    if not m:
        return ""
    pre, rest = m.groups()
    rest = rest.translate(str.maketrans("IlOoSB", "110058"))
    rest = re.sub(r"\D", "", rest)
    pre = {"EPI": "EP", "EUI": "EU", "EFI": "EF"}.get(pre, pre)
    return f"{pre}{int(rest)}" if rest else ""


def close(a, b):
    da, db = re.sub(r"\D", "", a), re.sub(r"\D", "", b)
    return a[:2] == b[:2] and len(da) == len(db) and sum(x != y for x, y in zip(da, db)) <= 1


def load_reader(kind, path, first_page, seqoff, year, cls):
    pages = collections.defaultdict(list)
    def add(page, text):
        text = re.sub(r" ([;,.)])", r"\1", text); text = re.sub(r"(\d) (\d)", r"\1\2", text)
        for r in P.parse_entry({"text": text, "class": cls, "r_numbers": "", "year": year}):
            pages[page].append(r)
    if kind == "pdf":
        n = int(re.search(r"Pages:\s+(\d+)", subprocess.run(["pdfinfo", path], capture_output=True, text=True).stdout).group(1))
        for pi in range(2, n + 1):
            add(first_page + pi - 2, subprocess.run(["pdftotext", "-f", str(pi), "-l", str(pi), path, "-"], capture_output=True, text=True).stdout)
    elif kind == "seqdir":
        for f in glob.glob(os.path.join(path, "*.txt")):
            m = re.search(r"(\d+)\.txt$", f)
            if m:
                add(int(m.group(1)) + seqoff, open(f, encoding="utf-8", errors="replace").read())
    elif kind == "coldir":
        for f in glob.glob(os.path.join(path, "p*.txt")):
            pi = int(re.search(r"p(\d+)\.txt$", f).group(1))
            for col in open(f, encoding="utf-8", errors="replace").read().split("--- column ---"):
                add(first_page + pi - 2, col)
    return pages


def main(argv):
    repo, year, prefix, first_page = argv[0], argv[1], argv[2], int(argv[3])
    seqoff = 0; specs = []
    for a in argv[4:]:
        if a.startswith("--seqoff="):
            seqoff = int(a.split("=")[1])
        else:
            specs.append(a)
    D = Path(repo) / "data"; f = D / "renewals" / f"{year}.csv"
    rd = csv.DictReader(open(f, encoding="utf-8")); cols = rd.fieldnames; rows = list(rd)
    allkeys = set()
    for g in glob.glob(str(D / "renewals" / "*.csv")):
        for r in csv.DictReader(open(g, encoding="utf-8")):
            allkeys.add(r["renewal_key"])
    readers = {}
    for s in specs:
        name, rest = s.split("=", 1); kind, path = rest.split(":", 1)
        readers[name] = load_reader(kind, path, first_page, seqoff, year, "music")
    m12 = lambda x: int(x[:4]) * 12 + int(x[5:7])
    st = collections.Counter(); confirmed = set(); renamed = {}
    for o in rows:
        if not o["source"].startswith(prefix):
            continue
        pg = int(o["printed_page"]); votes = collections.defaultdict(collections.Counter)
        for name, pages in readers.items():
            best = None
            for r in pages.get(pg, []):
                rk = normnum(r["r"]); rg = normnum(r.get("reg") or "")
                sim = difflib.SequenceMatcher(None, (r.get("description") or "")[:30].upper(), o["title"][:30].upper()).ratio() if o["title"] else 0
                score = 3 if rk == o["renewal_key"] else (2 if rg and o["reg_key"] and close(rg, o["reg_key"]) else (1 if sim >= 0.8 else 0))
                if score and (best is None or score > best[0]):
                    best = (score, r)
            if not best:
                continue
            r = best[1]
            for fld, val in (("r", normnum(r["r"])), ("reg", normnum(r.get("reg") or "")),
                             ("cd", P.iso(r.get("copyright_date") or "")), ("rd", P.iso(r.get("renewal_date") or ""))):
                if val:
                    votes[fld][val] += 1
        def win(fld):
            if not votes[fld]:
                return None, 0
            v, n = votes[fld].most_common(1)[0]
            return (v, n) if n >= 2 else (None, n)
        rv, rn = win("r"); gv, gn = win("reg"); cv, cn = win("cd"); dv, dn = win("rd")
        changed = []
        if gv and gv != o["reg_key"]:
            changed.append(f"reg. {o['reg_key'] or '-'}"); o["reg_key"], o["class_1909"] = gv, gv[:1]
        if cv and 26 <= int(year) - int(cv[:4]) <= 29 and cv != o["reg_date"]:
            changed.append(f"© {o['reg_date'] or '-'}"); o["reg_date"], o["reg_year"] = cv, cv[:4]
        if dv and dv[:4] in (year, str(int(year) + 1)) and dv != o["renewal_date"]:
            changed.append(f"renewed {o['renewal_date'] or '-'}"); o["renewal_date"], o["renewal_year"] = dv, dv[:4]
        if rv and rv != o["renewal_key"] and votes["r"][rv] >= 3 and votes["r"][o["renewal_key"]] <= 1 and rv not in allkeys:
            renamed[o["renewal_key"]] = rv; changed.append(f"renewal number {o['renewal_key']}")
            o["renewal_key"] = rv; allkeys.add(rv)
        ok = bool(o["reg_key"] and o["reg_date"] and o["renewal_date"] and o["claimants"])
        backed = (rv == o["renewal_key"] or votes["r"][o["renewal_key"]] >= 2) and gv == o["reg_key"] and cv == o["reg_date"] and dv == o["renewal_date"]
        o["parse"] = "full" if ok else "partial"
        if changed:
            o["notes"] += f"; corrected by agreement of other readings (had {', '.join(changed)})"; st["corrected"] += 1
        if ok and backed:
            o["notes"] += f"; numbers and dates confirmed by {min(votes['reg'][gv], votes['cd'][cv], votes['rd'][dv])}+ independent readings"
            confirmed.add(o["renewal_key"]); st["confirmed"] += 1
        else:
            st["not confirmed"] += 1
    with open(f, "w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, cols); w.writeheader(); w.writerows(rows)
    if renamed:
        cl = list(csv.reader(open(D / "claimants.csv", encoding="utf-8")))
        for r in cl[1:]:
            if r and r[0] in renamed:
                r[0] = renamed[r[0]]
        with open(D / "claimants.csv", "w", encoding="utf-8", newline="") as fh:
            csv.writer(fh).writerows(cl)
    rc = list(csv.DictReader(open(D / "rechecks.csv", encoding="utf-8"))); n0 = len(rc)
    for r in rc:
        r["renewal_key"] = renamed.get(r["renewal_key"], r["renewal_key"])
    rc = [r for r in rc if not (r["renewal_key"] in confirmed and r["reason"].startswith("from HathiTrust"))]
    with open(D / "rechecks.csv", "w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, list(rc[0].keys())); w.writeheader(); w.writerows(rc)
    print(dict(st), f"renamed {len(renamed)}; rechecks {n0} -> {len(rc)}")


if __name__ == "__main__":
    main(sys.argv[1:])
