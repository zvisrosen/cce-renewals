"""Vote across every reading we have of a volume, for renewals whose fields are
still borrowed (number found without its entry text).

    python merge_multi_reads.py <repo> --reader NAME=DIR ...

Each --reader names a model family and a folder. A folder may be laid out as the
OCR pipeline writes it (<source>/pages/pNNNN.md), or hold flat .txt files named
either as cce_pull_pages.py names images (matched through pages_borrowed.csv)
or as <source>-pNN.txt. Every reading of a volume is parsed with the entry
parser; a renewal's field is taken when at least two families give the same
value (within a family, variants must agree), subject to the same rules as
merge_page_reads.py: a blank is filled; a value already there is replaced only
if the old one fails the sequence check and the new one passes.
"""
import csv, sys, glob, re, os, bisect, collections, argparse, datetime as dt
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import parse_entries as P
from merge_page_reads import clean

N = lambda t: re.sub(r"[^a-z0-9]", "", (t or "").lower())


def _units(text):
    """each paragraph, each column, then the whole text: the parser misses some
    entries when given many at once, and reads them more cleanly alone"""
    c = clean(text)
    c = re.sub(r"(?m)^--- (?:header|footer) ---\s*$\n?(.*\n?){0,2}?(?=\n\s*\n|---)", "\n", c)
    for x in re.split(r"\n\s*\n", c):
        if re.search(r"R\s?\d{4,6}", x):
            x = re.sub(r"(?<=\d)-\s*\n\s*(?=\d)", "-", x)        # R33542-\n33543
            yield re.sub(r"\s*\n\s*", " ", x)
    cols = [x for x in re.split(r"(?m)^--- (?:column \d+|header|footer) ---\s*$", c) if x.strip()]
    if len(cols) > 1:
        yield from cols
    yield c


def parse_text(text, cls, year):
    out = {}
    rows = []
    for u in _units(text):
        try:
            rows += P.parse_entry({"text": u, "class": cls, "r_numbers": "", "year": year})
        except Exception:
            pass
    for r in rows:
        if re.fullmatch(r"R\d{4,6}", r.get("r") or ""):
            t, s, _ = P.split_desc(r.get("description", ""), cls)
            v = {"reg": P.reg_key(r["reg"]) if r.get("reg") else "", "cd": P.iso(r.get("copyright_date") or ""),
                 "rd": P.iso(r.get("renewal_date") or ""), "title": t, "statement": s, "claim": r.get("claimant_text", "")}
            # 1973- layout: a bare "R619057." line heads each entry, so the same number
            # also parses as an empty entry; keep the fullest reading of each number
            if r["r"] not in out or sum(map(bool, v.values())) > sum(map(bool, out[r["r"]].values())):
                out[r["r"]] = v
    return out


def texts_for(dirpath, source, tags):
    """all page texts of one source in a reader folder, in page order"""
    d = os.path.join(dirpath, source, "pages")
    if os.path.isdir(d):
        return [open(os.path.join(d, f), encoding="utf-8", errors="replace").read() for f in sorted(os.listdir(d)) if f.endswith(".md")]
    out = []
    files = sorted(glob.glob(os.path.join(dirpath, "**", "*.txt"), recursive=True))
    for f in files:
        b = os.path.splitext(os.path.basename(f))[0]
        m = re.fullmatch(r"(.+)-p(\d+)", b)
        if (m and m.group(1) == source) or tags.get(b) == source:
            key = int(m.group(2)) if m else 0
            out.append((key, open(f, encoding="utf-8", errors="replace").read()))
    return [t for _, t in sorted(out, key=lambda x: x[0])]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("repo"); ap.add_argument("--reader", action="append", default=[])
    a = ap.parse_args()
    D = Path(a.repo) / "data"
    readers = collections.defaultdict(list)
    for spec in a.reader:
        name, path = spec.split("=", 1); readers[name].append(path)
    data, cols = {}, None
    for f in sorted(glob.glob(str(D / "renewals" / "*.csv"))):
        rd = csv.DictReader(open(f, encoding="utf-8")); cols = rd.fieldnames; data[Path(f).stem] = list(rd)
    rows = [r for v in data.values() for r in v]
    iso = lambda s: bool(re.fullmatch(r"\d{4}-\d\d-\d\d", s or ""))
    d = dt.date.fromisoformat
    have = {int(r["renewal_key"][1:]): r["renewal_date"] for r in rows if re.fullmatch(r"R\d{4,6}", r["renewal_key"])}
    ks = sorted(have)
    regs = collections.defaultdict(list)
    for r in rows:
        m = re.fullmatch(r"([A-Z]+)(\d+)", r["reg_key"] or "")
        if m and iso(r["reg_date"]) and "not its entry text" not in r["notes"]:
            regs[(m.group(1), r["reg_date"])].append(int(m.group(2)))
    def reg_ok(reg, cd):
        m = re.fullmatch(r"([A-Z]+)(\d+)", reg or "")
        if not m or not iso(cd):
            return False
        near = [x for k in range(-4, 5) for x in regs.get((m.group(1), str(d(cd) + dt.timedelta(days=k))), [])]
        return bool(near) and min(near) - 1500 <= int(m.group(2)) <= max(near) + 1500
    def rd_ok(key, v, tol=3):
        if not iso(v):
            return False
        n = int(key[1:]); i = bisect.bisect_left(ks, n)
        nb = [have[ks[j]] for j in range(max(0, i - 6), min(len(ks), i + 7)) if ks[j] != n and iso(have[ks[j]])]
        return bool(nb) and min(abs((d(v) - d(x)).days) for x in nb) <= tol
    cd_ok = lambda v, y: iso(v) and 26 <= int(y) - int(v[:4]) <= 30
    tags = {}
    for p in csv.DictReader(open(D / "pages_borrowed.csv", encoding="utf-8")):
        tags[f"{p['catalog_year']}_{p['half']}_{p['class']}_p{p['printed_page']}_{p['scan_leaf'].replace(' ', '')}"] = p["image_folder"]
    todo = collections.defaultdict(list)
    for r in rows:
        if "not its entry text" in r["notes"] and re.fullmatch(r"R\d{4,6}", r["renewal_key"]):
            todo[r["source"]].append(r)
    st = collections.Counter(); flags = []
    for source, lst in todo.items():
        cls = lst[0]["class"] if lst[0]["class"] in ("music", "periodicals", "drama", "film", "maps", "art", "prints") else "books"
        year = lst[0]["catalog_year"]
        fam = {}
        for name, paths in readers.items():
            variants = []
            for pth in paths:
                tx = texts_for(pth, source, tags)
                if tx:
                    merged = {}
                    for t in tx:                    # page by page: the parser is slow on a whole volume
                        for k, v in parse_text(t, cls, year).items():
                            merged.setdefault(k, v)
                    variants.append(merged)
            if variants:
                fam[name] = variants
        if len(fam) < 2:
            st["volume read by fewer than two families"] += len(lst); continue
        for r in lst:
            key = r["renewal_key"]
            votes = collections.defaultdict(collections.Counter)    # field -> value -> families
            seen = 0
            for name, variants in fam.items():
                got = [v[key] for v in variants if key in v]
                if not got:
                    continue
                seen += 1
                for f in ("reg", "cd", "rd"):
                    vals = {g[f] for g in got if g[f]}
                    if len(vals) == 1:
                        votes[f][vals.pop()] += 1
                tvals = {N(g["title"])[:10]: g for g in got if N(g["title"])}
                if len(tvals) == 1:
                    k, g = next(iter(tvals.items()))
                    votes["title"][k] += 1; votes.setdefault("_t", {})[k] = g
            single = seen < 2
            top = {f: c.most_common(1)[0] for f, c in votes.items() if f != "_t" and c}
            new = {}
            def agreed(f):
                if f in top and top[f][1] >= 2 and (len(votes[f]) == 1 or votes[f].most_common(2)[1][1] < top[f][1]):
                    return top[f][0]
                return None
            rd, cd, reg, tk = agreed("rd"), agreed("cd"), agreed("reg"), agreed("title")
            # a field only one reading gives (or the readings split on) may fill a
            # blank, if exactly one candidate passes the strict check
            def lone(f, ok):
                c = [v for v in votes.get(f, {}) if ok(v)]
                return c[0] if len(c) == 1 else None
            used_lone = False
            if not rd and not r["renewal_date"]:
                rd = lone("rd", lambda v: rd_ok(key, v)); used_lone |= bool(rd)
            if not cd and not r["reg_date"]:
                cd = lone("cd", lambda v: cd_ok(v, year)); used_lone |= bool(cd)
            if not reg and not r["reg_key"]:
                reg = lone("reg", lambda v: reg_ok(v, cd or r["reg_date"])); used_lone |= bool(reg)
            if rd and rd != r["renewal_date"] and (not r["renewal_date"] or not rd_ok(key, r["renewal_date"])) and rd_ok(key, rd, 31):
                new["renewal_date"], new["renewal_year"] = rd, rd[:4]
            if cd and cd != r["reg_date"] and (not r["reg_date"] or not cd_ok(r["reg_date"], year)) and cd_ok(cd, year):
                new["reg_date"], new["reg_year"] = cd, cd[:4]
            if reg and not r["reg_key"] and reg_ok(reg, cd or r["reg_date"]):
                new["reg_key"] = reg       # an existing registration is never replaced here: runs pair them too easily
            # titles: the readings often carry the end of the entry before (a place, a
            # date) at the front, so only a blank or garbled title is replaced
            garbled = lambda t: not t.strip() or sum(ch.isalnum() or ch in " ,.-;:'()" for ch in t) < 0.85 * len(t)
            junk = lambda t: garbled(t) or "---" in t or re.match(r"^[A-Z]{1,2}\d{4}|^[A-Z][a-z]+( [A-Z][a-z]+)*, ?[A-Z]\.", t) or re.search(r"\b(Cc|C)\b [A-Z]{3,}", t) or re.match(r"^([a-z]|\d{1,2}[A-Z][a-z]{2}\d{2}|[A-Z][a-z]+(,? [A-Z][a-z.]+)*\. [A-Z]{2})", t)
            numeric = lambda t: not re.search(r"[A-Za-z]{4}", t)
            if (tk and tk != N(r["title"])[:10] and (garbled(r["title"]) or votes["title"][tk] >= 2)
                    and not (r["title"].strip() and numeric(r["title"]) and not garbled(r["title"]))):
                g = votes["_t"][tk]
                if not junk(g["title"]):
                    new["title"] = g["title"]; new["statement"] = g["statement"] or r["statement"]
            if "title" not in new and not r["title"].strip() and len(votes.get("title", {})) == 1:
                g = votes["_t"][next(iter(votes["title"]))]
                if not junk(g["title"]):
                    new["title"] = g["title"]; new["statement"] = g["statement"] or r["statement"]; used_lone = True
            confirmed = sum(1 for f, v in (("rd", r["renewal_date"]), ("cd", r["reg_date"]), ("reg", r["reg_key"])) if v and agreed(f) == v) + (tk == N(r["title"])[:10] and bool(tk))
            if not new and not confirmed:
                st["found by one reading only, nothing usable" if single else "no two families agree"] += 1; continue
            if single or used_lone:
                st["used a single reading that passes the checks"] += 1
            for f in ("title", "reg_key", "reg_date", "renewal_date"):
                if f in new and new[f] != r[f]:
                    st[f"changed: {f}"] += 1
            r.update(new)
            r["notes"] = r["notes"].replace("renewal number found, but not its entry text",
                                            "renewal number first found without its entry text; entry text since checked against " + str(seen) + " readings of the page"
                                            + ("" if not (single or used_lone) else " (some fields from one reading, checked against the numbering)"))
            st["updated or confirmed"] += 1
    for y in data:
        with open(D / "renewals" / f"{y}.csv", "w", encoding="utf-8", newline="") as fh:
            w = csv.DictWriter(fh, cols); w.writeheader(); w.writerows(data[y])
    print(dict(st))


if __name__ == "__main__":
    main()
