"""Stamp a data release: write data/release.json and add a CHANGELOG entry.

    python tools/make_release.py --version 1.1 --notes "Added 1940-46 renewals"
    python tools/make_release.py --version 1.0 --date 2026-12-13 --notes "First public release"

release.json is what the IP Mall site reads on import to show the data revision
and date, and to refuse an older release over a newer one. Counts are worked
out from the data, so adding years (e.g. earlier renewals) needs no other change.

Version numbers: bump the minor number (1.0 -> 1.1) for corrections and added
records, the major number (1.x -> 2.0) when the columns or their meaning change.
"""
import argparse, csv, datetime, glob, json, os, re, collections
from pathlib import Path


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo", default=str(Path(__file__).resolve().parent.parent))
    ap.add_argument("--version", required=True)
    ap.add_argument("--date", default=datetime.date.today().isoformat())
    ap.add_argument("--notes", default="")
    a = ap.parse_args()
    if not re.fullmatch(r"\d+\.\d+", a.version):
        raise SystemExit("version must look like 1.0, 1.1, 2.0")
    D = Path(a.repo) / "data"
    old = json.load(open(D / "release.json")) if (D / "release.json").exists() else None
    if old and tuple(map(int, a.version.split("."))) <= tuple(map(int, old["version"].split("."))):
        raise SystemExit(f"version {a.version} is not newer than the current release {old['version']}")
    by_class, by_year, by_source = collections.Counter(), collections.Counter(), collections.Counter()
    total = borrowed = 0; rdates = []
    for f in sorted(glob.glob(str(D / "renewals" / "*.csv")) + glob.glob(str(D / "co_renewals" / "*.csv"))):
        for r in csv.DictReader(open(f, encoding="utf-8")):
            total += 1
            by_class[r["class"].split(" ")[0]] += 1
            by_year[r["catalog_year"]] += 1
            src = r["source"]
            by_source["Stanford" if src.startswith("Stanford") else "NYPL" if src.startswith("NYPL")
                      else "Copyright Office" if src.startswith("U.S. Copyright Office") else "transcribed"] += 1
            borrowed += "not its entry text" in r["notes"]
            if re.fullmatch(r"\d{4}-\d\d-\d\d", r["renewal_date"]):
                rdates.append(r["renewal_date"])
    rechecks = sum(1 for _ in csv.DictReader(open(D / "rechecks.csv", encoding="utf-8")))
    years = sorted(y for y, n in by_year.items() if n >= 100 and y.isdigit())
    cat_years = [y for y in years if y <= "1977"]
    rel = {"version": a.version, "date": a.date, "notes": a.notes,
           "renewals": total, "first_year": years[0], "last_year": years[-1],
           "catalog_first_year": cat_years[0], "catalog_last_year": cat_years[-1],
           "by_source": dict(by_source), "by_class": dict(by_class.most_common()),
           "by_catalog_year": dict(sorted(by_year.items())),
           "with_borrowed_fields": borrowed, "rechecks": rechecks,
           "previous": ([{k: old[k] for k in ("version", "date", "notes", "renewals")}] + old.get("previous", [])) if old else []}
    json.dump(rel, open(D / "release.json", "w", encoding="utf-8"), indent=2, ensure_ascii=False)
    cl = Path(a.repo) / "CHANGELOG.md"
    head = "# Data releases\n\nEach release is stamped in `data/release.json`, which the IP Mall site reads on import.\n"
    body = cl.read_text(encoding="utf-8").split("\n", 3)[3] if cl.exists() else ""
    entry = f"\n## {a.version} ({a.date})\n\n{a.notes or '(no notes)'}\n\n{total:,} renewals, catalog years {years[0]}–{years[-1]}.\n"
    cl.write_text(head + entry + body, encoding="utf-8")
    print(json.dumps({k: rel[k] for k in ("version", "date", "renewals", "first_year", "last_year", "by_source")}))


if __name__ == "__main__":
    main()
