"""Recover periodical renewals that are in the Internet Archive's OCR but not in
the dataset: issue tables read across the columns, and issue runs under a
heading on pages we otherwise have.

    python ia_periodicals.py <repo> <ia_ocr dir>   (after add_vision_new.py)

Issue-table lines ("33616. © 6Feb50; B230653. 33658. © 20Mar50; B237368. ...
12Oct77; R672963. 13Oct77; R673005. ...") are split into their column
entries and paired in order. Everything else is read with the entry parser.
A renewal is added only if its number is new, its renewal date sits where its
neighbours in the numbering are, its © date is about 28 years before the
catalog year, and its registration is a B number. Heading and claimant come
from the nearest renewal in the same section.
"""
import csv, re, sys, os, glob, json, gzip, bisect, collections
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import parse_entries as P
from merge_stanford import persons, num

FIXD = str.maketrans({"t": "1", "T": "1", "I": "1", "l": "1", "V": "1", "W": "1", "S": "5", "O": "0", "o": "0", "Z": "2"})
DATE = r"([0-9tTIlVWSZ]{1,2}\s?[A-Za-z0-9.]{3,4}\s?\d{2})"
TRIPLE = re.compile(r"(\d{5})[.\-]\s*\S{0,2}\s*" + DATE + r"[;:]\s*[B83]\s?(\d{6})\b")
PAIR = re.compile(r"(?<!\S)(\S{4,9})[;:]\s*[R8&]\s?([0-9OC]{6})(?![0-9])")
ISSUE = re.compile(r"(?<!\S)(\d{5,6})[.\-]\s")


def table_line(line, yy):
    """Split one line of an issue table into (issue, © date, reg, renewal date, R).
    Left: one chunk per issue number; right: one (date; R) pair per column,
    found as the first pair whose date carries the catalog year. Columns are
    paired in order, and only when the two sides have the same count."""
    pairs = [m for m in PAIR.finditer(line)]
    right = next((i for i, m in enumerate(pairs) if re.sub(r"[^0-9?]", "", m.group(1)).replace("?", yy[-1]).endswith(yy)), None)
    if right is None:
        return []
    cut = pairs[right].start()
    left, rp = line[:cut], pairs[right:]
    iss = list(ISSUE.finditer(left))
    if not iss or len(iss) != len(rp):
        return []
    out = []
    for k, m in enumerate(iss):
        chunk = left[m.end(): iss[k + 1].start() if k + 1 < len(iss) else len(left)]
        b = re.search(r"[B835]?\s?(\d[\d ]{4,7}\d)\W*$", chunk.strip())
        reg = re.sub(r"\s", "", b.group(1)) if b else ""
        if len(reg) == 7 and reg[0] in "835":
            reg = reg[1:]
        dm = re.search(r"(\S{4,9})[;:]", chunk)
        out.append((m.group(1), dm.group(1) if dm else "", reg if len(reg) <= 6 else "", rp[k].group(1), rp[k].group(2).replace("O", "0").replace("C", "0")))
    return out
MON = {m: i for i, m in enumerate("Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split(), 1)}


def table_rdate(s, year, prev):
    """Renewal date in an issue table: the year is the catalog year, so read
    only day and month; an unreadable day falls back to the entry above
    when that entry is in the same month."""
    for k, v in ALIAS.items():
        s = s.replace(k, v)
    m = re.match(r"(\S{0,2}?)\s?(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)", s, re.I)
    if not m:
        return prev
    mon = MON[m.group(2).capitalize()]
    raw = m.group(1)
    d = raw.translate(str.maketrans("tTIlWVSOZ", "111111502"))
    if len(raw) == 1 and not raw.isdigit():
        d = ""
    if not d.isdigit() or not 1 <= int(d) <= 31:
        return prev if prev and int(prev[5:7]) == mon else ""
    return f"{year}-{mon:02d}-{int(d):02d}"


ALIAS = {"0ct": "Oct", "3u1": "Jul", "Ju1": "Jul", "3ul": "Jul", "3un": "Jun", "cun": "Jun", "Jum": "Jun", "Peb": "Feb", "Ray": "May",
         "Mav": "May", "Wov": "Nov", "Dee": "Dec", "Auag": "Aug", "hug": "Aug", "Aup": "Aug", "Macr": "Mar"}


def fixdate(s):
    """An OCR'd catalog date such as 11PFeb50 or 133un50 -> ISO, or ''."""
    s = s.strip().rstrip(".?")
    for k, v in ALIAS.items():
        s = s.replace(k, v)
    m = re.search(r"(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)", s)
    if not m:
        return ""
    d = re.sub(r"[^0-9]", "", s[:m.start()].translate(FIXD))[-2:]
    y = re.sub(r"[^0-9]", "", s[m.end():].translate(FIXD))[:2]
    if not d or len(y) != 2 or not 1 <= int(d) <= 31:
        return ""
    return f"19{y}-{MON[m.group(1)]:02d}-{int(d):02d}"


def main(repo, iadir):
    D = Path(repo) / "data"
    data, cols = {}, None
    for f in sorted(glob.glob(str(D / "renewals" / "*.csv"))):
        rd = csv.DictReader(open(f, encoding="utf-8")); cols = rd.fieldnames; data[Path(f).stem] = list(rd)
    allr = {r["renewal_key"]: r for v in data.values() for r in v}
    have = {int(k[1:]): r["renewal_date"] for k, r in allr.items() if re.fullmatch(r"R\d{1,6}", k)}
    ks = sorted(have); m12 = lambda x: int(x[:4]) * 12 + int(x[5:7])
    def fits(n, iso):
        i = bisect.bisect_left(ks, n)
        nb = [have[ks[j]] for j in range(max(0, i - 5), min(len(ks), i + 5)) if re.fullmatch(r"\d{4}-\d\d-\d\d", have[ks[j]] or "")]
        if not re.fullmatch(r"\d{4}-\d\d-\d\d", iso or ""):
            return False
        return bool(nb) and min(abs(m12(iso) - m12(x)) for x in nb) <= 1
    def neighbour(n, source):
        for d in range(1, 40):
            for k in (f"R{n - d}", f"R{n + d}"):
                r = allr.get(k)
                if r and r["source"] == source:
                    return r
        return None
    secs = collections.defaultdict(set)
    for r in allr.values():
        if r["catalog_volume"] == "periodicals" and r["source"].count("_") >= 3:
            secs[r["source"]].add(r["renewal_key"])
    add, st = [], collections.Counter(); new_claim = []
    for src, keys in sorted(secs.items()):
        p = os.path.join(iadir, src.split("_", 3)[3] + ".json.gz")
        if not os.path.exists(p):
            continue
        pages = json.load(gzip.open(p))["pages"]
        idx = [i for i, t in enumerate(pages) if t and sum(("R" + k) in keys for k in re.findall(r"R(\d{5,6})", t)) >= 3]
        if not idx:
            continue
        year = next(iter(allr[k] for k in keys))["catalog_year"]
        item = src.split("_", 3)[3]
        offs = collections.Counter()
        for k in keys:
            r = allr[k]; m = re.search(r"/page/n(\d+)", r["link"])
            if m and r["printed_page"].isdigit():
                offs[int(r["printed_page"]) - int(m.group(1))] += 1
        off = offs.most_common(1)[0][0] if offs else None
        # the IA OCR's page index is not the scan leaf in our links: find the shift
        dl = collections.Counter()
        for i in idx:
            for k in set(re.findall(r"R(\d{5,6})", pages[i])):
                m = re.search(r"/page/n(\d+)", allr.get("R" + k, {}).get("link", "")) if "R" + k in keys else None
                if m:
                    dl[int(m.group(1)) - i] += 1
        shift = dl.most_common(1)[0][0] if dl else 0
        def page_of(i):
            """printed page and scan leaf of IA page i, from renewals already placed on it or nearby"""
            for d in (0, -1, 1, -2, 2, -3, 3):
                c = collections.Counter()
                for k in set(re.findall(r"R(\d{5,6})", pages[i + d] if 0 <= i + d < len(pages) else "")):
                    r = allr.get("R" + k)
                    if r and r["source"] == src and r["printed_page"].isdigit():
                        m = re.search(r"/page/n(\d+)", r["link"])
                        if m:
                            c[(int(r["printed_page"]) - d, int(m.group(1)) - d)] += 1
                if c and c.most_common(1)[0][1] >= 2:
                    return c.most_common(1)[0][0]
            return (i + shift + off if off is not None else None, i + shift)
        for i in range(min(idx), max(idx) + 1):
            t = pages[i] or ""
            hits = collections.Counter(s2 for s2, k2 in secs.items() if s2.split("_", 3)[3] == item
                                       for k in re.findall(r"R(\d{5,6})", t) if "R" + k in k2)
            if hits and hits.most_common(1)[0][0] != src:
                continue
            units = []; prevd = {}
            for line in t.split("\n"):
                for col, (iss, cd, reg, rdt, rn) in enumerate(table_line(line, year[2:])):
                    rdt = prevd[col] = table_rdate(rdt, year, prevd.get(col, ""))
                    units.append({"r": "R" + rn, "reg": "B" + reg if reg else "", "cd": fixdate(cd), "rd": rdt,
                                  "title": iss, "heading": "", "claim": "", "kind": "issue table"})
            # a daily's © date with an unreadable day: count days from a readable issue
            known = {int(u["title"]): u["cd"] for u in units if u["kind"] == "issue table" and u["cd"]}
            import datetime as _dt
            for u in units:
                if u["kind"] == "issue table" and not u["cd"]:
                    n = int(u["title"])
                    near = sorted((abs(k - n), k) for k in known if abs(k - n) <= 10)
                    ok = [k for _, k in near[:3]]
                    if len(ok) >= 2 and all((_dt.date.fromisoformat(known[a]) - _dt.date.fromisoformat(known[ok[0]])).days == a - ok[0] for a in ok):
                        u["cd"] = str(_dt.date.fromisoformat(known[ok[0]]) + _dt.timedelta(days=n - ok[0]))
                        u["kind_note"] = "© date counted from the neighbouring issues"
            got = {u["r"] for u in units}
            if True:  # ordinary entries on the same page, besides any issue table
                for r in P.parse_entry({"text": t, "class": "periodicals", "r_numbers": "", "year": year}):
                    if r["r"] in got:
                        continue
                    units.append({"r": r["r"], "reg": P.reg_key(r["reg"]) if r.get("reg") else "", "cd": P.iso(r.get("copyright_date") or ""),
                                  "rd": P.iso(r.get("renewal_date") or ""), "title": P.split_desc(r.get("description", ""), "periodicals")[0],
                                  "heading": r.get("heading", ""), "claim": r.get("claimant_text", ""), "kind": "entry"})
            for u in units:
                m = re.fullmatch(r"R(\d{5,6})", u["r"] or "")
                if not m:
                    continue
                n = int(m.group(1))
                if n in have:
                    continue
                if not fits(n, u["rd"]):
                    st["date out of sequence"] += 1
                    continue
                if u["rd"][:4] != year:
                    st["renewal year is not the catalog year"] += 1; continue
                if not (u["cd"] and 27 <= int(year) - int(u["cd"][:4]) <= 29 and re.fullmatch(r"B\d{4,6}", u["reg"] or "")):
                    st["© date or registration implausible"] += 1; continue
                nb = neighbour(n, src)
                if u["kind"] == "issue table":
                    u["heading"] = u["heading"] or ""; u["claim"] = ""
                row = {c: "" for c in cols}
                row.update({"renewal_key": f"R{n}", "renewal_date": u["rd"], "renewal_year": u["rd"][:4], "reg_key": u["reg"],
                            "reg_date": u["cd"], "reg_year": u["cd"][:4], "class_1909": "B", "class": "periodicals",
                            "catalog_volume": "periodicals", "title": u["title"],
                            "heading": u["heading"] or (nb["heading"] if nb and u["kind"] != "issue table" else ""),
                            "claimant_text": u["claim"] or (nb["claimant_text"] if nb and u["kind"] != "issue table" else ""),
                            "claimants": "" , "catalog_year": year, "catalog_half": src.split("_")[1],
                            "source": src, "printed_page": str(page_of(i)[0] or ""),
                            "link": f"https://archive.org/details/{item}/page/n{page_of(i)[1]}/mode/1up",
                            "notes": f"from the Internet Archive's OCR ({u['kind']}); heading and claimant from the neighbouring renewal" if not u["heading"] else "from the Internet Archive's OCR"})
                cl = P.claimants(row["claimant_text"]) if row["claimant_text"] else []
                row["claimants"] = "; ".join(x for x, c, w in cl); row["claimant_codes"] = "; ".join(c + (f" of {w}" if w else "") for x, c, w in cl)
                row["parse"] = "full" if cl else "partial"
                add.append(row); have[n] = u["rd"]; ks = sorted(have); allr[row["renewal_key"]] = row
                for x, c, w in cl:
                    for pp in persons(x):
                        new_claim.append([row["renewal_key"], year, pp, x, c, P.CODES.get(c, ""), w])
                st[f"added ({u['kind']})"] += 1
    for row in add:
        data[row["catalog_year"]].append(row)
    # Bare issue-number rows (a daily's issue table) carry no heading of their own;
    # give them the heading and claimant of the nearest headed issue in the same table.
    fill = 0; odd = set()
    # issue tables are dailies; a heading that is not a newspaper's is a parse error
    # upstream (e.g. 1963's Herald Tribune issues under NATIONAL GEOGRAPHIC), so don't spread it
    PAPER = re.compile(r"TIMES|TRIBUNE|HERALD|NEWS|POST|SUN\b|JOURNAL|WORLD|DAILY|STAR|EAGLE|INQUIRER|GAZETTE|CHRONICLE|BULLETIN|REGISTER|ENQUIRER|LEDGER|GLOBE|PRESS", re.I)
    bysrc = collections.defaultdict(list)
    for v in data.values():
        for r in v:
            m = re.fullmatch(r"\W*(\d{5})\W*", r["title"])
            if r["catalog_volume"] == "periodicals" and m:
                bysrc[r["source"]].append((int(m.group(1)), r))
    for src, lst in bysrc.items():
        ok = lambda r: (r["heading"].strip() and not r["heading"].startswith("©") and " SEE " not in r["heading"]
                        and re.search(r"\(P[A-Z]{1,3}", r["claimant_text"]))
        headed = sorted(((n, r) for n, r in lst if ok(r)), key=lambda x: x[0])
        nums = [n for n, _ in headed]
        norm = lambda h: re.sub(r"[^a-z]", "", re.sub(r"\s*©.*", "", h.lower()).replace("the", ""))
        for n, r in lst:
            if r["heading"].strip() and not r["heading"].startswith("©") and " SEE " not in r["heading"]:
                continue
            lo, hi = bisect.bisect_left(nums, n - 300), bisect.bisect_right(nums, n + 300)
            near = [h for _, h in headed[lo:hi]]
            votes = collections.Counter(norm(h["heading"]) for h in near)
            if not votes:
                continue
            top, c = votes.most_common(1)[0]
            if c < 2 or c < 0.6 * len(near):
                continue
            h = min((x for x in headed[lo:hi] if norm(x[1]["heading"]) == top), key=lambda x: abs(x[0] - n))[1]
            if not PAPER.search(h["heading"]):
                odd.add(h["heading"][:60]); continue
            r["heading"] = re.sub(r"\s*©.*", "", h["heading"]).strip()
            if not r["claimant_text"].strip():
                r["claimant_text"], r["claimants"], r["claimant_codes"] = h["claimant_text"], h["claimants"], h["claimant_codes"]
            r["notes"] = (r["notes"] + "; " if r["notes"] else "") + "heading and claimant from the issue table it belongs to"
            fill += 1
    st["issue rows given their table's heading"] = fill
    if odd:
        print("not spread (heading doesn't look like a newspaper):", sorted(odd))
    for y in data:
        data[y].sort(key=lambda r: num(r["renewal_key"]))
        with open(D / "renewals" / f"{y}.csv", "w", encoding="utf-8", newline="") as fh:
            w = csv.DictWriter(fh, cols); w.writeheader(); w.writerows(data[y])
    with open(D / "claimants.csv", "a", encoding="utf-8", newline="") as fh:
        csv.writer(fh).writerows(new_claim)
    rc = list(csv.DictReader(open(D / "rechecks.csv", encoding="utf-8")))
    for row in add:
        rc.append({"priority": "low" if "issue table" in row["notes"] else "medium", "renewal_key": row["renewal_key"], "catalog_year": row["catalog_year"], "catalog_half": row["catalog_half"],
                   "class": "periodicals", "source": row["source"], "printed_page": row["printed_page"], "link": row["link"],
                   "reason": "from IA OCR only", "detail": "check heading and issue against the page"})
    seen = {r["renewal_key"] for r in rc}
    for src, lst in bysrc.items():
        for n, r in lst:
            if r["heading"].strip() and not PAPER.search(r["heading"]) and r["heading"][:60] in odd and r["renewal_key"] not in seen:
                rc.append({"priority": "medium", "renewal_key": r["renewal_key"], "catalog_year": r["catalog_year"], "catalog_half": r["catalog_half"],
                           "class": "periodicals", "source": r["source"], "printed_page": r["printed_page"], "link": r["link"],
                           "reason": "heading looks wrong", "detail": "a daily's issue number filed under a non-newspaper heading"})
    pr = {"high": 0, "medium": 1, "low": 2}; rc.sort(key=lambda r: pr.get(r["priority"], 3))
    with open(D / "rechecks.csv", "w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, list(rc[0].keys())); w.writeheader(); w.writerows(rc)
    print(dict(st)); print(collections.Counter(r["catalog_year"] for r in add).most_common())


if __name__ == "__main__":
    main(*sys.argv[1:3])
