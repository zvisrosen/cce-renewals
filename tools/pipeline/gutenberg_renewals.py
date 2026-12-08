"""Parse Project Gutenberg transcriptions of CCE renewal sections into rows.

    from gutenberg_renewals import parse_file
    rows = parse_file(path, ebook="54152", cls="art")

Works on the "U.S. Copyright Renewals: <class> <years>" ebooks: sections headed
"JAN-JUN 1951 RENEWALS" (or "JANUARY-JUNE 1965 RENEWAL REGISTRATIONS"),
headings in capitals, entries separated by blank lines. Each entry is parsed
with parse_entries.parse_entry, the same parser used for the OCR text.
"""
import re, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
from parse_entries import parse_entry, tidy

SECTION = re.compile(r"^\s*(JAN(?:UARY)?\s*[-–]\s*JUNE?|JUL(?:Y)?\s*[-–]\s*DEC(?:EMBER)?)\s+(\d{4})\s+RENEWAL", re.I)
RNUM = re.compile(r"\bR\s?\d{3,6}\b")


def blocks(text):
    cur = []
    for line in text.split("\n"):
        if line.strip():
            cur.append(line)
        elif cur:
            yield "\n".join(cur); cur = []
    if cur:
        yield "\n".join(cur)


def parse_file(path, ebook, cls):
    t = Path(path).read_text(encoding="utf-8-sig").replace("\r", "")
    a = t.find("*** START OF"); a = t.find("\n", a) if a >= 0 else 0
    b = t.find("*** END OF"); t = t[a:b if b > 0 else None]
    # stop at the transcriber's notes / errata table
    for pat in (r"\n\s*(?:TRANSCRIBER|Transcriber)['’]?s? [Nn]otes?", r"\n[^\n]*Changed From\s+Changed To"):
        m = re.search(pat, t)
        if m:
            t = t[:m.start()]
    rows, year, half, head, lead = [], None, None, "", None
    for blk in blocks(t):
        line0 = blk.strip().split("\n")[0]
        s = SECTION.match(line0)
        if s:
            year = s.group(2); half = "JanJun" if s.group(1).upper().startswith("JAN") else "JulDec"
            head = ""; continue
        if not year or set(blk.strip()) <= set("-") or "These entries alone may not reflect" in blk:
            continue
        if re.fullmatch(r"\s*R\s?\d+\.?\s*", blk):          # 1973+ leading renewal number
            lead = re.sub(r"[^R\d]", "", blk); continue
        if not RNUM.search(blk):
            if "©" not in blk and len(blk) < 200 and blk.strip() == blk.strip().upper() and re.search(r"[A-Z]", blk):
                head = tidy(blk.strip())
            continue
        got = parse_entry({"text": blk, "r_numbers": ";".join(x.replace(" ", "") for x in RNUM.findall(blk)),
                              "class": cls, "year": year})
        if lead and len(got) == 1 and got[0]["r"] != lead:
            got[0]["note_g"] = f"renewal number printed {got[0]['r']} at the end of the entry, {lead} above it"
            got[0]["r"] = lead
        lead = None
        for r in got:
            r.update({"catalog_year": year, "catalog_half": half, "heading_g": head, "text": blk.strip(),
                      "ebook": ebook})
            rows.append(r)
    return rows
