# How a renewal entry is written

These are the conventions the Copyright Office followed in the renewal sections
of the Third Series, as observed across the 1947–1977 volumes. They are what the
parser in `tools/parse_entries.py` implements.

## The two layouts

Every renewal entry has the same parts: a **description** of the work, the
**original registration** (© date and registration number), the **claimant**
with a code for the basis of the claim, and the **renewal** (renewal date and
renewal number). The order changed in the early 1950s.

**To about 1953**: description, original registration, then renewal number,
renewal date and claimant:

```
SWEET SUFFOLK OWL; w Thomas Vauter, m Elizabeth Poston. © 3Dec25, E630815.
  R106009, 9Jan53, Elizabeth Poston (A)
```

The 1947 volumes add the claimant's town ("Henry C. Fox (E), New York.") and
separate the parts with semicolons ("R15434; 28Feb47; Henry C. Fox (E)").

**From about 1953**: description, original registration, claimant, then renewal
date and renewal number:

```
CAN'T STAND NO MORE; w & m Reginald Alexander Beane. © 21Apr43; EU331418.
  Reginald Beane (A); 22Apr70; R483521.
```

**From 1973** each entry is also headed by its own renewal number on a line of
its own, and titles are no longer in capitals:

```
R622632.
First act finale. From Kiss me, Kate. w & m Cole Porter. © 4Jan49; EU152682.
  John F. Wharton & United States Trust Company of New York (E); 5Jan76; R622632.
```

## The description

* **Title** first, in capitals until 1972. In music a semicolon follows the
  title; elsewhere a period or comma.
* **Credits**: `w` words, `m` music, `w & m` words and music, `arr.` arranger,
  `by`, `[by]`, `ed.`, `comp.`; translators and foreign-language credits are given
  as printed ("Letra y musica de …", "Paroles: … musique: …").
* **Form and medium**: `pf.` piano, `orch.` orchestra, `pts.` parts, `S.S.A.`,
  `T.T.B.B.`, "a photoplay in seven reels", "a motion picture in one reel".
* **Source**: "from *Show title*", "(In *Collection*, v. 26, no. 3)".
* **`NM:`** "new matter": what a derivative registration covers ("NM: arr.",
  "NM: compilation & arrangements").
* **`© on arr.`**, **`© on new material`**, **`© on Italian & Spanish w`**: the
  original registration covered only that part of the work.
* **`pseud.`**: "Vernon Duke, pseud. of Vladimir Dukelsky".

## The original registration

`© 26Sep49; EU180037.` The © date is the date of publication (or of registration
for an unpublished work); the number is the registration number, explained in
[registration-numbers.md](registration-numbers.md). Commercial prints and labels
may give "Label 32038" instead. A work registered more than once lists each:
"© 11Jun26, 13Jul26; E639865, 646422."

## Claimants

The claimant's name is followed by a code in parentheses giving the statutory
basis of the renewal claim under section 24 of the 1909 Act:

| Code | Claimant |
|---|---|
| A | the author |
| W | the author's widow or widower |
| C | the author's child or children |
| E | the author's executor(s) |
| NK | the author's next of kin (no will) |
| PWH | proprietor of a work made for hire |
| PCW | proprietor of a composite work (periodicals, encyclopedias, collections) |
| PPW | proprietor of a posthumous work |
| PCB | proprietor of a work copyrighted by a corporate body otherwise than as assignee or licensee of the author |
| P | proprietor (prints, labels and some early entries) |

A code can name whose claim it is when the work has several authors: "(A of m)"
the author of the music, "(W of R. P. Weston)", "(C of A. Somervell)",
"(PWH of G. J. Trinkaus)" for an arrangement made for hire. Several claimants
sharing one basis are listed before a single code, with a plural where the
catalog uses one ("A's", "E's", "W's"). A claimant's name may include the
relationship to an earlier company ("Metro-Goldwyn-Mayer, Inc., as successor in
interest to Loew's, Inc."; "Repix, Inc., wholly owned subsidiary of National
Telefilm Associates, Inc.").

In periodical and series entries the claimant is given once, in the heading
("THE NEW YORKER. © The New Yorker Magazine, Inc. (PCW)"), and applies to every
issue listed under it.

## The renewal

`5Jan76; R622632.` The renewal date is the date the claim was registered; the
R number is the renewal registration number. A few entries add a statutory
citation after the date, e.g. "4Jun56 (17USC sec. 216)".

## Periodicals and series

A periodical is entered once under its title and owner, with one line per issue:

```
DOC SAVAGE. © Conde Nast Publications, Inc. (PCW)
  v.19, no.
  1, Mar42. © 20Feb42; B531815. 17Mar69; R457329.
  2, Apr42. © 20Mar42; B535873. 2Apr69; R459176.
```

Where many issues were renewed together, the catalog lists the © dates and
registration numbers in order and gives a **range** of renewal numbers, which
are assigned to the issues in the same order:

```
v.14, no.10-12, v.15, no.1-3, 5-9, Dec. 1931-May 1932. © 12Nov31, B133827;
  12Dec31, B137622; … 12Oct32, B168823. 9Nov59; R245888-245893, R245895-245899.
```

A daily newspaper may list a whole month: "v. 92, no. 31427-31457, Dec. 1-31,
1932. © 1Dec32, B174152; 2Dec32, B174153; … R266527-266557." A registration-number
range ("© 1Dec20 … 31Dec20, B473491-473521") is paired the same way.

Motion-picture series (newsreels, cartoon series, serial chapters) follow the
same pattern: under the heading "THE PHANTOM, a series of photoplays by Columbia
Pictures Corp. 2 reels each." each chapter is a line such as "3. © 28Sep43;
M13982. 27Aug71; R511890." The chapter line alone names neither the work nor the
claimant; both come from the heading, which may be on an earlier column or page.

## Author and firm headings

Drama, works of art, maps and some book entries are grouped under the author or
firm in capitals, with each title beneath:

```
KELLY, GEORGE.
  Behold the bridegroom, a play in three acts. © 10Mar28; D83173.
  George Kelly (A); 16Dec55; R161073.
```

## Cross-references

```
BARUSKA POLKA. See BARBARA POLKA.
SONATE EN UT MAJEUR. SEE Andante sostenuto.
(See also Whacks museum; 16Nov60; R266156)
```

Cross-references carry no registration of their own. In the data a "see also"
that cites a renewal number is kept as its own row, marked `see also`.

## Dates

Dates are written day–month–year without spaces: `1Nov76`, `30Oct33`. OCR
commonly turns "Oct" into "0ct" ("10ct48" is 1Oct48, "300ct47" is 30Oct47) and
"l" into "1".
