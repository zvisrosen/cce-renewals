"""Resolve rows whose renewal number could not be a 1946-series number.

    python fix_suspect_numbers.py <repo>

Each decision below was made by reading the entry text (ours and the Internet
Archive's OCR) and checking the renewal-number sequence: a new number is used
only where it is missing from the data and its neighbours carry the same
renewal date and adjacent registrations.
"""
import csv, sys, glob, re
from pathlib import Path

# the row is a second copy of a renewal already in the data
DUPLICATE = {
    "R174": "R174793", "R180": "R180395", "R220": "R220367", "R237": "R237345", "R415": "R415967",
    "R615": "R615548", "R620": "R620607", "R05764": "R85764", "R326": "R326108", "R651": "R651522",
    # checked against the page images
    "R461": "R84611",    # SWEETHEART DON'T YOU DARE SAY NEVER: the entry is printed twice
    "R114": "R148741",   # I'LL DO MY BEST, E691028 (IA: R1I4¥8741)
    "R155": "R155456",   # A YIDISH MEIDEL DARF A YIDISHEN BOY, E678497
    "R162": "R162475",   # FEDERAL REPORTER 2d, B12034: last of R162463-162475
    "R164": "R164153",   # LOVE STORY MAGAZINE, B13518: in R164144-164154
    "R179": "R179749",   # WHAT DOES IT MEAN WHEN THE OWL SAYS WHOO, EU12661 (the row had the title above it)
    "R227": "R227831",   # DIE SCHONE HELENA, DP28167
    "R467": "R467367",   # New York Times no.30706, B532082
}
# not a renewal: a cross-reference to another entry, or a number that is not an R number
NOT_RENEWAL = {
    "R102": "cross-reference (SEE Surdo, Joseph) to R102408",
    "R08021": "cross-reference (SEE Atteridge, Harold Richard) to R98021",
    "R8": "a map's township range (R 8, 9, 10 E), not a renewal; the entry is a 1959 registration",
    # p. 70 of the Jan-Jun 1963 commercial prints and labels, read through onto the blank
    # page after it; every renewal on p. 70 is already in the data from the Online Books copy
    "R02459": "bleed-through", "R017063": "bleed-through", "R017084": "bleed-through", "R017580": "bleed-through",
}
# genuine numbers that only look wrong
GENUINE = {
    "R820": "a January 1946 renewal (early in the 1946 series) listed late in the 1948 volume; the card catalog and the renewal certificate (Class R No. 820, filed 7 Jan 1946) agree",
}
# entries on p. 70 of the Jan-Jun 1963 prints volume whose heading ran into the title
FIELDS = {
    "R302692": {"heading": "POLAND SPRING (ME.) HOTEL.", "title": "Poland mineral spring water"},
    "R306331": {"heading": "ROCCA BELLA OLIVE ASSN.", "title": "Rocca Bella", "cross_refs": "ROBINSON, MARY A. See ROBINSON (JAMES S.) APOTHECARY."},
    "R309076": {"heading": "ROBINSON (JAMES S.) APOTHECARY.", "title": "Acephen tablets"},
    "R317067": {"heading": "STANDARD BLEACHERY & PRINT. CO."},
    "R317066": {"heading": "STANDARD BLEACHERY & PRINT. CO."},
}
# right number, read from the printed text and the numbering
RENUMBER = {
    "R228": ("R22882", {"claimant_text": "Rudolf Friml (A of m), Otto Harbach (A) & Mrs. David Baldwin (W of B. Dudley)",
                       "claimants": "Rudolf Friml; Otto Harbach; Mrs. David Baldwin"}, "printed R228.2 (the '.' is an 8); between R22881 (E459777) and R22883 (E459779), same date"),
    "R50": ("R50643", {"claimant_text": "Ottavio Tiby (E)", "claimants": "Ottavio Tiby"}, "printed R50^43; the only free number with that pattern where the 3Aug49 renewals are"),
    "R2": ("R282509", {"renewal_date": "1961-09-29", "reg_key": "B234696", "reg_date": "1934-08-25", "title": "v.10, no.3, Sep34"},
           "printed 'R2 2509', 29Sep61; between R282508 (28 Sep 61) and R282510 (29 Sep 61); the row had taken the previous issue's date and registration"),
}
# the better-read row's text goes into the existing renewal, and the stray row is dropped
MERGE = {"R6": "R644804"}


def main(repo):
    D = Path(repo) / "data"
    data, cols = {}, None
    for f in sorted(glob.glob(str(D / "renewals" / "*.csv"))):
        rd = csv.DictReader(open(f, encoding="utf-8")); cols = rd.fieldnames; data[Path(f).stem] = list(rd)
    where = {r["renewal_key"]: (y, r) for y, v in data.items() for r in v}
    gone, rename = set(), {}
    for k, other in DUPLICATE.items():
        assert other in where, other
        gone.add(k)
    gone |= set(NOT_RENEWAL)
    for k, (new, fields, why) in RENUMBER.items():
        assert new not in where, new
        y, r = where[k]
        r.update(fields); r["renewal_key"] = new
        r["renewal_year"] = r["renewal_date"][:4]
        r["notes"] = (r["notes"] + "; " if r["notes"] else "") + f"renewal number corrected from {k}: {why}"
        rename[k] = new
    for k, into in MERGE.items():
        _, src = where[k]; _, dst = where[into]
        for c in ("title", "heading", "statement", "reg_date", "reg_year"):
            if src[c]:
                dst[c] = src[c]
        dst["claimant_text"] = re.sub(r"^E\s+", "", src["claimant_text"]); dst["claimants"] = re.sub(r"^E\s+", "", src["claimants"])
        dst["claimant_codes"] = src["claimant_codes"]
        dst["notes"] = (dst["notes"] + "; " if dst["notes"] else "") + f"title and claimant from a second reading of the entry that had been filed as {k}"
        gone.add(k)
    for k, fields in FIELDS.items():
        where[k][1].update(fields)
    for k, why in GENUINE.items():
        r = where[k][1]
        r["notes"] = (r["notes"] + "; " if r["notes"] else "") + f"renewal number checked: {why}"
    for y in data:
        data[y] = [r for r in data[y] if r["renewal_key"] not in gone]
        with open(D / "renewals" / f"{y}.csv", "w", encoding="utf-8", newline="") as fh:
            w = csv.DictWriter(fh, cols); w.writeheader(); w.writerows(data[y])
    # claimants
    rd = csv.DictReader(open(D / "claimants.csv", encoding="utf-8")); cf = rd.fieldnames; cl = list(rd)
    out = []
    for r in cl:
        k = r["renewal_key"]
        if k in MERGE:
            continue
        if k in MERGE.values():
            continue
        if k in gone:
            continue
        r["renewal_key"] = rename.get(k, k); out.append(r)
    for k, into in MERGE.items():
        _, dst = where[into]
        for name, code in zip(dst["claimants"].split("; "), dst["claimant_codes"].split("; ")):
            if name:
                out.append({"renewal_key": into, "catalog_year": dst["catalog_year"], "name": name, "as_printed": name, "code": code,
                            "basis": "author" if code == "A" else "", "of": ""})
    for r in out:
        if r["renewal_key"] == "R50643" and r["name"].startswith("^43"):
            r["name"] = r["as_printed"] = "Ottavio Tiby"
        if r["renewal_key"] == "R22882" and r["name"].startswith("2; 10Oct47; "):
            r["name"] = r["as_printed"] = "Rudolf Friml"
    with open(D / "claimants.csv", "w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, cf); w.writeheader(); w.writerows(out)
    # rechecks: drop resolved rows
    rd = csv.DictReader(open(D / "rechecks.csv", encoding="utf-8")); rf = rd.fieldnames
    rc = [r for r in rd if not (r["renewal_key"] in gone or (r["renewal_key"] in set(rename) | set(GENUINE) and r["reason"] == "suspect renewal number"))]
    for r in rc:
        r["renewal_key"] = rename.get(r["renewal_key"], r["renewal_key"])
    with open(D / "rechecks.csv", "w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, rf); w.writeheader(); w.writerows(rc)
    print(f"removed {len(gone)} rows, renumbered {len(rename)}, merged {len(MERGE)}")


if __name__ == "__main__":
    main(sys.argv[1])
