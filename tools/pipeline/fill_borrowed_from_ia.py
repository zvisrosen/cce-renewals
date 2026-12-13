"""Give rows with borrowed fields their own entry text, from the Internet Archive's OCR.

    python fill_borrowed_from_ia.py <repo> <ia_ocr dir>

About 7,000 renewal numbers were found on a page without their entry text, and
took their fields from a nearby entry or a model fill. Where the Internet
Archive's OCR of the same volume has that renewal number exactly once, the text
leading up to it is read with the entry parser. Its fields replace the borrowed
ones only if the parse gives back the same renewal number, the same renewal date
(or a date that fits the numbering when ours is blank), the same registration
number (or, when ours is blank, one whose © date is 27-29 years before renewal).
"""
import csv, sys, glob, re, json, gzip, os, bisect, collections
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import parse_entries as P

FIELDS = ("title", "statement", "claimants", "claimant_codes", "claimant_text", "reg_date", "reg_year")


def main(repo, iadir):
    D = Path(repo) / "data"
    data, cols = {}, None
    for f in sorted(glob.glob(str(D / "renewals" / "*.csv"))):
        rd = csv.DictReader(open(f, encoding="utf-8")); cols = rd.fieldnames; data[Path(f).stem] = list(rd)
    rows = [r for v in data.values() for r in v]
    have = {int(r["renewal_key"][1:]): r["renewal_date"] for r in rows if re.fullmatch(r"R\d{4,6}", r["renewal_key"])}
    ks = sorted(have); m12 = lambda x: int(x[:4]) * 12 + int(x[5:7])
    iso = lambda x: re.fullmatch(r"\d{4}-\d\d-\d\d", x or "")

    def fits(n, d):
        i = bisect.bisect_left(ks, n)
        nb = [have[ks[j]] for j in range(max(0, i - 5), min(len(ks), i + 6)) if ks[j] != n and iso(have[ks[j]])]
        return bool(nb) and min(abs(m12(d) - m12(x)) for x in nb) <= 1

    todo = collections.defaultdict(list)
    for r in rows:
        if "not its entry text" in r["notes"] and re.fullmatch(r"R\d{4,6}", r["renewal_key"]):
            m = re.search(r"archive\.org/details/([^/]+)/", r["link"])
            item = m.group(1) if m else (r["source"].split("_", 3)[3] if r["source"].count("_") >= 3 else "")
            todo[item].append(r)
    st = collections.Counter(); claim_new = {}; flags = []
    for item, v in todo.items():
        p = os.path.join(iadir, f"{item}.json.gz")
        if not item or not os.path.exists(p):
            st["volume not in IA OCR"] += len(v); continue
        text = "\n".join(t or "" for t in json.load(gzip.open(p))["pages"])
        for r in v:
            n = r["renewal_key"][1:]
            ms = list(re.finditer(r"R\s?" + n + r"\b", text))
            if len(ms) != 1:
                st["number not found once in IA OCR"] += 1; continue
            m = ms[0]
            lo = max(0, m.start() - 1500)
            prev = list(re.finditer(r"R\s?\d{4,6}[.,]", text[lo:m.start()]))
            seg = text[lo + (prev[-1].end() if prev else 0): m.end() + 40]
            got = [x for x in P.parse_entry({"text": seg, "class": r["class"], "r_numbers": "", "year": r["catalog_year"]}) if x["r"] == r["renewal_key"]]
            if len(got) != 1:
                st["IA text did not parse"] += 1; continue
            g = got[0]
            rd, cd = P.iso(g.get("renewal_date") or ""), P.iso(g.get("copyright_date") or "")
            reg = P.reg_key(g["reg"]) if g.get("reg") else ""
            if r["renewal_date"]:
                if rd != r["renewal_date"]:
                    st["renewal date disagrees"] += 1; continue
            elif not (rd and fits(int(n), rd)):
                st["renewal date missing or out of sequence"] += 1; continue
            if r["reg_key"]:
                if reg != r["reg_key"]:
                    st["registration disagrees"] += 1; continue
            elif not (reg and cd and 27 <= int(rd[:4]) - int(cd[:4]) <= 29):
                st["registration missing or implausible"] += 1; continue
            title, stmt, _ = P.split_desc(g.get("description", ""), r["class"])
            if not title:
                st["no title in IA text"] += 1; continue
            # The start of an entry is hard to find in running OCR text (the tail of the
            # entry before can come with it), so fill only what is blank, and where the
            # borrowed title disagrees with the IA text, flag it rather than replace it.
            filled = []
            if not r["title"].strip():
                r["title"], r["statement"] = title, stmt or r["statement"]; filled.append("title")
            elif (norm(title)[:12] != norm(r["title"])[:12] and norm(r["title"])[:12] not in norm(title)
                  and len(norm(title)) >= 6 and len(norm(r["title"])) >= 6):
                an = lambda t: re.sub(r"[^a-z0-9]", "", t.lower())
                if an(r["title"])[-10:] not in an(title) and an(title)[-10:] not in an(r["title"]):
                    flags.append((r, title))
            if cd and not r["reg_date"]:
                r["reg_date"], r["reg_year"] = cd, cd[:4]; filled.append("© date")
            if not r["reg_key"]:
                r["reg_key"] = reg; filled.append("registration")
            if not r["renewal_date"]:
                r["renewal_date"], r["renewal_year"] = rd, rd[:4]; filled.append("renewal date")
            ct = g.get("claimant_text", "")
            if ct and not r["claimant_text"].strip():
                cl = P.claimants(ct)
                r["claimant_text"] = ct
                r["claimants"] = "; ".join(x for x, c, w in cl); r["claimant_codes"] = "; ".join(c + (f" of {w}" if w else "") for x, c, w in cl)
                claim_new[r["renewal_key"]] = (r["catalog_year"], cl); filled.append("claimant")
            if filled:
                r["notes"] = (r["notes"] + "; " if r["notes"] else "") + "filled from the Internet Archive's OCR: " + ", ".join(filled)
                st["blank fields filled"] += 1
            else:
                st["checked, nothing blank"] += 1
    for y in data:
        with open(D / "renewals" / f"{y}.csv", "w", encoding="utf-8", newline="") as fh:
            w = csv.DictWriter(fh, cols); w.writeheader(); w.writerows(data[y])
    rd_ = csv.DictReader(open(D / "claimants.csv", encoding="utf-8")); cf = rd_.fieldnames
    out = [r for r in rd_ if r["renewal_key"] not in claim_new]
    for k, (y, cl) in claim_new.items():
        for x, c, w in cl:
            out.append({"renewal_key": k, "catalog_year": y, "name": x, "as_printed": x, "code": c, "basis": P.CODES.get(c, ""), "of": w})
    with open(D / "claimants.csv", "w", encoding="utf-8", newline="") as fh:
        wr = csv.DictWriter(fh, cf); wr.writeheader(); wr.writerows(out)
    rd_ = csv.DictReader(open(D / "rechecks.csv", encoding="utf-8")); rf = rd_.fieldnames; rc = list(rd_)
    for r, t in flags:
        rc.append({"priority": "medium", "renewal_key": r["renewal_key"], "catalog_year": r["catalog_year"], "catalog_half": r["catalog_half"],
                   "class": r["class"], "source": r["source"], "printed_page": r["printed_page"], "link": r["link"],
                   "reason": "borrowed title disagrees with IA's OCR", "detail": "IA reads: " + t[:120]})
    pr = {"high": 0, "medium": 1, "low": 2}; rc.sort(key=lambda x: pr.get(x["priority"], 3))
    with open(D / "rechecks.csv", "w", encoding="utf-8", newline="") as fh:
        wr = csv.DictWriter(fh, rf); wr.writeheader(); wr.writerows(rc)
    st["flagged: borrowed title disagrees"] = len(flags)
    print(dict(st))


norm = lambda t: re.sub(r"[^a-z]", "", (t or "").lower())

if __name__ == "__main__":
    main(*sys.argv[1:3])
