# The Catalog of Copyright Entries, Third Series

## The catalog

The *Catalog of Copyright Entries* (CCE) is the published record of copyright
registrations in the United States. A Copyright Office study prepared for the
1960s revision of the copyright law describes it as "the published form of the
official U.S. record of works deposited and registered for copyright, and of
registrations of claims for the renewal of copyright in previously registered
works," published serially since 1891 (Dunne & Rogers, *The Catalog of Copyright
Entries*, Copyright Law Revision Study No. 21 (1960), p. 55).

* **1891–1906**: issued as the *Catalog of Title Entries* under section 4 of the
  International Copyright Act of 1891, to help the Treasury stop imports of
  unauthorized editions; retitled *Catalog of Copyright Entries* in July 1906
  (Study 21, pp. 57–58).
* **1906–1946**: the "New Series", issued in parts by class. Section 56 of the 1909 Act (later 17 U.S.C. § 210) required the
  Register to print the catalog and made it "prima facie evidence of the facts
  stated therein as regards any copyright registration" (Study 21, p. 59).
* **1947–1977**: **Third Series**, the subject of this dataset. After the Office's
  reorganization from 1945 the catalog was "improved in content and issued
  semiannually" (Study 21, p. 60).
* **1978–1982**: Fourth Series, under the 1976 Act, after which the printed
  catalog ended and the Office's online records took over.

## Parts of the Third Series

The Third Series was issued in parts by class of work, each part normally in two
numbers a year (January–June and July–December). The renewal registrations
appear as follows:

| Years | Where the renewals are printed |
|---|---|
| 1947–1950 | Two separate renewal volumes: **Part 14A**, renewals of all classes except music, and **Part 14B**, music renewals. Annual (1950 also has a Jan–Jun 14B). |
| 1951–1977 | A **renewal section at the end of each class's part**: Part 1 / 1A books, Part 1B contributions to periodicals (to 1953), Part 2 periodicals, Parts 3–4 drama, Part 5 / 5C music, Part 6 maps, Parts 7–11A works of art, reproductions, technical drawings and photographs, Part 11B commercial prints and labels, Parts 12–13 motion pictures. |
| 1978 | Quarterly and half-yearly parts of the Fourth Series still list some renewals made under the 1909 Act (performing arts, serials, visual arts). |

`data/sources.csv` lists every volume used, the page where its renewal section
begins, and where the scan came from (Internet Archive, HathiTrust or Google
Books, mostly through the Online Books Page).

This project transcribed every class except books. Book renewals for 1950–1977
(Part 1) were transcribed by Project Gutenberg and are in Stanford's Copyright
Renewal Database; they are merged into this dataset from Stanford's data file,
marked with their source. The book renewals printed in the 1947–50 Part 14A
volumes were transcribed here, since they share those volumes with the other
classes.

Where a renewal number is in both (mostly 1950, and books listed in the class
parts), our reading is kept and Stanford's is recorded in `notes`; 1,635 agree
on the registration number and 2,691 do not, and the disagreements are in
`rechecks.csv`. The disagreements go both ways. One case is systematic: about
2,250 "Superman (In New York post …)" strip renewals of 1974 carry renewal
numbers in Stanford's file that mostly belong to other works in the music,
periodicals and drama sections; these and two similar serialized-story series
are flagged as suspect.

Part 1 also carried the renewals of contributions to periodicals (class B
registrations, earlier A5), which the periodicals sections do not repeat. These
are merged from NYPL's cce-renewals data; see [methodology.md](methodology.md).

The works of art section for 1951–77 has also been transcribed by Project
Gutenberg, and that proofread transcription was used to check and correct the
OCR reading here (see [methodology.md](methodology.md)).

## How a renewal section is arranged

* **Order.** Entries are arranged alphabetically, usually by title (music, film,
  periodicals) or by author with titles beneath (drama, art, some books). In the
  later music volumes (1973 on) entries are arranged so that renewal numbers run
  in order down each page, and each page carries a running head giving its range
  of renewal numbers, e.g. "R615100 – R615192".
* **Columns.** Pages are printed in two or three columns.
* **Running heads.** Class name, "RENEWAL REGISTRATIONS", the period covered and
  the page number. In 1973 and later volumes each entry also begins with its own
  renewal number on a line by itself ("R594990.").
* **Headings.** Periodicals and motion-picture series are listed under a heading
  giving the title and the owner ("HOUSE AND GARDEN. © The Condé Nast
  Publications, Inc. (PCW)"), with one line per issue or episode below. A long
  heading is repeated at the top of the next column with "-Con.".
* **Cross-references.** "SEE" references point from variant titles and
  pseudonyms to the main entry.
* **The disclaimer.** Later volumes print a reminder that "These entries alone
  may not reflect the complete Copyright Office record pertaining to a particular
  work."

The format of a single entry is described in [entry-format.md](entry-format.md).

## Renewal numbers

Renewal registrations have their own number series, prefixed **R**, shared by
all classes and assigned in the order the Office processed the claims. The
current series began at R1 on January 1, 1946 (see
[registration-numbers.md](registration-numbers.md)); by the end of 1977 it had
passed R685,000. Because the series is shared, the numbers within one class's
renewal section are not consecutive, and a class's section in one half-year can
be checked only against the renewal dates, not against a run of numbers. From
January 1, 1978, renewals were numbered in a new **RE** series.

A few volumes also contain **RR** numbers, a separate series for renewals of
prints and labels registered under the Act of July 31, 1939 (1940–45).

## The renewal term

Under section 24 of the 1909 Act, copyright lasted 28 years from publication (or
registration, for unpublished works) and could be renewed for a second 28 years
by a claim registered within the last year of the first term. So the renewals in
a catalog year are mostly for works from 27–28 years earlier: the 1960 volumes
renew works of 1932–33. The right to renew went to the author, or if the author
was dead to the widow, widower or children, then the executors, then the next of
kin; the proprietor could renew posthumous works, composite works such as
periodicals and encyclopedias, works copyrighted by a corporate body, and works
made for hire. The claimant codes in the entries name which of these the
claimant was (see [entry-format.md](entry-format.md#claimants)).

The 1976 Act kept the renewal system for works in their first term on January 1,
1978, and extended the renewal term to 47 years; the Copyright Renewal Act of
1992 made renewal automatic for works first published 1964–1977. Those later
renewals are in the Copyright Office's records rather than the printed catalog.

## The printed totals

Each catalog part reports how many renewals it lists, and the Copyright Office's
annual reports give the same figures. `data/catalog_counts.csv` has them;
`data/coverage.csv` compares them with the renewals in this dataset.

The totals are close but not exact entry counts. The 1975 music volume itself
notes that its figures "do not necessarily represent the exact number of
entries in this issue." Music, drama, film and maps agree within about 1% over
the whole period.

The large gap is in **periodicals**, and it is in what the totals count rather
than in missing entries. For 1955–60 every renewal page was read again with a
second OCR model (MinerU) and gave the same renewal numbers as the first reading,
page for page; the Internet Archive's own OCR of those volumes has almost no
renewal numbers that are not already in the data.

From the July–December 1955 volume to the July–December 1960 volume, the
printed periodicals total matches the periodicals section *plus* the renewals of
contributions to periodicals, which are printed with the books in Part 1 (taken
here from NYPL's transcription). Half by half, the difference falls from
500–1,100 to under about 200 (the worst is January–June 1960, at −359). Before
mid-1955 and from 1961, the total matches the periodicals section alone, and
adding the contributions overshoots by 500–700. So for those eleven half-years
the catalog counted contributions in the periodicals figure. `data/coverage.csv`
notes this on the affected years. The gap that is left (about 100–350 a
half-year in 1956–60) has not been explained.

## References

* Elizabeth K. Dunne & Joseph W. Rogers, *The Catalog of Copyright Entries*,
  Copyright Law Revision Study No. 21, Senate Committee on the Judiciary, 86th
  Cong., 2d Sess. (Committee Print 1960).
* U.S. Copyright Office, "Classes by Date" (card-catalog guide to registration
  classes and number series), in the Copyright Card Catalog documentation.
* The Online Books Page, "Catalog of Copyright Entries" listing,
  onlinebooks.library.upenn.edu/cce/.
