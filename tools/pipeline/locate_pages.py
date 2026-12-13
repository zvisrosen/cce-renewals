"""Find the page each still-borrowed renewal is printed on, and write
data/pages_borrowed.csv in the cce_pull_pages.py format.

    python locate_pages.py <repo>

In volumes printed in renewal-number order (everything but periodicals), a
renewal sits between its neighbours in the numbering, so the page is taken from
the nearest renewals on either side whose own text was read (their links are
reliable); if those two are on different pages, both pages are listed.
Periodicals are printed by title, so there the borrowed row's own link is kept.
"""
import csv, sys, glob, re, bisect, collections
from pathlib import Path


def leaf_of(link):
    m = re.search(r"/page/(n\d+)", link) or re.search(r"#page=(\d+)", link)
    if not m:
        return None
    return m.group(1) if m.group(1).startswith("n") else f"pdf p{m.group(1)}"


def main(repo):
    D = Path(repo) / "data"
    rows = [r for f in glob.glob(str(D / "renewals" / "*.csv")) for r in csv.DictReader(open(f, encoding="utf-8"))]
    num = lambda k: int(k[1:]) if re.fullmatch(r"R\d{4,6}", k) else None
    good = collections.defaultdict(list)
    for r in rows:
        if num(r["renewal_key"]) and "not its entry text" not in r["notes"] and leaf_of(r["link"]):
            good[r["source"]].append((num(r["renewal_key"]), leaf_of(r["link"]), r["printed_page"]))
    for v in good.values():
        v.sort()
    out = collections.OrderedDict(); st = collections.Counter()
    for r in rows:
        if "not its entry text" not in r["notes"] or not num(r["renewal_key"]):
            continue
        n = num(r["renewal_key"])
        leaves = []
        if r["class"] != "periodicals" and int(r["catalog_year"]) >= 1973 and good.get(r["source"]):
            # from 1973 every class but periodicals is printed in renewal-number order
            g = good[r["source"]]; i = bisect.bisect_left(g, (n, "", ""))
            nb = [g[j] for j in (i - 1, i) if 0 <= j < len(g) and abs(g[j][0] - n) < 500]
            if nb:
                pos = lambda l: int(re.sub(r"\D", "", l))
                kind = "n" if nb[0][1].startswith("n") else "pdf p"
                lo, hi = min(pos(x[1]) for x in nb), max(pos(x[1]) for x in nb)
                pp0 = int(nb[0][2]) - (pos(nb[0][1]) - lo) if nb[0][2].isdigit() else None
                if hi - lo <= 5:
                    for k in range(lo, hi + 1):
                        leaves.append((f"{kind}{k}", str(pp0 + k - lo) if pp0 else ""))
                    st["placed between its neighbours"] += 1
        if not leaves and leaf_of(r["link"]):
            leaves = [(leaf_of(r["link"]), r["printed_page"])]; st["own link"] += 1
        for leaf, pp in leaves:
            k = (r["source"], leaf)
            o = out.setdefault(k, {"catalog_year": r["catalog_year"], "half": r["catalog_half"], "class": r["class"].split(" ")[0],
                                   "printed_page": pp, "image_folder": r["source"], "scan_leaf": leaf, "renewals": []})
            o["renewals"].append(r["renewal_key"])
    pages = sorted(out.values(), key=lambda p: -len(p["renewals"]))
    for i, p in enumerate(pages, 1):
        p["batch"] = (i - 1) // 100 + 1; p["count"] = len(p["renewals"]); p["renewals"] = " ".join(p["renewals"])
    f = ["batch", "catalog_year", "half", "class", "printed_page", "image_folder", "scan_leaf", "count", "renewals"]
    with open(D / "pages_borrowed.csv", "w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, f); w.writeheader(); w.writerows(pages)
    print(dict(st), "pages:", len(pages))


if __name__ == "__main__":
    main(sys.argv[1])
