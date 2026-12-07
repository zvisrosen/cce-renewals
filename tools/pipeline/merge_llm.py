import sys, json, pickle, re, collections
sys.path.insert(0, "/tmp"); sys.path.insert(0, "/home/claude/r4")
from validate_llm import check, cc, nd, nr
best = pickle.load(open("/tmp/best.pkl", "rb"))
T = {json.loads(l)["id"]: json.loads(l) for l in open("/home/claude/cce_parse_tasks.jsonl", encoding="utf-8")}
CODES = {"A", "W", "C", "E", "NK", "PWH", "PCW", "PPW", "PCB", "P", "Wr", "Ex", "Exr", "Admr", "Ad"}

def in_range(t, rid):
    """renewal printed only as part of a range like R266527-266557"""
    if not rid[1:].isdigit():
        return False
    n = int(rid[1:])
    for txt in (t.get("second_reading", ""), t.get("entry_text", "")):
        if re.search(r"(?<!\d)" + rid[1:] + r"(?!\d)", txt):
            return False
        for m in re.finditer(r"R\s?(\d{3,6})\s?[-–]\s?R?\s?(\d{1,6})", txt):
            lo = int(m.group(1)); hs = m.group(2)
            hi = int(m.group(1)[:len(m.group(1)) - len(hs)] + hs) if len(hs) < len(m.group(1)) else int(hs)
            if lo < n <= hi:
                return True
    return False

def rdate_ok(t, rid, rd):
    for txt in (t.get("second_reading", ""), t.get("text_before", "") + "\n" + t.get("entry_text", "") + "\n" + t.get("text_after", "")):
        nt = cc.norm_text(txt); toks = cc.fields_pos(nt, normalised=True)
        for p, ty, v in toks:
            if ty == "R" and v == rid and any(t2 == "DATE" and v2 == rd and abs(q - p) <= 16 for q, t2, v2 in toks):
                return True
    return False

def tidy(s): return re.sub(r"\s+", " ", s or "").strip(" .;,")

stat = collections.Counter(); rej = collections.Counter()
for l in open(sys.argv[1], encoding="utf-8"):
    if not l.strip(): continue
    a = json.loads(l); k = a["id"]
    if k not in best or k not in T: continue
    t, r = T[k], best[k]
    rd, cd, rg, why = check(t, a)
    for w in why: rej[w] += 1
    if rd and not rdate_ok(t, k, rd): rd = ""; rej["renewal date not next to the number"] += 1
    if in_range(t, k) and (cd or rg): cd = rg = ""; rej["part of a printed range"] += 1
    if rg and k[1:].isdigit():
        dg = re.sub(r"\D", "", rg)
        if dg and abs(int(dg) - int(k[1:])) < 50:
            rg = ""; rej["reg looks like a misread renewal number"] += 1
    added = []
    if rd and not r["renewal_date"]: r["renewal_date"] = rd; added.append("renewal date")
    if not r["reg"] and not r.get("label"):
        if rg and cd:
            r["reg"] = rg; added.append("registration no.")
    if cd and not r["copyright_date"] and (r["reg"] or rg):
        r["copyright_date"] = cd; added.append("copyright date")
    if not r["claimants"]:
        cl = []
        for c in a.get("claimants", []):
            name = tidy(re.sub(r"^\s*\((?:con|cont)\.?\)\s*", "", c.get("name") or "")); codes = [re.sub(r"'?s$", "", p.split(" of ")[0].strip()) for p in re.split(r"\s*&\s*", c.get("code", ""))]
            if name and not re.match(r"^R?\d", name) and codes and all(x in CODES for x in codes):
                cl.append((name, " & ".join(codes), tidy(c.get("of"))))
        if cl:
            r["claimants"] = cl; r["claimant_text"] = "; ".join(f"{n} ({c}{' of ' + o if o else ''})" for n, c, o in cl); added.append("claimant")
    if not r.get("description") and a.get("title"):
        r["description"] = tidy(a["title"]) + (". " + tidy(a["statement"]) if a.get("statement") and a["statement"] not in a["title"] else ""); added.append("title")
    if not r.get("heading") and a.get("heading") and a["heading"] != a.get("title") and len(a["heading"]) < 150:
        r["heading"] = tidy(a["heading"])
    if added:
        r["notes"] = r.get("notes", []) + ["filled by a local model (qwen3:14b), checked against the text: " + ", ".join(added)]
        old = r["parse"]
        if r["renewal_date"] and (r["reg"] or r.get("label")) and r["copyright_date"] and (r["claimants"] or r["e"]["class"] in ("periodicals", "maps")):
            r["parse"] = "full"
        elif r["parse"] == "number only" and (r["renewal_date"] or r["reg"] or r["copyright_date"]):
            r["parse"] = "partial"
        stat[(old, r["parse"])] += 1
    else:
        stat[(r["parse"], "unchanged")] += 1
print(stat); print(rej)
pickle.dump(best, open("/tmp/best.pkl", "wb"))
c = collections.Counter(r["parse"] for r in best.values()); print(c, round(100 * c["full"] / len(best), 1))
