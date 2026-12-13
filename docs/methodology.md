# How the data was made

## 1. Page images

The renewal sections were located in each volume of the Third Series (see
`data/sources.csv`) and taken from the Internet Archive scans where possible,
otherwise from the Online Books Page's PDF excerpts, HathiTrust or Google Books.
About 13,700 pages were transcribed.

## 2. OCR

Each page was split into its columns and read separately by several OCR models,
run locally on one consumer GPU (`tools/cce_transcribe.py`):

| Reading | Model | Pages |
|---|---|---|
| Primary | LightOnOCR (0.8B) | all |
| Second | GLM-OCR | all |
| Third | the scan's own text layer, or archive.org's OCR (`tools/cce_ia_ocr.py`) | where available |
| Re-reads | LightOnOCR 4B; MinerU2.5 (1.2B); PaddleOCR PP-OCRv5 | about 3,300 problem pages |
| Image reads | Claude Sonnet, reading page images directly | 125 of the worst pages |

The readings were aligned token by token (renewal numbers, registration numbers
and dates) and voted on by model *family*, so that two sizes of the same model
count as one vote (`tools/cce_compare.py`). Disagreements were then settled
where possible by:

* the sequence of renewal numbers against their renewal dates (numbers were
  assigned in date order across all classes);
* the sequence of registration numbers against copyright dates within each
  registration series;
* the running heads of the 1973+ volumes, which give each page's range of
  renewal numbers;
* the page images, for the 125 pages with the most open questions.

What could not be settled is listed in `data/rechecks.csv` as "OCR
disagreement" (1,329 values).

On a benchmark of 38 pages with 1,322 known renewal numbers, the primary model
alone missed 3 and misread 8; voting across three model families left no
silent errors, only values flagged for checking.

## 3. Parsing entries into fields

`tools/parse_entries.py` applies the conventions in [entry-format.md](entry-format.md):
it finds each renewal number, decides whether the entry uses the early
(R-number first) or later (date-then-R-number) layout, and takes the © date,
registration number, claimant and description that belong to it. It also:

* rejoins entries split across a column or page break;
* pairs ranges of renewal numbers with lists of © dates and registration numbers,
  including ranges continued as a bare list after a comma ("© 15Dec22;
  E556992-556995, 556990-556991. R56248-56251, 56246-56247; 23Dec49"), where
  the numbers are paired in printed order and share the renewal date and
  claimant. 3,045 renewal numbers implied only by such ranges and lists were
  recovered this way; 204 whose dates don't fit the numbering sequence are
  listed for checking;
* carries a periodical's or series' title and owner down to the issue lines
  under it (marked in `notes`; this can pick up the wrong heading where the
  heading was not read, so these rows are listed as low-priority rechecks);
* uses the resolved values from step 2 where the OCR text differs, except that a
  printed date that fits the 28-year pattern is kept over a resolved one that
  does not, and a number implied by a printed range or list is kept (the
  resolved values list the numbers as printed, not the ranges expanded).

Where the first reading of a page was incomplete, the same parser was run on the
MinerU and PaddleOCR readings of that page, and on the Internet Archive's own
OCR of the scan, and their fields used instead (a registration number from one
of these readings is kept only if it is among the numbers resolved for that
entry, or within two digits of one, in which case the resolved number is used)
(about 8,600 renewals). On about 110 periodicals pages the first model had read
issue tables as two separate columns and dropped the issue lines; these were
filled from the MinerU reading.

Scan leaves with no entries at all in our OCR were read from the Internet
Archive's OCR: 542 renewals were added this way (mostly 1973–74 music), each
with a renewal date in the catalog year and a registration number. 
Every periodicals section was then compared with the Internet Archive's OCR of
the same leaves (`ia_periodicals.py`): any renewal number in that OCR but not in
the data was read from it, and kept only if its renewal date is in the catalog
year and where its neighbours in the numbering are, its © date is 27–29 years
earlier, and it has a class B registration number. For 1951–76 this found very
little (a few to a few dozen a year). The exception was the July–December 1977
periodicals volume, where nearly all of p. 474 and much of p. 475 of the New
York Times issue table had been missed: issue tables print three
columns of "issue no., © date, registration" followed by three "renewal date,
R number" pairs on each line, and these were split and paired column by column.
That added 137 issue-table renewals (132 from 1977, 128 of them on pp. 474–475) and 132 renewals
read with the ordinary entry parser; all 269 are listed in `rechecks.csv`.
The same step gave bare issue-number rows of a daily's issue table the heading
and claimant of the table they belong to (1,112 rows: the New York Times, the
Herald Tribune), where at least two headed issues within 300 issue numbers
agree. It does not spread a heading that is not a newspaper's: the 1963
issues filed under THE NATIONAL GEOGRAPHIC MAGAZINE are numbered and dated as a
daily and are listed as rechecks instead.

Thirty rows had a renewal number that cannot be a 1946-series number (a few
digits, or a leading 0). All were settled by reading the page
(`fix_suspect_numbers.py`):

* 18 were second copies of a renewal already in the data under its full number
  (one of them, SWEETHEART DON'T YOU DARE SAY NEVER in 1951, is printed twice in
  the catalog; another had taken the title of the entry above it);
* 7 were not renewals: two cross-references, a map's township range ("R 8, 9,
  10 E"), and four rows read from a blank leaf of the January–June 1963
  commercial prints volume, where p. 70 shows through from the other side
  (every renewal on p. 70 is in the data from the Online Books copy);
* 1 was merged into the renewal it belongs to (R6 into R644804);
* 3 were given their number (R228.2 → R22882, R50^43 → R50643, "R2 2509" →
  R282509), each missing from the data and between neighbours with the same
  renewal date;
* R820, a January 1946 renewal listed late in the 1948 music volume, is a real
  number from the start of the series; the card catalog and the renewal
  certificate agree.

The commonest cause of those suspect numbers, one printed entry read twice under
two numbers, was then looked for across the whole dataset
(`fix_misread_duplicates.py`):

* two rows with the same registration number and renewal date, whose numbers
  differ by one digit (dropped, added or changed), where only one number sits
  among renewals of that date: 152 second copies dropped (R314250 beside R34250,
  R30447 beside R30467, R19486 beside R194861). In 95 of the pairs the row with
  the right number had no entry text of its own, so it took the text of the
  misread copy. Ten pairs whose titles differ (one registration can cover
  several songs) and four where the misfit is a Stanford record were flagged
  instead;
* rows read only from the Internet Archive's OCR that repeat an entry we already
  have: same renewal date and registration (or title), and a number within two
  digit-edits of ours, including two digits swapped (R665221 / R656221): 26
  dropped. Runs of periodical issues within 20 numbers of each other were left
  alone, since they legitimately share registrations.

`data/dropped_duplicates.csv` lists each dropped number and the number kept.

About 7,000 renewal numbers were found on a page without their entry text and
took their fields from a nearby entry or a model fill. Where the Internet
Archive's OCR has that number exactly once and the text before it parses to the
same renewal date and registration (`fill_borrowed_from_ia.py`), blank fields
were filled from it (116 rows), and where the borrowed title disagrees with it
the row is flagged (33). The rest could not be checked this way: about 3,700
numbers are missing or repeated in IA's OCR, and 1,700 come from volumes taken
from other copies.

The pages holding those renewals are listed in `data/pages_borrowed.csv`, in
batches of 100, and are being read again with LightOn 4B and GLM-OCR on the
page images (`merge_page_reads.py`). A blank field is filled when the two
readings agree, or when only one candidate passes a check (a registration among
registrations of the same class within a few days of its © date; a renewal
date among the renewals numbered either side). A field the row already has is
replaced only when both readings agree and the old value fails that check.
Disagreements are listed in `rechecks.csv`. After batch 1 (100 pages): 2,419
renewals took text from the page, 11 renewals that both readings give were
added, and 4,537 renewals still have borrowed fields.

Every reading we already had of those volumes (MinerU, PaddleOCR and the
Internet Archive's OCR) was then pooled with the new ones (LightOn 4B on batch 1
and on the 1974 and 1975 periodicals PDFs, GLM-OCR on batch 1) in
`merge_multi_reads.py`. Each reading is parsed paragraph by paragraph as well as
whole, which recovers entries the parser misses in running text (a range split
over a line, "R33542-\n33543"). A field is taken when at least two model
families give the same value and it passes the same checks; a registration the
row already has is never replaced in this step, and a title only when two
families agree and the new one does not start with the tail of the entry before.
That checked or filled 2,548 more renewals. LightOn 4B was then run on the
pages of the rest (658 pages): with it, 756 more were checked or filled, 241 of
them partly from a single reading whose value fills a blank and passes the
strict check (a registration among those of nearby © dates, a renewal date
within three days of its neighbours in the numbering). A second pass, with the
pages that had failed to copy and with two parser fixes (in the 1973-77 layout a
bare "R619057." line heads each entry and was being read as an empty entry; "E0"
read for "EU"), checked or filled 325 more. Twelve of the densest pages were
then transcribed by Claude Sonnet from crops of the page image (one column at a
time), which checked or filled 181 more, and LightOn 4B on the located pages 15
more.

Many of the rest turned out not to belong to the volume they were placed in at
all. Renewal numbers are shared by every class, and a number missing from a
volume's sequence had been put there with fields borrowed from a neighbour or a
local model; but it is printed in none of our readings of that volume (page
2755 of the 1977 January-June music volume goes from R662541 to R662547), and
the Stanford database has it for a book. Such rows (213) were replaced by the
Stanford record (`borrowed_to_stanford.py`); 202 of the 213 Stanford renewal
dates sit within three days of their neighbours in the numbering. 28 more that
are printed in some reading are flagged instead. 499 still have borrowed fields. About
half of these numbers are printed in none of the readings we have: their
numbers came from lists or other sources, and their pages could not be found
from the numbering (before 1973 the catalog is in title or claimant order, and
periodicals always are). `pages_borrowed.csv` lists the pages that could be
located and have not yet been read.

Headings of periodicals had also picked up the page's running head and the
one-line "X. Consult Copyright Office." cross-references printed above the real
heading; `clean_headings.py` keeps only what follows the last of them (3,698
rows).

The remaining pages with no entries in years whose count falls short of the
printed total were checked by eye. They are blank in the scanned copies, not
bad scans; some carry a title or section page but no renewals. Most are
harmless, but the 15 blank pages of the July–December 1971 music volume
(pp. 2608–2637) are not: the alphabetical run jumps across each of them
(JEANNIE to LADY'S LAMENT, PING-PONG to EL REMERO), the renewal-number sequence
for July–December 1971 has about 700 more gaps than other years, and the volume
is 715 short of its printed total of 5,034. Those pages were left unprinted in the Internet Archive's copy; HathiTrust's
copy (mdp.39015030755162) has them, and `merge_hathi_pages.py` added 726
renewals from its Google OCR text, each one a number missing from the
sequence and dated where its neighbours are. That brings the volume to its
printed total and the 1971 numbering gaps down to the usual level; titles from
Google's OCR can have their words out of order, so these rows are listed in
`rechecks.csv`. A second reading of the same pages with LightOn 4B gave clean
titles but unreliable numbers on this degraded scan (about 40% of its renewal
numbers belong to renewals printed elsewhere, and some repeat on a page), so it
was used only for titles, credits and claimant text, and only where its entry
matched a Google-read row by renewal number and registration number or ©
date (212 rows; `titles_from_reread.py`). The four readings of these pages
(Google, tesseract, LightOn 4B and GLM-OCR) were then compared field by field
(`vote_readers.py`): a value at least two readers agree on is used. On this
scan they seldom agree on registration numbers (LightOn matches Google's in
about a quarter of the entries both read), so only 33 rows were confirmed this
way and 53 corrected. All 17 pages were then read from the page images by Claude Sonnet
(`merge_vision_reads.py`, `add_vision_new.py`; its transcriptions are in
`data/vision_reads/`): its value for a field is used when another reading
agrees with it, or when the field was empty and the value passes the date
checks. 290 rows were confirmed this way, 19 renewals Google's OCR had missed
were added, and the rows still incomplete fell from 464 to 137. Sonnet marked
digits it could not read with "?"; where only one missing renewal number fits
such a pattern and its date, that number was used, otherwise the entry was
left out (about 140).
All are listed in `data/pages_to_review.csv` with what was found.

Six pages that were still empty and turned out to have entries (dense
periodical issue runs and poorly scanned 1974–75 music pages) were read by eye
from the page images: 734 renewals, 590 of them new
(`data/pages_read_by_eye.csv`, applied by `apply_manual.py`). On page 402 of
the 1969 periodicals volume this corrected 77 New York Times renewals that the
OCR had paired with the wrong registrations.

Printed page numbers misread by OCR (often the running head's year) were
repaired from the scan sequence (`fix_pages.py`).

## 4. Filling gaps with a local language model

The renewals still incomplete after step 3 (23,377 at the time) were given to a local
language model (Qwen3 14B, run in Ollama; `tools/cce_local_parse.py`), with the
entry text, neighbouring text and the MinerU reading of the page. Its answers
were accepted only where the rule parser had left a field empty, and only if:

* the registration number is the last one printed before that renewal number in
  the text;
* the © date appears in the same stretch of text;
* the renewal date is printed next to the renewal number;
* the dates fit the catalog year and the 28-year pattern;
* the renewal is not inside a printed range of renewal numbers (where the model
  tended to take the first date in the list);
* the registration number is not a misread renewal number.

On a 150-renewal benchmark, values that passed these checks were wrong about
1 time in 125. 8,439 renewals have at least one field filled this way; they are
marked in `notes` and listed as medium-priority rechecks.

A vision model (Qwen3-VL 8B) was also tested on the page images but not used: it
too often took values from the neighbouring line.

## 5. Book renewals from Stanford

`tools/pipeline/merge_stanford.py` adds the 1950–77 book renewals from
Stanford's Copyright Renewal Database (133,617 R numbers in the 2017 file;
its 112,831 RE numbers are already in the Copyright Office data). 129,254 were
new and were added as they are, with Stanford's claimant text parsed into
names and codes the same way as ours. The rest were already here and are
handled as described in [catalog-third-series.md](catalog-third-series.md).
Stanford rows have no page link, since they come from a transcription rather
than a page image.

The same step strips the catalog's section heading ("RENEWAL REGISTRATIONS …
are interfiled.") from 330 titles where the parser had attached it to the first
entry on a page.

## 6. Works of art: Project Gutenberg

Distributed Proofreaders transcribed the works of art section for
1951–77 for Project Gutenberg. `tools/pipeline/gutenberg_renewals.py` reads
those texts with the same entry parser, and `merge_gutenberg.py` merges them:

* 9,820 renewals are in both. For these the Gutenberg reading of the numbers,
  dates, title, credits and claimants is used, since it was proofread against
  the page, unless a Gutenberg date fails the 28-year or catalog-year check and
  ours passes (e.g. R92407, renewed "1992-03-27" in the transcription).
* The two agreed on the registration number 99% of the time once ranges were
  expanded properly. In the 118
  renewals where they still differ our OCR value is kept in `notes`.
* 28 renewal numbers are in Gutenberg's art section and in another section here;
  both are kept and listed for checking.
* 3 renewals were only in Gutenberg and were added; 1,206 rechecks were cleared.
* Gutenberg does not include the separate commercial prints and labels section,
  so about 1,960 renewals there rest on our OCR alone.

## 7. Part 1 renewals from NYPL

NYPL's cce-renewals project parsed Project Gutenberg's transcriptions of Part 1
(books, pamphlets and contributions to periodicals) into one row per renewal
and registration. `tools/pipeline/merge_nypl.py` merges it:

* 37,300 renewals were new here, almost all class B contributions to
  periodicals (1,000–2,400 a year from 1953), which Part 1 lists and the
  periodicals sections do not.
* 121,380 Stanford book renewals were confirmed; for 3,993 NYPL's registration
  number or date was used instead (Stanford often repeats the first number of a
  range, or pairs an interim AI number's date with the later A number).
* 579 of the Stanford "Superman" and serial-story rows flagged as suspect
  were confirmed by NYPL, which has 551 Superman renewals in 1974 under numbers
  that collide with nothing else; the flag was cleared for those.
* 6,017 renewals transcribed here by OCR agreed with NYPL; for 636 (mostly
  the 1950 combined volume, where our pairing of ranges was weakest) NYPL's
  proofread reading was used. 1,327 renewal numbers are in NYPL's data for a
  registration of a different class than ours, so one source has misread the
  number; both are kept and listed.
* Additional registrations of a renewal (an AI or AF before its A) are listed
  in `notes`.

Whether the periodicals sections' printed totals for 1955–60 included these
Part 1 contributions is still open: adding them brings 1956–58 close to the
printed figures (1957: 3,751 against 3,734), but overshoots 1955 and does not
match the 1961–72 totals, which are already close without them.

## 8. What to expect

* **Renewal numbers** are the most reliable field: every one was read by at
  least two OCR families or checked against the sequence.
* **Registration numbers** most often confuse EP/EF and 1/l/I; where readings
  disagreed the majority value is used.
* **Titles** are as printed, with OCR errors in unusual words and diacritics.
* **Claimant names** from the rule parser are as printed; those filled by the
  local model are noisier.
* **Periodical headings** carried down to issue lines should be treated as
  likely, not certain.
* **Coverage** against the printed totals is discussed in
  [catalog-third-series.md](catalog-third-series.md#the-printed-totals).
