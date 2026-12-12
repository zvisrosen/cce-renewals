"""Add entries a vision-model transcription found that no other reading did.

    python add_vision_new.py <repo> <year> <half> <class> <csv dir> <reader name> <source> <link pattern {seq}> <seq offset>

The renewal number must be missing from the dataset; unreadable digits ('?')
are resolved only when exactly one missing number fits the pattern and its
renewal date sits where its neighbours' do. Ranges ("R514149-514150") are
expanded and paired with registration ranges. Rows are listed for checking.
"""
import csv, re, sys, os, glob, bisect, collections
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import parse_entries as P
from merge_stanford import persons, num


def main(repo, year, half, cls, vdir, vname, source, linkpat, seqoff):
    seqoff = int(seqoff); D = Path(repo) / "data"
    data, cols = {}, None
    for f in sorted(glob.glob(str(D / "renewals" / "*.csv"))):
        rd = csv.DictReader(open(f, encoding="utf-8")); cols = rd.fieldnames; data[Path(f).stem] = list(rd)
    have = {int(r["renewal_key"][1:]): r["renewal_date"] for v in data.values() for r in v if re.fullmatch(r"R\d{1,6}", r["renewal_key"])}
    ks = sorted(have); m12 = lambda x: int(x[:4]) * 12 + int(x[5:7])
    def fits(n, iso):
        i = bisect.bisect_left(ks, n)
        nb = [have[ks[j]] for j in range(max(0, i - 5), min(len(ks), i + 5)) if len(have[ks[j]]) == 10]
        return bool(iso) and bool(nb) and min(abs(m12(iso) - m12(x)) for x in nb) <= 1
    st = collections.Counter(); add = []; rc_new = []; new_claim = []
    for cf in sorted(glob.glob(os.path.join(vdir, "*.csv"))):
        page = os.path.basename(cf)[:-4]
        for v in csv.DictReader(open(cf, encoding="utf-8")):
            rd = P.iso(v["renewal_date"]) if "?" not in v["renewal_date"] else ""
            m = re.fullmatch(r"R([\d?]{6})(?:-(\d+))?", v["renewal_number"].replace(" ", ""))
            if not m:
                continue
            pat, hi = m.groups()
            if "?" in pat:
                if not rd:
                    st["unreadable number, no date"] += 1; continue
                rx = re.compile(pat.replace("?", r"\d"))
                cands = [n for n in range(int(pat.replace("?", "0")), int(pat.replace("?", "9")) + 1)
                         if rx.fullmatch(str(n)) and n not in have and fits(n, rd)]
                if len(cands) != 1:
                    st["unreadable number, ambiguous"] += 1; continue
                nums = [cands[0]]; resolved = True
            else:
                a = int(pat); nums = list(range(a, int(str(a)[:6 - len(hi)] + hi) + 1)) if hi else [a]; resolved = False
            if any(n in have for n in nums):
                st["already in data"] += 1; continue
            if rd and not fits(nums[0], rd):
                st["date out of sequence"] += 1; continue
            regs = [v["registration"]] * len(nums)
            mr = re.fullmatch(r"([A-Z]{2})(\d+)-(\d+)", v["registration"])
            if mr and len(nums) > 1:
                regs = [f"{mr.group(1)}{n}" for n in range(int(mr.group(2)), int(mr.group(3)) + 1)]
            for n, g in zip(nums, regs):
                reg = P.reg_key(g) if "?" not in g and re.fullmatch(r"[A-Z]{2}\d+", g) else ""
                cd = P.iso(v["copyright_date"]) if "?" not in v["copyright_date"] else ""
                if cd and not 26 <= int(year) - int(cd[:4]) <= 29:
                    cd = ""
                cl = P.claimants(v["claimant"]) if "?" not in v["claimant"] else []
                row = {c: "" for c in cols}
                row.update({"renewal_key": f"R{n}", "renewal_date": rd, "renewal_year": rd[:4], "reg_key": reg,
                            "reg_date": cd, "reg_year": cd[:4], "class_1909": reg[:1], "class": cls, "catalog_volume": cls,
                            "title": v["title"].strip(), "statement": v["credits"].strip(), "claimant_text": v["claimant"].strip(),
                            "claimants": "; ".join(x for x, c, w in cl), "claimant_codes": "; ".join(c + (f" of {w}" if w else "") for x, c, w in cl),
                            "catalog_year": year, "catalog_half": half, "source": source, "printed_page": page,
                            "link": linkpat.format(seq=int(page) - seqoff),
                            "parse": "full" if (rd and reg and cd and cl) else "partial",
                            "notes": f"read by {vname} from HathiTrust's page image; not found by the other readings"
                                     + ("; unreadable digits of the renewal number resolved from the gaps in the numbering" if resolved else "")})
                add.append(row); have[n] = rd; ks = sorted(have)
                rc_new.append({"priority": "medium", "renewal_key": row["renewal_key"], "catalog_year": year, "catalog_half": half,
                               "class": cls, "source": source, "printed_page": page, "link": row["link"],
                               "reason": "from HathiTrust page", "detail": f"read only by {vname}"})
                for x, c, w in cl:
                    for p in persons(x):
                        new_claim.append([row["renewal_key"], year, p, x, c, P.CODES.get(c, ""), w])
                st["added"] += 1
    data[year].extend(add); data[year].sort(key=lambda r: num(r["renewal_key"]))
    with open(D / "renewals" / f"{year}.csv", "w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, cols); w.writeheader(); w.writerows(data[year])
    with open(D / "claimants.csv", "a", encoding="utf-8", newline="") as fh:
        csv.writer(fh).writerows(new_claim)
    rc = list(csv.DictReader(open(D / "rechecks.csv", encoding="utf-8"))) + rc_new
    pr = {"high": 0, "medium": 1, "low": 2}; rc.sort(key=lambda r: pr.get(r["priority"], 3))
    with open(D / "rechecks.csv", "w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, list(rc[0].keys())); w.writeheader(); w.writerows(rc)
    print(dict(st)); print([(a["renewal_key"], a["title"][:25]) for a in add])


if __name__ == "__main__":
    main(*sys.argv[1:10])
