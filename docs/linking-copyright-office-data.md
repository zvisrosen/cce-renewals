# Linking to the Copyright Office's renewal records (1978 on)

Renewals registered from January 1, 1978 are not in the printed Third Series
catalog. The Copyright Office publishes them as a bulk data file
(`renewal_YYYY_MM.csv`, about 908,000 records as of January 2026), in MARC
broken into one row per subfield (`record_id, tag, subfield, value`).

`tools/cce_co_renewals.py` converts that file into flat tables with the same
keys as this dataset:

| Key | This dataset | Copyright Office file |
|---|---|---|
| Renewal number | `renewal_key` = `R645089` (1946 series) | `renewal_key` = `RE930424` (from field 017, "RE0000930424") |
| Original registration | `reg_key` = `EU180037` | `reg_key` = `EU180037` (from the 017 group "Renewal registration for:", "EU0000180037") |
| Copyright date | `reg_date` | `reg_date` (008, positions 7–14) |
| Class | `class_1909`, `class` | `class_1909` (917 $s), `class` |

Notes on the Office's file:

* **The MARC file is not the full record.** Only about 2% of records (19,406)
  carry a title field, and claimants lose their basis of claim: RE0000371972
  has only numbers, dates and "New York News, Inc." marked as "author".
* **The Office's tabular export fills the gap.** It has one row per record
  (188 columns), with the title, alternate title, up to ten authors and ten
  claimants, and the claimant's code as printed ("New York News, Inc. (PWH)"),
  but no original registration number. `tools/cce_co_merge_tabular.py` joins
  the two on the renewal number: all 908,597 MARC records match, and 62 newer
  records are in the tabular file only. Together they give every record its
  original registration, title and claimants.
* In the January 2026 files, about half of claimant names carry a code: PWH
  261,000, A 182,000, PCW 85,000, C 22,000, W 21,000, then E, NK, PPW and
  combinations ("PCW & PWH", "PWH of Jane Brush").

## Joining

Registration numbers were restarted in 1928–29, 1946 and 1949–50, so join on
`reg_key` **and** `reg_year`, allowing a year either way. Matching on the number
alone links unrelated works.

With that rule, about 480 registrations appear in both datasets: almost all works of
1950, mostly music and periodicals, renewed late in 1977 and again in 1978,
probably re-filed after the 1976 Act took effect on January 1, 1978.

## Running the converter

```
python tools/cce_co_renewals.py renewal_2026_01.zip --out co --cce data/renewals
```

It writes `co_renewals.csv`, `co_renewal_names.csv`, `co_renewal_problems.csv`
and, with `--cce`, `co_cce_links.csv` listing registrations renewed in both.
Then add the titles and claimants from the tabular export:

```
python tools/cce_co_merge_tabular.py co/co_renewals.csv renewal_tabular.csv --out co
```

which writes `co_renewals_full.csv` (with `title_best` and `tab_` columns),
`co_renewal_claimants.csv` (one row per claimant, code split out) and
`co_tabular_only.csv`.

Renewals by year in the January 2026 file show the end of the renewal system:
30,000–53,000 a year through 1991, falling after the 1992 amendments made
renewal automatic, about 18,000 in 2005 (the last year for timely renewal of
1977 works), then about 2,000 in 2006 and only a few dozen to a few hundred a
year since. About 200 records carry a renewal date before 1978; these are
data-entry errors in the Office's file.
