# Copyright renewals in the Catalog of Copyright Entries, 1947–1977

Structured data for every renewal registration printed in the renewal sections
of the *Catalog of Copyright Entries*, Third Series (1947–1977), for all classes
of work: music, periodicals, motion pictures, drama, maps, works of art,
commercial prints and labels, and the books and other works in the 1947–50
combined volumes. Each row is one renewal (one R number), parsed into its
renewal date, original registration number and date, title, credits and
claimants, with a link back to the page image it came from.

Book renewals for 1950–1977 (Part 1 of the catalog) are merged in from
[Stanford's Copyright Renewal Database](https://exhibits.stanford.edu/copyrightrenewals),
which Stanford makes available for reuse. Those rows have `source` = "Stanford
Copyright Renewal Database" and no page link.

Part 1 also lists renewals of **contributions to periodicals** (class B
registrations), which are not in the periodicals sections and not in Stanford's
Class A file. These 37,300 renewals, 1953–1977, come from
[NYPL's cce-renewals](https://github.com/NYPL/cce-renewals) parse of the same
Gutenberg transcriptions (`source` = "NYPL cce-renewals"). NYPL's data was also
used to check the Stanford rows (it pairs each renewal with its own registration
number and date, where Stanford sometimes repeats the first of a range) and the
renewals in both Part 1 and our OCR.

The works of art and prints section (1951–1977) has also been checked against
Project Gutenberg's proofread transcriptions (ebooks 54152, 54299 and 70611).
For the 9,820 renewals in both, the Gutenberg reading of the numbers, dates,
title and claimants is used, and the notes column says so.

Renewals from 1978 on are in `data/co_renewals/` (one file per renewal year) and
`data/co_claimants/`: the U.S. Copyright Office's own renewal records, from its
[bulk data](https://www.copyright.gov/economic-research/usco-datasets/) (MARC and
tabular exports of January 2026), joined and parsed into the same columns with
`tools/cce_co_merge_tabular.py`, `tools/cce_co_renewals.py` and
`tools/co_to_repo.py`. They are the Office's records as it publishes them, errors
included; the Office says its bulk data should not be relied on for legal
matters, and its Copyright Public Records System is the authority. The
[linking guide](docs/linking-copyright-office-data.md) explains how the two halves join.

## Disclaimer

**This is a research aid, not a primary source.** The data was transcribed by
optical character recognition from scanned copies of the *Catalog of Copyright
Entries*, Third Series, and divided into fields by software, including in some
cases a language model. It contains errors and omissions. Some are flagged in
`data/rechecks.csv`; many are not. Always check an entry against the linked page
image.

The *Catalog* itself was a published index to the Copyright Office's records,
not the records themselves. The official records of the U.S. Copyright Office
are the authoritative source for whether a work was registered or renewed.

**The absence of a renewal from this dataset does not mean that a copyright was
not renewed or that a work is in the public domain.** A renewal may be missing
because of transcription errors, because it was listed under a different title,
name or class, or because it appears in a part of the *Catalog* not covered
here. Equally, a renewal listed here does not establish that the renewal
was valid or timely, that the work was protected, or who owns the copyright
today.

This dataset is provided as is, without warranty of any kind. It is not
affiliated with or endorsed by the U.S. Copyright Office. Nothing here is legal
advice. To establish the copyright status of a work, consult an attorney or ask
the Copyright Office to search its records (see Copyright Office Circular 22,
*How to Investigate the Copyright Status of a Work*).

## At a glance

| | |
|---|---|
| Renewals | 663,048 distinct renewal numbers: 496,462 transcribed here or from Gutenberg, 129,272 book renewals from Stanford, 37,295 contributions to periodicals and other Part 1 renewals from NYPL |
| Fully parsed (transcribed here) | 477,227 (96.1%): renewal date, registration number, copyright date and claimant all present |
| Partly parsed | 17,651 |
| Number only | 1,374 (the renewal number is known but its entry text is not) |
| Cross-references | 136 |
| Catalog volumes used | 32 years, 13 classes of renewal section (see `data/sources.csv`) |

Renewals counted against the totals the Copyright Office printed in each volume:

| Class | Printed totals | Renewals found | |
|---|---|---|---|
| Music | 307,441 | 306,838 | 99.8% |
| Motion pictures | 27,182 | 27,431 | 100.9% |
| Drama | 21,092 | 21,113 | 100.1% |
| Maps | 9,827 | 9,815 | 99.9% |
| Works of art | 9,629 | 9,899 | 102.8% |
| Commercial prints | 2,103 | 1,965 | 93.4% |
| Periodicals | 107,325 | 97,870 | 91.2% |

The printed totals are not exact entry counts, and the periodicals shortfall is
concentrated in 1951–60. For 1955–60, re-reading every renewal page with a
second OCR model found exactly the same renewals, so the gap is in what the
printed totals count, not in the pages. See [Coverage](docs/catalog-third-series.md#the-printed-totals)
for what is known about the gap.

## What's here

```
data/
  renewals/1947.csv … 1978.csv   one row per renewal, by catalog year
  claimants.csv                  one row per claimant name
  rechecks.csv                   everything that should be checked against the page
  entries/1947.csv.gz …          the OCR text of each catalog entry, with how it was resolved
  coverage.csv                   renewals found vs. the catalog's printed totals
  catalog_counts.csv             the printed totals themselves
  sources.csv                    every catalog volume used, with archive.org / HathiTrust / Google links
docs/
  catalog-third-series.md        the catalog: series, parts, renewal sections, totals
  registration-numbers.md        registration classes and number series, 1909–1978
  entry-format.md                how a renewal entry is written (the cataloging conventions)
  data-dictionary.md             every column in every file
  methodology.md                 how the data was made, and how accurate it is
  linking-copyright-office-data.md   joining to the Office's 1978– renewal records
tools/                           the scripts used, with notes
```

## Rechecks

`data/rechecks.csv` lists every row a careful user should look at, with a link
to the page image:

| Reason | Rows | Priority |
|---|---|---|
| Incomplete parse (a field could not be read) | 17,534 | high |
| OCR readings that still disagree | 1,329 | high |
| Fields filled by a local language model (checked, but not seen by a person) | 7,563 | medium |
| Dates outside the 28-year pattern (often genuine) | 5,118 | medium |
| Our reading and Stanford's differ, and NYPL's data did not settle it | 2,467 | medium |
| Renewal number also used for a different registration in NYPL's Part 1 data | 1,348 | medium |
| Renewal number recovered from a printed range or list, or from IA's OCR, out of sequence | 222 | medium |
| Stanford record with a suspect renewal number | 19 | medium |
| Possible misread copy of a renewal that fits the numbering (titles differ, or a Stanford record) | 14 | medium |
| Borrowed title disagrees with the Internet Archive's OCR of the entry | 33 | medium |
| Two local readings of the page (LightOn 4B, GLM-OCR) disagree | 1,360 | medium |
| From the local page readings only | 11 | low |
| Read from the Internet Archive's OCR of a periodicals page: ordinary entry / issue-table line | 132 / 137 | medium / low |
| A daily's issue numbers under a heading that is not a newspaper's | 26 | medium |
| Periodical/series title or owner carried over from a heading above | 61,618 | low |
| Reading differs from NYPL's data (NYPL used, older value in notes) | 4,638 | low |
| Stanford or NYPL record incomplete or outside the 28-year pattern | 2,354 | low |
| From HathiTrust's copy of the 1971 music pages: incomplete / complete but not every number matched by a second reading | 137 / 302 | medium / low |
| Our OCR and Gutenberg's transcription differ (Gutenberg used), or the number is used in another section | 157 | low |

The file is sorted high → low. Carried-over headings are usually right, but
where the heading itself was not read the issue line inherits the previous
heading on the page, so a spot check of these is worthwhile before relying
on them for a particular title.

## Sources

The page images are the copies of the *Catalog of Copyright Entries* digitized
by the Internet Archive, HathiTrust and Google, mostly through the University
of Pennsylvania's Online Books Page listing. The catalog is a work of the United
States government. Book renewals 1950–77 are from Stanford University
Libraries' Copyright Renewal Database (data file of April 27, 2017), itself
built on Project Gutenberg's transcriptions of Part 1. Contributions to
periodicals and other Part 1 renewals are from the New York Public Library's
cce-renewals data (CC0), parsed from the same transcriptions. The art and prints
section was checked against Project Gutenberg's transcriptions "U.S. Copyright
Renewals: Artwork" 1951–1959, 1960–1964 and 1965–1977, produced by Distributed
Proofreaders.

## Status and contributions

Corrections are welcome as issues or pull requests: give the renewal number,
the field, and what the page shows.

## License

Data and documentation: CC0 1.0. Code in `tools/`: MIT. See `LICENSE`. The
catalog itself is a U.S. government work.
