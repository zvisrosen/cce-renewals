"""Merge two OCR readings of the pages in pages_borrowed.csv (LightOn 4B and
GLM-OCR, run locally) into the renewals whose fields had been borrowed.

    python merge_page_reads.py <repo> <lighton dir> <glm dir>

Files are named as cce_pull_pages.py names the images
(<year>_<half>_<class>_p<page>_<leaf>.txt). Both readings are parsed with the
entry parser and matched by renewal number. A field is taken when:

* both readings give the same value; or
* only one gives a value, or they differ, and exactly one candidate passes the
  checks: a registration number must sit among registrations of the same class
  made within a few days of its © date; a renewal date must sit among the
  renewals numbered either side of it.

Anything else is left as it was and listed in rechecks.csv. Renewal numbers both
readings give that are not in the data are added when their renewal date fits
the numbering and their © date is 27-29 years earlier.
"""
import csv, sys, glob, re, os, bisect, collections, datetime as dt
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import parse_entries as P

HEADER = re.compile(r"^\s*(\d{1,4}\s+)?(PERIODICALS|MUSIC|DRAMAS?|MOTION PICTURES|MAPS|WORKS OF ART|RENEWAL REGISTRATIONS[^\n]*|COMMERCIAL PRINTS[^\n]*|Jan\.?\s*[-—]+\s*(June|Dec)\.?|July\s*[-—]+\s*Dec\.?)\s*(\d{1,4})?\s*$", re.M | re.I)


def clean(t):
    t = re.sub(r"</?(td|tr|table|th|tbody|thead|br)[^>]*>", "\n", t, flags=re.I)
    t = re.sub(r"^#+\s*", "", t, flags=re.M).replace("**", "").replace("\\_", "_")
    t = HEADER.sub("", t)
    t = re.sub(r"(?<![A-Za-z©])[CcO0©]\s+(?=\d{1,2}\s?[A-Za-z]{3}\s?\d{2}\b)", "© ", t)
    t = re.sub(r"(?<=\d)\s?A[uU][qQgG]\s?(?=\d{2})", "Aug", t)
    t = re.sub(r"(?<=\d) (?=(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)\d{2}\b)", "", t)
    t = re.sub(r"(?<=\d)(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)(?=\d{2}\b)", lambda m: m.group(1).capitalize(), t)
    t = re.sub(r"(?<=\d)0ct(?=\d{2}\b)", "Oct", t)
    t = re.sub(r"\bE[0O](?=\d{5,6}\b)", "EU", t)        # EU read as E0 / EO
    # the renewal number after a renewal date, misread as a B (or 8) registration
    # (only a date that starts a clause, after "B12345. "; in a run of issues the
    # "date, B number" pairs are © dates and registrations)
    t = re.sub(r"((?:\d[.,]\s+|^)\d{1,2}[A-Z][a-z]{2}\d{2}[;:]\s*)[B8&]\s?(\d{5,6}\b)", r"\1R\2", t, flags=re.M)
    return t


def read(path, cls, year):
    if not os.path.exists(path):
        return {}
    out = {}
    for r in P.parse_entry({"text": clean(open(path, encoding="utf-8", errors="replace").read()), "class": cls, "r_numbers": "", "year": year}):
        if re.fullmatch(r"R\d{4,6}", r.get("r") or ""):
            t, s, _ = P.split_desc(r.get("description", ""), cls)
            out.setdefault(r["r"], {"reg": P.reg_key(r["reg"]) if r.get("reg") else "", "cd": P.iso(r.get("copyright_date") or ""),
                                    "rd": P.iso(r.get("renewal_date") or ""), "title": t, "statement": s,
                                    "claim": r.get("claimant_text", "")})
    return out


def isodate(s):
    return bool(re.fullmatch(r"\d{4}-\d\d-\d\d", s or ""))


def main(repo, lo_dir, glm_dir):
    D = Path(repo) / "data"
    data, cols = {}, None
    for f in sorted(glob.glob(str(D / "renewals" / "*.csv"))):
        rd = csv.DictReader(open(f, encoding="utf-8")); cols = rd.fieldnames; data[Path(f).stem] = list(rd)
    rows = [r for v in data.values() for r in v]
    by = {r["renewal_key"]: r for r in rows}
    have = {int(r["renewal_key"][1:]): r["renewal_date"] for r in rows if re.fullmatch(r"R\d{4,6}", r["renewal_key"])}
    ks = sorted(have)
    regs = collections.defaultdict(list)          # (prefix, © date) -> numbers
    for r in rows:
        m = re.fullmatch(r"([A-Z]+)(\d+)", r["reg_key"] or "")
        if m and isodate(r["reg_date"]) and "not its entry text" not in r["notes"]:
            regs[(m.group(1), r["reg_date"])].append(int(m.group(2)))
    def d(s):
        return dt.date.fromisoformat(s)
    def reg_ok(reg, cd):
        m = re.fullmatch(r"([A-Z]+)(\d+)", reg or "")
        if not m or not isodate(cd):
            return False
        near = []
        for k in range(-4, 5):
            near += regs.get((m.group(1), str(d(cd) + dt.timedelta(days=k))), [])
        n = int(m.group(2))
        return bool(near) and min(near) - 1500 <= n <= max(near) + 1500
    def rd_ok(key, rd):
        if not isodate(rd):
            return False
        n = int(key[1:]); i = bisect.bisect_left(ks, n)
        nb = [have[ks[j]] for j in range(max(0, i - 4), min(len(ks), i + 5)) if ks[j] != n and isodate(have[ks[j]])]
        return bool(nb) and min(abs((d(rd) - d(x)).days) for x in nb) <= 3
    def median_ok(key, rd):
        """the median date of the 16 nearest numbers is within a month (stray misreads nearby can't vouch)"""
        n = int(key[1:]); i = bisect.bisect_left(ks, n)
        nb = sorted(have[ks[j]] for j in range(max(0, i - 8), min(len(ks), i + 8)) if ks[j] != n and isodate(have[ks[j]]))
        return bool(nb) and abs((d(rd) - d(nb[len(nb) // 2])).days) <= 31
    def rd_loose(key, rd, year):
        """for a blank date: the catalog year, and within a month of the numbering"""
        if not isodate(rd) or rd[:4] not in (year, str(int(year) - 1)):
            return False
        n = int(key[1:]); i = bisect.bisect_left(ks, n)
        nb = [have[ks[j]] for j in range(max(0, i - 8), min(len(ks), i + 9)) if ks[j] != n and isodate(have[ks[j]])]
        return bool(nb) and min(abs((d(rd) - d(x)).days) for x in nb) <= 31

    pages = list(csv.DictReader(open(D / "pages_borrowed.csv", encoding="utf-8")))
    st = collections.Counter(); flags = []; adds = []
    # a renewal listed for one page may be printed on another page of the same
    # volume, so the readings of all pages of a volume are pooled
    A, B, read_pages = collections.defaultdict(dict), collections.defaultdict(dict), []
    for p in pages:
        tag = f"{p['catalog_year']}_{p['half']}_{p['class']}_p{p['printed_page']}_{p['scan_leaf'].replace(' ', '')}"
        cls = p["class"] if p["class"] != "nonmusic" else "books"
        a = read(os.path.join(lo_dir, tag + ".txt"), cls, p["catalog_year"])
        b = read(os.path.join(glm_dir, tag + ".txt"), cls, p["catalog_year"])
        if a or b:
            read_pages.append(p); st["pages read"] += 1
            for k, v in a.items(): A[p["image_folder"]].setdefault(k, v)
            for k, v in b.items(): B[p["image_folder"]].setdefault(k, v)
    vols = collections.defaultdict(list)
    for p in pages:
        vols[p["image_folder"]].append(p)
    for folder, plist in vols.items():
        if folder not in A and folder not in B:
            continue
        a, b = A[folder], B[folder]
        p = plist[0]
        for key in [k for q in plist for k in q["renewals"].split()]:
            r = by.get(key)
            if not r or "not its entry text" not in r["notes"]:
                continue
            x, y = a.get(key), b.get(key)
            if not x and not y:
                st["renewal not found in either reading"] += 1; continue
            x, y = x or {}, y or {}
            new, bad = {}, []
            def pick(f, ok):
                vals = [v for v in (x.get(f), y.get(f)) if v]
                if not vals:
                    return None
                if len(vals) == 2 and vals[0] == vals[1]:
                    return vals[0]
                good = [v for v in set(vals) if ok(v)]
                if len(good) == 1:
                    return good[0]
                bad.append(f); return None
            rd = pick("rd", lambda v: rd_ok(key, v) or (not r["renewal_date"] and rd_loose(key, v, r["catalog_year"])))
            cd = pick("cd", lambda v: v[:4].isdigit() and 26 <= int(r["catalog_year"]) - int(v[:4]) <= 30)
            reg = pick("reg", lambda v: reg_ok(v, cd or r["reg_date"]))
            # a field the row already has is replaced only when both readings agree on
            # the new value and the old one fails the check the new one passes
            both = lambda f, v: x.get(f) == y.get(f) == v
            if rd and (not r["renewal_date"] or (both("rd", rd) and not rd_ok(key, r["renewal_date"]))):
                new["renewal_date"] = rd; new["renewal_year"] = rd[:4]
            elif rd and rd != r["renewal_date"]:
                bad.append("renewal date")
            if cd and (not r["reg_date"] or (both("cd", cd) and not (r["reg_date"][:4].isdigit() and 26 <= int(r["catalog_year"]) - int(r["reg_date"][:4]) <= 30))):
                new["reg_date"] = cd; new["reg_year"] = cd[:4]
            elif cd and cd != r["reg_date"]:
                bad.append("© date")
            if reg and (not r["reg_key"] or (both("reg", reg) and not reg_ok(r["reg_key"], r["reg_date"]))):
                new["reg_key"] = reg
            elif reg and reg != r["reg_key"]:
                bad.append("registration")
            tx, ty = x.get("title", ""), y.get("title", "")
            n = lambda t: re.sub(r"[^a-z0-9]", "", t.lower())
            if tx and ty and (n(tx) == n(ty) or n(tx)[:10] == n(ty)[:10]):
                new["title"] = tx; new["statement"] = x.get("statement") or y.get("statement") or r["statement"]
            elif (tx or ty) and n(r["title"])[:10] not in (n(tx)[:10], n(ty)[:10]):
                one = tx or ty
                garbled = lambda t: not t.strip() or sum(ch.isalnum() or ch in " ,.-;:'()" for ch in t) < 0.85 * len(t)
                if not (tx and ty) and (garbled(r["title"]) or n(one)[:6] == n(r["title"])[:6]) and not garbled(one):
                    new["title"] = one
                else:
                    bad.append("title")
            cx, cy = x.get("claim", ""), y.get("claim", "")
            if cx and cy and n(cx)[:15] == n(cy)[:15]:
                cl = P.claimants(cx)
                new.update({"claimant_text": cx, "claimants": "; ".join(z for z, c, w in cl),
                            "claimant_codes": "; ".join(c + (f" of {w}" if w else "") for z, c, w in cl)})
            if not new and bad:
                flags.append((r, "readings disagree on " + ", ".join(bad))); st["readings disagree, nothing taken"] += 1; continue
            changed = [f for f in ("title", "reg_key", "reg_date", "renewal_date") if f in new and new[f] != r[f]]
            r.update(new)
            r["notes"] = r["notes"].replace("renewal number found, but not its entry text",
                                            "renewal number first found without its entry text; entry text since read from the page image (LightOn 4B, GLM-OCR)")
            st["updated"] += 1
            for f in changed:
                st[f"changed: {f}"] += 1
            if bad:
                flags.append((r, "readings disagree on " + ", ".join(bad)))
        # numbers both readings give that the data lacks
        for key in set(a) & set(b):
            if key in by:
                continue
            x, y = a[key], b[key]
            if not (x["rd"] and x["rd"] == y["rd"] and rd_ok(key, x["rd"]) and median_ok(key, x["rd"]) and "©" not in x["title"] and x["reg"] and x["reg"] == y["reg"] and x["cd"] and x["cd"] == y["cd"]
                    and 27 <= int(x["rd"][:4]) - int(x["cd"][:4]) <= 29):
                continue
            nb = next((by[f"R{int(key[1:]) + k}"] for k in (-1, 1, -2, 2, -3, 3) if f"R{int(key[1:]) + k}" in by), None)
            row = {c: "" for c in cols}
            row.update({"renewal_key": key, "renewal_date": x["rd"], "renewal_year": x["rd"][:4], "reg_key": x["reg"], "reg_date": x["cd"],
                        "reg_year": x["cd"][:4], "class": nb["class"] if nb else p["class"], "class_1909": nb["class_1909"] if nb else "",
                        "catalog_volume": nb["catalog_volume"] if nb else "", "title": x["title"], "statement": x["statement"],
                        "heading": nb["heading"] if nb and p["class"] == "periodicals" else "", "claimant_text": x["claim"],
                        "catalog_year": p["catalog_year"], "catalog_half": p["half"], "source": p["image_folder"],
                        "printed_page": p["printed_page"], "link": nb["link"] if nb else "", "parse": "full",
                        "notes": "read from the page image only (LightOn 4B and GLM-OCR agree)"})
            cl = P.claimants(x["claim"]) if x["claim"] else []
            row["claimants"] = "; ".join(z for z, c, w in cl); row["claimant_codes"] = "; ".join(c + (f" of {w}" if w else "") for z, c, w in cl)
            adds.append(row); by[key] = row; st["added (new renewal)"] += 1
    for row in adds:
        data[row["catalog_year"]].append(row)
    for y in data:
        data[y].sort(key=lambda r: (0, int(r["renewal_key"][1:])) if re.fullmatch(r"R\d+", r["renewal_key"]) else (1, r["renewal_key"]))
        with open(D / "renewals" / f"{y}.csv", "w", encoding="utf-8", newline="") as fh:
            w = csv.DictWriter(fh, cols); w.writeheader(); w.writerows(data[y])
    rd_ = csv.DictReader(open(D / "rechecks.csv", encoding="utf-8")); rf = rd_.fieldnames; rc = list(rd_)
    for r, why in flags:
        rc.append({"priority": "medium", "renewal_key": r["renewal_key"], "catalog_year": r["catalog_year"], "catalog_half": r["catalog_half"],
                   "class": r["class"], "source": r["source"], "printed_page": r["printed_page"], "link": r["link"],
                   "reason": "page readings disagree", "detail": why})
    for row in adds:
        rc.append({"priority": "low", "renewal_key": row["renewal_key"], "catalog_year": row["catalog_year"], "catalog_half": row["catalog_half"],
                   "class": row["class"], "source": row["source"], "printed_page": row["printed_page"], "link": row["link"],
                   "reason": "from a page reading only", "detail": "check heading against the page"})
    pr = {"high": 0, "medium": 1, "low": 2}; rc.sort(key=lambda x: pr.get(x["priority"], 3))
    with open(D / "rechecks.csv", "w", encoding="utf-8", newline="") as fh:
        wr = csv.DictWriter(fh, rf); wr.writeheader(); wr.writerows(rc)
    print(dict(st))


if __name__ == "__main__":
    main(*sys.argv[1:4])
