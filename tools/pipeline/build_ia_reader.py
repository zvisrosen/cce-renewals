"""Lay out the Internet Archive's OCR as a reader for alt_parse.py / ia_missing.py.

Maps each source's scan leaves (n0926) to IA page indices by matching renewal
numbers, and writes /tmp/ia_reader/<source>/pages.jsonl + pages/pNNNN.md for
every leaf from the first to the last leaf we have for that source.
"""
import sys, pickle, re, json, gzip, os, collections
best = pickle.load(open("/tmp/best.pkl", "rb"))
IA = sys.argv[1]; OUT = "/tmp/ia_reader"
by_src = collections.defaultdict(list)
for k, r in best.items():
    e = r["e"]
    m = re.fullmatch(r"n(\d+)", e.get("scan", ""))
    if m:
        by_src[e["source"]].append((int(m.group(1)), k))
stat = collections.Counter()
for src, lst in by_src.items():
    item = src.split("_", 3)[3] if src.count("_") >= 3 else ""
    f = os.path.join(IA, item + ".json.gz")
    if not os.path.exists(f):
        stat["no IA file"] += 1; continue
    pages = json.load(gzip.open(f))["pages"]
    nums = [set(re.findall(r"\d{5,6}", re.sub(r"(?<=\d)[ ,.](?=\d)", "", p or ""))) for p in pages]
    offs = collections.Counter()
    for leaf, k in lst[::max(1, len(lst) // 300)]:
        d = k[1:]
        for i in range(max(0, leaf - 30), min(len(pages), leaf + 30)):
            if d in nums[i]:
                offs[i - leaf] += 1
    if not offs:
        stat["no offset"] += 1; continue
    off, n = offs.most_common(1)[0]
    if n < 5:
        stat["weak offset"] += 1; continue
    lo, hi = min(l for l, _ in lst), max(l for l, _ in lst)
    d = os.path.join(OUT, src); os.makedirs(os.path.join(d, "pages"), exist_ok=True)
    with open(os.path.join(d, "pages.jsonl"), "w", encoding="utf-8") as fh:
        for leaf in range(lo, hi + 1):
            i = leaf + off
            if 0 <= i < len(pages):
                open(os.path.join(d, "pages", f"p{leaf:04d}.md"), "w", encoding="utf-8").write(pages[i] or "")
                fh.write(json.dumps({"index": leaf, "source": src, "scan": f"n{leaf:04d}", "done": True}) + "\n")
    stat["sources"] += 1
print(dict(stat))
