import sys, pickle, re, json, glob, os, collections
sys.path.insert(0, "/home/claude/r4"); sys.path.insert(0, "/home/claude/res")
import parse_entries as P
from common import cc
best = pickle.load(open("/tmp/best.pkl", "rb"))
BARE = re.compile(r"\s*(?:R\d+\.?\s*)?(?:\d{1,2}[A-Za-z0-9]{3}\d{2}[;,]\s*)?R\s?\d+\.?\s*")
roots = sys.argv[1:] or ["/tmp/mp/cce_renewals_ocr_MinerU2-5-Pro-2605-1-2B", "/tmp/mp/cce_renewals_ocr_PP-OCRv5-server"]
texts = collections.defaultdict(list)          # (source, scan) -> [page text per reader]
for root in roots:
    for pj in glob.glob(root + "/*/pages.jsonl"):
        d = os.path.dirname(pj)
        for l in open(pj, encoding="utf-8"):
            p = json.loads(l)
            f = os.path.join(d, "pages", f"p{p['index']:04d}.md")
            if p.get("done") and os.path.exists(f):
                texts[(p["source"], p["scan"])].append(open(f, encoding="utf-8").read())
TITLE = re.compile(r"^\s*([A-Z0-9][A-Z0-9&'.,:\- ]{3,80}[A-Z.])\s*(?:-\s*Con\.?)?\s*$")
OWNER = re.compile(r"(?:©|○|@)\s*(.{3,120}?\((?:PCW|PWH|PCB|PPW|P)\))")
filled = collections.Counter()
for k, r in best.items():
    if r["parse"] not in ("partial", "number only") or not BARE.fullmatch(r["e"]["text"]):
        continue
    e = r["e"]
    got = None
    for t in texts.get((e["source"], e["scan"]), []):
        t = re.sub(r"(?m)^---.*---\s*$", "", t)
        lines = t.split("\n")
        # the line holding this renewal number
        hit = None
        for i, l in enumerate(lines):
            rs = [v for _, ty, v in cc.fields_pos(l) if ty == "R"]
            if k in rs:
                hit = i; break
        if hit is None:
            continue
        j = hit - 1
        while j >= 0 and not any(ty == "R" for _, ty, _ in cc.fields_pos(lines[j])) and hit - j <= 6:
            j -= 1
        seg = "\n".join(lines[j + 1:hit + 1])
        rows = [x for x in P.parse_entry({"text": seg, "class": e["class"], "r_numbers": k}) if x["r"] == k]
        if not rows or not rows[0]["copyright_date"]:
            continue
        row = rows[0]
        # periodical title and owner: nearest title line above
        head = owner = ""
        for m in range(j, -1, -1):
            tm = TITLE.match(lines[m])
            if tm and not re.search(r"\d", tm.group(1)) and re.search(r"[A-Z]{4,}", tm.group(1)) \
                    and len(tm.group(1)) >= 8 and not re.search(r"RENEWAL REGISTRATIONS|PERIODICALS|CONTRIBUTIONS", tm.group(1)):
                head = P.tidy(tm.group(1))
                om = OWNER.search(" ".join(lines[m + 1:m + 3]))
                owner = P.tidy(om.group(1)) if om else ""
                break
        row["heading"] = head
        if owner and not row["claimants"]:
            row["claimants"], row["claimant_text"] = P.claimants(owner), owner
        got = row
        break
    if got:
        got["e"] = e
        got["notes"] = r.get("notes", []) + ["issue line taken from the MinerU/Paddle reading (the first OCR dropped it)"]
        got["parse"] = "full" if (got["renewal_date"] and got["reg"] and got["copyright_date"]) else "partial"
        best[k] = got
        filled[got["parse"]] += 1
    else:
        filled["not found"] += 1
print(filled)
pickle.dump(best, open("/tmp/best.pkl", "wb"))
