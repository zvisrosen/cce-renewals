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

* About 1.6% of records carry a title (field 245); for the rest the
  registration number and date are the only link to the work.
* Names are in 700/709/710/719 with the role in $e (author or claimant). About
  47% of records name only authors, which usually means the author was the
  renewal claimant. About a third have names with no role, which are mostly but
  not always claimants.

## Joining

Registration numbers were restarted in 1928–29, 1946 and 1949–50, so join on
`reg_key` **and** `reg_year`, allowing a year either way. Matching on the number
alone links unrelated works.

With that rule, 475 registrations appear in both datasets: almost all works of
1950, mostly music and periodicals, renewed late in 1977 and again in 1978,
probably re-filed after the 1976 Act took effect on January 1, 1978.

## Running the converter

```
python tools/cce_co_renewals.py renewal_2026_01.zip --out co --cce data/renewals/1977.csv
```

It writes `co_renewals.csv`, `co_renewal_names.csv`, `co_renewal_problems.csv`
and, with `--cce`, `co_cce_links.csv` listing registrations renewed in both.
