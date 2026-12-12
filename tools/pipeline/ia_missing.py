"""Add renewals from the IA OCR of scan leaves our OCR has no entries for.

Run after build_ia_reader.py and alt_parse.py. A renewal is added only if its
number is not already known, it parses with a renewal date in the catalog year
(+-1), and a registration number or label.
"""
import sys, pickle, re, json, glob, os, collections
sys.path.insert(0, "/home/claude/r4")
import parse_entries as P
best = pickle.load(open("/tmp/best.pkl", "rb"))
have = collections.defaultdict(dict)
for k, r in best.items():
    e = r["e"]; m = re.fullmatch(r"n(\d+)", e.get("scan", ""))
    if m:
        have[e["source"]][int(m.group(1))] = e
stat = collections.Counter(); added = collections.Counter()
for pj in glob.glob("/tmp/ia_reader/*/pages.jsonl"):
    d = os.path.dirname(pj); src = os.path.basename(d)
    leaves = have.get(src, {})
    if not leaves:
        continue
    for l in open(pj, encoding="utf-8"):
        p = json.loads(l); leaf = p["index"]
        if leaf in leaves:
            continue
        nb = min(leaves, key=lambda x: abs(x - leaf)); e0 = leaves[nb]
        if abs(nb - leaf) > 3:
            continue
        t = open(os.path.join(d, "pages", f"p{leaf:04d}.md"), encoding="utf-8").read()
        if len(t) < 400:
            stat["blank in IA too"] += 1; continue
        try:
            rows = P.parse_entry({"text": t, "class": e0["class"], "r_numbers": "", "year": e0["year"]})
        except Exception:
            stat["parse error"] += 1; continue
        stat["pages read"] += 1
        cat = int(e0["year"])
        pp = e0.get("printed_page", "")
        page = str(int(pp) + leaf - nb) if pp.isdigit() else ""
        link = re.sub(r"/page/n\d+", f"/page/n{leaf}", e0.get("link", "")) if "/page/n" in e0.get("link", "") else e0.get("link", "")
        for r in rows:
            k = r["r"]
            if not re.fullmatch(r"R\d{3,6}", k) or k in best:
                continue
            rd = r.get("renewal_date") or ""
            if not rd or abs(1900 + int(rd[-2:]) - cat) > 1 or not (r.get("reg") or r.get("label")):
                stat["rejected"] += 1; continue
            e = dict(e0); e.update({"entry_id": f"{src}#ia{leaf}", "scan": f"n{leaf:04d}", "col": "",
                                    "printed_page": page, "link": link, "r_numbers": k, "reg_numbers": r.get("reg", ""),
                                    "dates": "", "status": "ia", "resolution": "", "to_check": "",
                                    "text": t[:0], "copy": "main"})
            r["e"] = e
            r["notes"] = ["from the Internet Archive's OCR of a page our OCR missed"]
            best[k] = r; added[src] += 1; stat["added"] += 1
print(dict(stat))
print(added.most_common(15))
pickle.dump(best, open("/tmp/best.pkl", "wb"))
