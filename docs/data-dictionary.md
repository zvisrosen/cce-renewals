# Data dictionary

All files are UTF-8 CSV. Dates are ISO (`YYYY-MM-DD`) in the parsed files and
as printed (`26Sep49`) in the entry files.

## data/renewals/YYYY.csv

One row per renewal number, in the file for the catalog year it was printed in.

| Column | Meaning |
|---|---|
| `renewal_key` | Renewal registration number, e.g. `R645089`. Unique across the dataset. |
| `renewal_date`, `renewal_year` | Date the renewal was registered. |
| `reg_key` | Original registration number, normalized (no spaces, hyphens or leading zeros): `EU180037`, `EFO3406`. See [registration-numbers.md](registration-numbers.md). |
| `reg_date`, `reg_year` | The © date printed with the original registration: date of publication, or of registration for an unpublished work. |
| `label_no` | Label number for commercial labels registered as "Label 32038" rather than by a K/KK number. |
| `class_1909` | First letter of the registration prefix: the 1909 Act class (A books … N sound recordings). |
| `class` | Class of work: `music`, `periodicals`, `film`, `drama`, `maps`, `art`, `prints`, `books`, `lectures`, `sound_recordings`. Taken from the registration prefix where there is one, otherwise from the catalog part. |
| `catalog_volume` | The catalog part the renewal is printed in (`books (Part 1)` for Stanford rows) (may differ from `class`: a song published in a periodical is printed in the music section with a B registration). |
| `title` | Title of the work, or for a periodical/series item, its issue or episode designation (`v.19, no.3, May42`). |
| `heading` | Periodical or series title, or author/firm heading, the item is listed under. |
| `statement` | Credits and notes printed after the title (`w Mort Dixon, m Harry Woods.`, `NM: arr.`). |
| `claimants` | Claimant names, `; `-separated, as printed. |
| `claimant_codes` | The basis code for each claimant, in the same order (`A`, `W`, `PWH of G. J. Trinkaus` …). See [entry-format.md](entry-format.md#claimants). |
| `claimant_text` | The full claimant text as printed. |
| `cross_refs` | Cross-references printed just above the entry (`X. SEE Y.`). |
| `catalog_year`, `catalog_half` | The catalog issue: year and `JanJun`, `JulDec`, `Year`, or a 1978 quarter. |
| `source` | The scanned volume (see `data/sources.csv`), `Stanford Copyright Renewal Database` for book renewals merged from Stanford's file, `NYPL cce-renewals` for Part 1 renewals (mostly contributions to periodicals) from NYPL's parse of the Gutenberg transcriptions, or `Project Gutenberg ebook N` for the few renewals found only in a Gutenberg transcription. |
| `printed_page` | Page number printed on the catalog page, where it could be read. |
| `link` | Link to the page image (Internet Archive, HathiTrust, Google Books or the Online Books Page PDF). Part 1 renewals (Stanford's books, NYPL's contributions to periodicals) link to their printed page where NYPL's transcription gives it, otherwise to the start of the renewals section of the half-year's volume. |
| `link_scope` | `page` if `link` opens the entry's own page; `section` if it opens only the start of the volume's renewals section. |
| `co_control_no` | In `data/co_renewals/` only: the record's number in the Copyright Office's system, used to link to its record. |
| `transcription_link` | For Part 1 renewals: the Project Gutenberg transcription of that half-year's renewals (none for 1975, which the Online Books Page does not link). |
| `entry_id` | The entry in `data/entries/` the renewal was parsed from. |
| `parse` | `full` (renewal date, registration number, © date and claimant all found; periodical issues and maps may lack a claimant), `partial`, `number only`, `cross-reference`, `see also`. |
| `date_check` | Set when the renewal date is outside the catalog year or the © date is not about 28 years before the renewal. Often genuine (late listings, works first registered unpublished). |
| `notes` | How the row was made, where anything other than a straight reading of the entry was involved: values corrected from the OCR text, an entry rejoined across a column or page break, a heading carried over, fields taken from a second OCR model, fields filled by a local language model. |

## data/claimants.csv

One row per claimant name.

| Column | Meaning |
|---|---|
| `renewal_key`, `catalog_year` | The renewal. |
| `name` | One person or firm. Lists of people sharing a code ("Elizabeth Kern Cummings, James Hammerstein & … (C)") are split into individual names; company names are not split. |
| `as_printed` | The name or list as printed. |
| `code`, `basis` | The basis code and its meaning (`W` → "widow(er)"). |
| `of` | Whose claim it is, where printed: "(W of R. P. Weston)" → `R. P. Weston`. |

## data/rechecks.csv

Rows that should be checked against the page, highest priority first.

| Column | Meaning |
|---|---|
| `priority` | `high`: incomplete, OCR readings still disagree, or a suspect renewal number. `medium`: fields filled by a local model, or a date outside the 28-year pattern. `low`: a periodical/series title or owner carried over from an earlier heading. |
| `renewal_key` | The renewal (empty for OCR disagreements, which refer to an entry). |
| `catalog_year`, `catalog_half`, `class`, `source`, `printed_page`, `link` | Where to look. |
| `reason`, `detail` | What to check. |

## data/entries/YYYY.csv.gz

The catalog entries as read by OCR: one row per entry (an entry may hold several
renewals). Useful for checking a parse or for re-parsing.

| Column | Meaning |
|---|---|
| `entry_id` | `source#n`. |
| `source`, `year`, `half`, `class`, `printed_page`, `scan`, `col`, `link` | Where the entry is. `scan` is the archive.org leaf (`n0412`), the PDF page (`pdf p6`) or the image file. `col` is the column on the page. |
| `r_numbers`, `reg_numbers`, `dates` | The numbers and dates in the entry, `;`-separated, after resolving disagreements between OCR readings. |
| `status` | `ok` (all readings agreed), `resolved` (disagreements settled), `check` (still open). |
| `copy` | `main`, or `duplicate` where the same page exists in two scans. |
| `resolution`, `to_check` | How disagreements were settled, and what is still open. |
| `text` | The OCR text of the entry (first reading). |

## data/pages_read_by_eye.csv

Renewals transcribed by hand from page images where OCR failed. Same fields as
the renewals files, plus `note`. Applied by `tools/pipeline/apply_manual.py`.

## data/pages_to_review.csv

Pages with few or no entries in a year whose count falls short of the printed
total, with the image folder and scan leaf (`tools/cce_pull_pages.py` copies
them out). All have been checked by eye (`checked`); the July–December 1971 music
pages are unprinted in the scanned copy and need another copy.

## data/coverage.csv, data/catalog_counts.csv

`catalog_counts.csv` gives the number of renewals each catalog part reports;
`coverage.csv` compares it with the renewals found here, by year and class.

## data/sources.csv

Every catalog volume used: year, half, class and catalog part, the Internet
Archive item or other source, the page where the renewal section starts, and
links to the full volume, the Online Books Page excerpt and the Project
Gutenberg transcription where one exists.


## Copyright Office records (data/co_renewals)

Same columns. `renewal_key` is the RE number without leading zeros (RE0000371972 → RE371972); `catalog_year` is the renewal year; `catalog_volume` is "Copyright Office records"; `source` is "U.S. Copyright Office bulk data"; `link` is empty (the site builds the link from `co_control_no`). `notes` carries the variant title, new matter, transfer statement and notes from the Office's record.
