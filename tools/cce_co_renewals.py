#!/usr/bin/env python3
"""
cce_co_renewals.py - convert the Copyright Office's bulk renewal data (renewals
registered 1978 to the present, "renewal_YYYY_MM.csv") into flat tables that use
the same keys as the 1947-1977 CCE renewal data.

The Office's file is MARC broken into one row per subfield:
    record_id,tag,subfield,value
    14_1329339,017,a,RE0000930424 /       <- renewal number
    14_1329339,017,d,2006-06-20           <- renewal date
    14_1329339,017,i,Renewal registration for:
    14_1329339,017,a,H00000063827 /       <- original registration renewed
    14_1329339,008,NA,080112e19760227xx   <- positions 7-14: date of the original
    14_1329339,917,s,H                    <- 1909 Act class of the original (A-N)
    14_1329339,700,a,"Peterson, Lee A."  / 700,e,claimant   (names, with role)
Rows of one record are contiguous. Repeated fields (several 700s) are told apart
only by order: a new $a starts a new name; $d and $e belong to the name before.

Output (in --out, default: next to the input):
    co_renewals.csv        one row per renewal
    co_renewal_names.csv   one row per name (record, tag, role, name, dates)
    co_renewal_problems.csv  records with something that didn't parse
With --cce cce_renewals_entries.csv, also:
    co_cce_links.csv       registrations renewed in both datasets

Keys shared with the CCE data:
    reg_key      original registration, prefix + number without padding.
                 Numbers were restarted several times, so join on reg_key AND reg_year
                 (allowing a year either way):
                 "EFO000088493" -> "EFO88493", "Du64871" -> "DU64871".
                 The CCE prints the same numbers as "EFO88493", "DU64871".
    renewal_key  "RE0000930424" -> "RE930424" (the CCE 1947-77 series is "R123456")
    class        the original's 1909 Act class, with the same labels as the CCE
                 data (music, drama, film, maps, art, prints, periodicals, books)

Usage:
    python cce_co_renewals.py renewal_2026_01.zip
    python cce_co_renewals.py renewal_2026_01.csv --out F:\\Downloads\\co --cce cce_renewals_entries.csv
Needs only the Python standard library.
"""
import argparse
import csv
import io
import re
import sys
import zipfile
from collections import Counter, defaultdict
from pathlib import Path

csv.field_size_limit(10_000_000)

# 917 $s: class of the original registration under the 1909 Act
CLASS_1909 = {
    "A": ("books", "Books"),
    "B": ("periodicals", "Periodicals and contributions"),
    "C": ("lectures", "Lectures, sermons, addresses"),
    "D": ("drama", "Dramatic and dramatico-musical compositions"),
    "E": ("music", "Musical compositions"),
    "F": ("maps", "Maps"),
    "G": ("art", "Works of art"),
    "H": ("art", "Reproductions of works of art"),
    "I": ("art", "Drawings or plastic works of a scientific or technical character"),
    "J": ("art", "Photographs"),
    "K": ("prints", "Prints, pictorial illustrations, commercial prints and labels"),
    "L": ("film", "Motion-picture photoplays"),
    "M": ("film", "Motion pictures other than photoplays"),
    "N": ("sound_recordings", "Sound recordings"),
    "U": ("ucc", "Foreign works (UCC / ad interim)"),
    "X": ("not_registered", "Not registered (addendum under PL 102-307 etc.)"),
}

REG_RE = re.compile(r"^([A-Z]+?)-?0*(\d+)(?![\d-])")
UCC = re.compile(r"(?i)^\s*u\.?\s*c\.?\s*c\.?\b")
NOT_REG = re.compile(r"(?i)^\s*(not\s+reg|addendum|none|unreg)")


def reg_key(raw: str) -> str:
    """'EFO000088493 /' -> 'EFO88493', 'NF-1234.' -> 'NF1234',
    'EU0000123456 (CA/PAu 1-234-567)' -> 'EU123456'. '' if it isn't one."""
    raw = (raw or "").split("(")[0]
    s = re.sub(r"[\s/.;:,]+", "", raw.upper())
    if not s or NOT_REG.match(raw) or UCC.match(raw):
        return ""
    m = REG_RE.match(s)
    return f"{m.group(1)}{int(m.group(2))}" if m else ""


def renewal_key(raw: str) -> str:
    """'RE0000930424 /' or 'RE 000930424' -> 'RE930424'."""
    m = re.match(r"^\s*(RE|R)\s*0*(\d+)", (raw or "").upper())
    return f"{m.group(1)}{int(m.group(2))}" if m else ""


def iso_from_008(v: str) -> str:
    """008 positions 7-14 are yyyymmdd (sometimes with blanks or zeros)."""
    d = (v or "")[7:15]
    m = re.match(r"^(\d{4})(\d{2})?(\d{2})?", d.replace(" ", ""))
    if not m or not (1880 <= int(m.group(1)) <= 2100):
        return ""
    y, mo, da = m.group(1), m.group(2), m.group(3)
    if mo and 1 <= int(mo) <= 12:
        if da and 1 <= int(da) <= 31:
            return f"{y}-{mo}-{da}"
        return f"{y}-{mo}"
    return y


def iso_date(v: str) -> str:
    m = re.match(r"^\s*(\d{4})-(\d{2})[-/](\d{2})", v or "")
    return f"{m.group(1)}-{m.group(2)}-{m.group(3)}" if m else ""


def tidy(s: str) -> str:
    """Strip ISBD punctuation left at the end of MARC subfields ('Title /')."""
    return re.sub(r"[\s/:;,=]+$", "", (s or "").strip()).strip()


NAME_TAGS = {"700": "person", "709": "person_variant", "710": "organization", "719": "organization_variant"}


def parse_record(rid: str, rows: list) -> tuple[dict, list, list]:
    rec = defaultdict(list)
    names = []
    problems = []
    # ---- 017: renewal no., date, then labelled groups of numbers
    mode = "renewal"
    renewals, originals, supplements = [], [], []
    for tag, sf, val in rows:
        if tag != "017":
            continue
        if sf == "i":
            low = val.lower()
            mode = "orig" if "renewal" in low else ("supp" if "suppl" in low else "other")
        elif sf == "a":
            if mode == "renewal":
                renewals.append(val)
            elif mode == "orig":
                originals.append(val)
            elif mode == "supp":
                supplements.append(val)
        elif sf == "d":
            rec["renewal_date"].append(val)
    # ---- names: a new $a starts a name; $d/$e attach to the latest name of that tag
    last = {}
    pending = defaultdict(list)          # an $e that came before its $a
    for tag, sf, val in rows:
        if tag not in NAME_TAGS:
            continue
        if sf == "a":
            n = {"tag": tag, "kind": NAME_TAGS[tag], "name": tidy(val), "dates": "", "roles": list(pending.pop(tag, []))}
            names.append(n)
            last[tag] = n
        elif sf == "d":
            if tag in last:
                last[tag]["dates"] = tidy(val)
        elif sf == "e":
            role = tidy(val).lower()
            if tag in last and role not in last[tag]["roles"]:
                last[tag]["roles"].append(role)
            elif tag not in last:
                pending[tag].append(role)
    for n in names:
        if not n["dates"]:   # "Graham, Martha (1894-1991)" / "Scott, W. Eugene, - 2005"
            m = re.search(r"[,(]\s*((?:\d{4})?\s*-\s*(?:\d{4}(?:/\d)?)?)\s*\)?\s*$", n["name"])
            if m and re.search(r"\d", m.group(1)):
                n["dates"] = m.group(1).replace(" ", "")
                n["name"] = tidy(n["name"][:m.start()])
    # ---- everything else
    f = defaultdict(list)
    for tag, sf, val in rows:
        f[(tag, sf)].append(val)

    def first(tag, sf):
        v = f.get((tag, sf))
        return v[0] if v else ""

    def joined(tag, sf, sep="; "):
        return sep.join(tidy(v) for v in f.get((tag, sf), []) if tidy(v))

    ren_raw = renewals[0] if renewals else first("917", "a")
    rkey = renewal_key(ren_raw) or renewal_key(first("917", "a"))
    okeys = [reg_key(o) for o in originals]
    cls = first("917", "s").strip().upper()
    label, cls_desc = CLASS_1909.get(cls, ("", ""))
    wt = first("917", "b").strip()
    title = " ".join(x for x in (tidy(first("245", "a")), tidy(first("245", "n")), tidy(first("245", "b"))) if x)
    contents = []
    for tag in ("773", "774"):
        contents += [tidy(v) for v in f.get((tag, "t"), [])]
    series = "; ".join(x for x in (joined("440", "a"), joined("440", "p"), joined("440", "v")) if x)
    orig_date = iso_from_008(first("008", "NA"))
    ren_date = iso_date(rec["renewal_date"][0]) if rec["renewal_date"] else ""

    out = {
        "record_id": rid,
        "control_no": first("001", "NA"),
        "renewal_key": rkey,
        "renewal_raw": tidy(ren_raw),
        "renewal_date": ren_date,
        "renewal_year": ren_date[:4],
        "reg_key": ";".join(k for k in okeys if k),
        "reg_raw": ";".join(tidy(o) for o in originals),
        "reg_date": orig_date,
        "reg_year": orig_date[:4],
        "class_1909": cls,
        "class": label,
        "class_desc": cls_desc,
        "work_type": re.sub(r"^[A-Z]\s+", "", wt),
        "published": {"PUB": "published", "UNP": "unpublished", "UNPUB": "unpublished"}.get(first("917", "p").strip(), first("917", "p").strip()),
        "title": title,
        "statement": tidy(first("245", "c")),
        "variant_title": " ".join(x for x in (joined("246", "a"), joined("246", "b")) if x),
        "series": series,
        "contents": "; ".join(c for c in contents if c),
        "authors": "; ".join(n["name"] for n in names if "author" in n["roles"]),
        "claimants": "; ".join(n["name"] for n in names if "claimant" in n["roles"]),
        "names_no_role": "; ".join(n["name"] for n in names if not n["roles"]),
        "claimant_statement": joined("249", "c"),
        "transfer": joined("249", "e"),
        "new_matter": joined("249", "l"),
        "supplemented_by": ";".join(renewal_key(s) or tidy(s) for s in supplements),
        "notes": "; ".join(x for x in (joined("590", "a"), joined("279", "a"), joined("279", "e")) if x),
    }
    # ---- checks
    if not rkey:
        problems.append("no renewal number")
    if not ren_date:
        problems.append("no renewal date")
    if not originals:
        problems.append("no original registration")
    elif not out["reg_key"] and cls != "X" and not any(NOT_REG.match(o) or UCC.match(o) for o in originals):
        problems.append(f"original registration not parsed: {out['reg_raw']}")
    if not orig_date:
        problems.append("no original date")
    elif ren_date and orig_date[:4] > ren_date[:4]:
        problems.append("original dated after renewal")
    if not label:
        problems.append(f"unknown class {cls!r}")
    name_rows = [{"record_id": rid, "renewal_key": rkey, "tag": n["tag"], "kind": n["kind"],
                  "role": ";".join(n["roles"]), "name": n["name"], "dates": n["dates"]} for n in names]
    return out, name_rows, problems


def records(fh):
    r = csv.reader(fh)
    header = next(r)
    if [h.strip().lower() for h in header[:4]] != ["record_id", "tag", "subfield", "value"]:
        sys.exit(f"ERROR: unexpected columns {header}")
    cur, rows = None, []
    for row in r:
        if len(row) < 4:
            continue
        rid, tag, sf, val = row[0], row[1], row[2], ",".join(row[3:])
        if rid != cur:
            if rows:
                yield cur, rows
            cur, rows = rid, []
        rows.append((tag.strip(), sf.strip(), val))
    if rows:
        yield cur, rows


def open_input(path: Path):
    if path.suffix.lower() == ".zip":
        z = zipfile.ZipFile(path)
        name = next(n for n in z.namelist() if n.lower().endswith(".csv"))
        return io.TextIOWrapper(z.open(name), encoding="utf-8", newline="")
    return open(path, encoding="utf-8", newline="")


def cce_years(dates: str) -> list:
    """Years of the dates in a CCE entry ('13Jul50;30Dec77' -> [1950, 1977])."""
    return [1900 + int(m.group(1)) for m in re.finditer(r"[A-Za-z]{3}(\d{2})\b", dates or "")]


def cce_reg_index(path: Path) -> dict:
    """reg_key -> CCE renewals (1947-77) of that registration.

    Accepts the repository's data/renewals folder (or one of its CSVs), or an
    older cce_renewals_entries.csv. Each value is a dict with the copyright
    years ("yrs") used for matching, plus fields to report."""
    files = sorted(path.glob("*.csv")) if path.is_dir() else [path]
    idx = defaultdict(list)
    for f in files:
        with open(f, encoding="utf-8-sig", newline="") as fh:
            for e in csv.DictReader(fh):
                if "renewal_key" in e:            # data/renewals/YYYY.csv
                    k = reg_key(e.get("reg_key") or "")
                    if k and (e.get("reg_year") or "").isdigit():
                        idx[k].append({"yrs": [int(e["reg_year"])], "id": e["renewal_key"],
                                       "r": e["renewal_key"], "dates": e.get("reg_date", ""),
                                       "class": e.get("class", ""),
                                       "text": e.get("title") or e.get("heading") or ""})
                    continue
                cat = int(e["year"]) if (e.get("year") or "").isdigit() else 9999
                # only copyright dates: renewal dates fall within 20 years of the catalog year
                yrs = [y for y in cce_years(e.get("dates", "")) if y <= cat - 20]
                for x in (e.get("reg_numbers") or "").split(";"):
                    k = reg_key(x)
                    if k and yrs:
                        idx[k].append({"yrs": yrs, "id": e.get("entry_id", ""), "r": e.get("r_numbers", ""),
                                       "dates": e.get("dates", ""), "class": e.get("class", ""),
                                       "text": e.get("text", "") or ""})
    return idx


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("input", help="renewal_YYYY_MM.zip or .csv from the Copyright Office")
    ap.add_argument("--out", help="output folder (default: <input name>_parsed next to the input)")
    ap.add_argument("--cce", help="the data/renewals folder of this repository, to list registrations renewed in both")
    ap.add_argument("--limit", type=int, help="stop after N records (for testing)")
    args = ap.parse_args()

    src = Path(args.input)
    out = Path(args.out) if args.out else src.with_name(src.stem + "_parsed")
    out.mkdir(parents=True, exist_ok=True)
    cols = None
    stats = Counter()
    by_class = Counter()
    probs = Counter()
    keys_seen = defaultdict(list)
    with open_input(src) as fh, \
            open(out / "co_renewals.csv", "w", encoding="utf-8", newline="") as fr, \
            open(out / "co_renewal_names.csv", "w", encoding="utf-8", newline="") as fn, \
            open(out / "co_renewal_problems.csv", "w", encoding="utf-8", newline="") as fp:
        wn = csv.DictWriter(fn, ["record_id", "renewal_key", "tag", "kind", "role", "name", "dates"])
        wn.writeheader()
        wp = csv.writer(fp)
        wp.writerow(["record_id", "renewal_key", "problem"])
        wr = None
        for i, (rid, rows) in enumerate(records(fh), 1):
            rec, names, problems = parse_record(rid, rows)
            if wr is None:
                wr = csv.DictWriter(fr, list(rec))
                wr.writeheader()
            wr.writerow(rec)
            wn.writerows(names)
            for p in problems:
                wp.writerow([rid, rec["renewal_key"], p])
                probs[re.sub(r":.*", "", p)] += 1
            stats["records"] += 1
            stats["with title"] += bool(rec["title"])
            by_class[rec["class"] or "?"] += 1
            if rec["renewal_key"]:
                keys_seen[rec["renewal_key"]].append(rid)
            if i % 100000 == 0:
                print(f"  {i:,} records", flush=True)
            if args.limit and i >= args.limit:
                break
        dups = {k: v for k, v in keys_seen.items() if len(v) > 1}
        for k, v in dups.items():
            for rid in v:
                wp.writerow([rid, k, f"renewal number on {len(v)} records"])
        probs["renewal number on several records"] = sum(len(v) for v in dups.values())

    print(f"\nRecords       : {stats['records']:,}  (with a title: {stats['with title']:,})")
    print("By class      : " + ", ".join(f"{k} {n:,}" for k, n in by_class.most_common()))
    print("Problems      : " + (", ".join(f"{k} {n:,}" for k, n in probs.most_common()) or "none"))

    if args.cce:
        idx = cce_reg_index(Path(args.cce))
        n = 0
        with open(out / "co_renewals.csv", encoding="utf-8", newline="") as fr, \
                open(out / "co_cce_links.csv", "w", encoding="utf-8", newline="") as fl:
            w = csv.writer(fl)
            w.writerow(["reg_key", "match", "co_renewal", "co_renewal_date", "co_reg_date", "co_class",
                        "cce_entry", "cce_renewal", "cce_reg_date", "cce_class", "cce_text"])
            for rec in csv.DictReader(fr):
                coy = int(rec["reg_year"]) if rec["reg_year"].isdigit() else None
                for k in rec["reg_key"].split(";"):
                    for e in idx.get(k, []):
                        # registration numbers were restarted several times, so the same
                        # number + a matching year is needed for it to be the same work
                        if coy is None:
                            continue
                        d = min(abs(coy - y) for y in e["yrs"])
                        if d > 1:
                            continue
                        w.writerow([k, "same year" if d == 0 else "year off by 1", rec["renewal_key"],
                                    rec["renewal_date"], rec["reg_date"], rec["class"],
                                    e["id"], e["r"], e["dates"], e["class"], e["text"][:300]])
                        n += 1
        print(f"Links to CCE  : {n:,} (registrations renewed in both; see co_cce_links.csv)")
    print(f"Output        : {out.resolve()}")


if __name__ == "__main__":
    main()
