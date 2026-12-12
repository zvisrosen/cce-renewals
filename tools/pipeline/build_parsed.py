import sys, pickle, collections, re, csv
sys.path.insert(0, "/home/claude/r4")
import parse_entries as P

out, left = pickle.load(open("/tmp/final4.pkl", "rb"))
RANK = {"full": 0, "partial": 1, "see also": 2, "cross-reference": 3, "number only": 4}
ISSUE = re.compile(r"^\s*(?:v\.\s?\d|vol\.|no\.\s?\d|nos?\.|pt\.|\d{1,4}\b|[A-Z][a-z]{2}\.?\s?\d{2}\b|\d{1,2}[A-Z][a-z]{2}\d{2})")


def close(a, b):
    if a == b:
        return True
    if a[:1] != b[:1]:
        a2, b2 = a[1:], b[1:]
    else:
        a2, b2 = a, b
    if len(a2) == len(b2):
        return sum(x != y for x, y in zip(a2, b2)) <= 2
    if abs(len(a2) - len(b2)) == 1:
        s, l = sorted((a2, b2), key=len)
        return any(l[:i] + l[i + 1:] == s for i in range(len(l)))
    return False


def reconcile(vals, want, used):
    """Replace a value read from the text by the resolved value it most resembles."""
    if vals in want:
        return vals, False
    for w in want:
        if w not in used and close(vals, w):
            return w, True
    return vals, None


rows_all = []
prev_e = {}
ctx = {}            # per source: (heading, owner claimants, owner text) of the last periodical/series head
stats = collections.Counter()
for e in out:
    if not e["r_numbers"]:
        continue
    try:
        rows = P.parse_entry(e)
    except Exception:
        rows = []
        stats["parse error"] += 1
    # an entry broken by a column or page end: its start is at the end of the entry before
    pe = prev_e.get(e["source"])
    if pe is not None and rows and rows[0].get("parse") in ("partial", "number only") \
            and not rows[0].get("reg") and not rows[0].get("copyright_date"):
        try:
            rows2 = P.parse_entry(dict(e, text=pe["text"] + "\n" + e["text"]))
        except Exception:
            rows2 = []
        by2 = {r["r"]: r for r in rows2}
        for i, r in enumerate(rows):
            r2 = by2.get(r["r"])
            if r2 and RANK.get(r2["parse"], 9) < RANK.get(r["parse"], 9):
                r2["joined"] = True
                rows[i] = r2
                stats["completed from the entry before (column/page break)"] += 1
    prev_e[e["source"]] = e
    want = [x for x in e["r_numbers"].split(";") if x]
    regs = [x for x in e["reg_numbers"].split(";") if x]
    dts = [x for x in e["dates"].split(";") if x]
    used = set()
    keep = []
    t_rs, t_gs = P.text_numbers(e["text"]) if hasattr(P, "text_numbers") else (set(), set())
    for r in rows:
        for k_, d_ in (("renewal_date", ""), ("reg", ""), ("label", ""), ("copyright_date", ""), ("heading", ""),
                       ("description", ""), ("claimant_text", ""), ("claimants", [])):
            r.setdefault(k_, d_)
        notes = []
        if r["r"] in t_rs and r["r"] not in want and r["r"] not in used:
            v, ch = r["r"], False          # implied by a printed range or list ("R56248-56251, 56246-56247")
            stats["R from a printed range/list kept"] += 1
        else:
            v, ch = reconcile(r["r"], want, used)
        if ch is None:
            stats["R from text not in resolved data (dropped)"] += 1
            continue
        if ch:
            notes.append(f"R {r['r']} in the text read as {v}")
        r["r"] = v
        used.add(v)
        if r["reg"] and regs and r["reg"] not in regs and r["reg"] not in t_gs:
            v2, ch2 = reconcile(r["reg"], regs, set())
            if ch2:
                notes.append(f"reg. {r['reg']} in the text read as {v2}")
                r["reg"] = v2
        cat = int(e["year"])
        def fits(f, d):
            if not re.fullmatch(r"\d{1,2}[A-Z][a-z]{2}\d{2}", d or ""):
                return False
            y = 1900 + int(d[-2:])
            return abs(y - cat) <= 1 if f == "renewal_date" else 26 <= cat - y <= 30
        for f in ("copyright_date", "renewal_date"):
            if r[f] and dts and r[f] not in dts:
                v3, ch3 = reconcile(r[f], dts, set())
                if ch3 and fits(f, r[f]) and not fits(f, v3):
                    notes.append(f"{f.replace('_', ' ')}: kept {r[f]} as printed; the reading {v3} doesn't fit the catalog year")
                    stats[f + " kept as printed (fits the year)"] += 1
                    continue
                if ch3:
                    notes.append(f"{f.replace('_', ' ')} {r[f]} in the text read as {v3}")
                    r[f] = v3
        if r.get("joined"):
            notes.append("entry continued from the column or page before")
        r["notes"] = notes
        keep.append(r)
    for w in want:
        if w not in used:
            keep.append({"r": w, "renewal_date": "", "reg": "", "label": "", "copyright_date": "", "heading": "",
                         "description": "", "claimant_text": "", "claimants": [], "parse": "number only",
                         "notes": ["renewal number found, but not its entry text"]})
    # carry a periodical's / series' title and owner over to the issues listed under it
    src = e["source"]
    for r in keep:
        if r["heading"] and r["claimants"] and r["parse"] in ("full", "partial") and \
                r["claimant_text"] and re.search(r"\((?:PCW|PWH|PCB|PPW)\)", r["claimant_text"]) and \
                e["class"] in ("periodicals", "14A_nonmusic", "film", "serials", "drama", "performing_arts"):
            ctx[src] = (r["heading"], r["claimants"], r["claimant_text"])
        if r["parse"] in ("full", "partial") and not r["heading"] and ISSUE.match(r["description"] or "") and src in ctx:
            h, c, ct = ctx[src]
            r["heading"] = h
            r["notes"].append("title carried over from the heading above")
            if not r["claimants"]:
                r["claimants"], r["claimant_text"] = c, ct
                r["notes"].append("owner carried over from the heading above")
                if r["renewal_date"] and (r["reg"] or r["label"]) and r["copyright_date"]:
                    r["parse"] = "full"
        if e["class"] in ("periodicals", "serials") and r["parse"] == "partial" and not r["claimants"] \
                and r["renewal_date"] and r["reg"] and r["copyright_date"]:
            r["parse"] = "full"      # issues often name no claimant: the owner is in a heading we can't see
            r["notes"].append("no claimant printed with the issue")
        r["e"] = e
        rows_all.append(r)

# one row per renewal number: keep the best parse
best = {}
dups = collections.Counter()
for r in rows_all:
    k = r["r"]
    if k in best:
        dups[(best[k]["parse"], r["parse"])] += 1
        if RANK[r["parse"]] < RANK[best[k]["parse"]] or (RANK[r["parse"]] == RANK[best[k]["parse"]]
                and best[k]["e"]["copy"] != "main" and r["e"]["copy"] == "main"):
            best[k] = r
    else:
        best[k] = r
print(stats)
print("rows", len(rows_all), "distinct R", len(best), "duplicates", sum(dups.values()), dups.most_common(5))
pickle.dump(best, open("/tmp/best.pkl", "wb"))
c = collections.Counter(r["parse"] for r in best.values())
print(c)
byc = collections.defaultdict(collections.Counter)
for r in best.values():
    cl = {"14B_music": "music"}.get(r["e"]["class"], r["e"]["class"])
    byc[(cl, r["e"]["year"][:3])][r["parse"]] += 1
for k in sorted(byc):
    cc_ = byc[k]; n = sum(cc_.values())
    print(k, n, {a: f"{100 * b / n:.0f}%" for a, b in sorted(cc_.items())})
