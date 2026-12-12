import sys, pickle, re, json, glob, os, collections
sys.path.insert(0, "/home/claude/r4")
import parse_entries as P
best = pickle.load(open("/tmp/best.pkl", "rb"))
RANK = {"full": 0, "partial": 1, "see also": 2, "cross-reference": 3, "number only": 4}
roots = sys.argv[1:]
pages = collections.defaultdict(list)
for root in roots:
    for pj in glob.glob(root + "/*/pages.jsonl"):
        d = os.path.dirname(pj)
        for l in open(pj, encoding="utf-8"):
            p = json.loads(l)
            f = os.path.join(d, "pages", f"p{p['index']:04d}.md")
            if p.get("done") and os.path.exists(f):
                pages[(p["source"], p["scan"])].append(open(f, encoding="utf-8").read())
need = collections.defaultdict(list)
for k, r in best.items():
    if r["parse"] in ("partial", "number only"):
        need[(r["e"]["source"], r["e"]["scan"])].append(k)
stat = collections.Counter()
for pk, ks in need.items():
    if pk not in pages:
        continue
    cls = best[ks[0]]["e"]["class"]
    alt = {}
    for t in pages[pk]:
        cols = re.split(r"(?m)^--- (?:column \d+|header|footer) ---\s*$", t)
        for c in cols:
            if not c.strip():
                continue
            try:
                rows = P.parse_entry({"text": c, "class": cls, "r_numbers": ""})
            except Exception:
                continue
            for r in rows:
                if r["r"] in alt and RANK[alt[r["r"]]["parse"]] <= RANK.get(r["parse"], 9):
                    continue
                alt[r["r"]] = r
    for k in ks:
        a = alt.get(k)
        cur = best[k]
        if a and RANK.get(a["parse"], 9) < RANK[cur["parse"]]:
            a["e"] = cur["e"]
            if not a["heading"]:
                a["heading"] = cur.get("heading", "")
            if not a["claimants"] and cur.get("claimants"):
                a["claimants"], a["claimant_text"] = cur["claimants"], cur["claimant_text"]
            if cur["e"]["class"] in ("periodicals",) and a["parse"] == "partial" and a["renewal_date"] and a["reg"] and a["copyright_date"]:
                a["parse"] = "full"
            a["notes"] = cur.get("notes", []) + ["fields taken from another OCR reading of the page (MinerU, PaddleOCR or the Internet Archive)"]
            best[k] = a
            stat[(cur["parse"], "->", a["parse"])] += 1
        else:
            stat[(cur["parse"], "unchanged")] += 1
print(stat)
pickle.dump(best, open("/tmp/best.pkl", "wb"))
