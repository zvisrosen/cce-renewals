#!/usr/bin/env python3
r"""
cce_compare.py (v2) - vote on the CCE renewal transcriptions field by field, and
say which pages need transcribing again.

Readings (any number, in order of trust; the first supplies page numbers and,
normally, the entry boundaries):
  --readings  F:\cce_renewals_ocr_LightOnOCR-3-0-8b  F:\cce_renewals_ocr_glm-ocr  [F:\cce_renewals_ocr_4b ...]
A reading may cover only some pages (a re-run of the bad pages with another model):
it votes where it has the page and is ignored elsewhere.

Plus a third, independent reading where one exists: the PDF's own text layer
(saved by cce_transcribe as pNNNN.textlayer.txt) or the archive.org OCR fetched by
cce_ia_ocr.py. Online Books PDFs are cut from archive.org volumes; with --manifest
their archive.org item is looked up, and pages are matched by content.

How it decides
  Each reading of a page is reduced to its sequence of fields - renewal numbers
  (R, RR; ranges expanded), registration numbers (A814757, EP13973, LP1229 ...),
  dates (21Jan25) - and the sequences are aligned with the first reading's. Each
  field then gets one vote from every reading that has it at that point:
    all readings agree            -> agree
    a majority                    -> confirmed, or corrected to the majority value
    a tie                         -> registration numbers go to the series check
                                     (prefix used in this section? number in line
                                     with its series at that date?); else flagged
    only one reading has it       -> flagged (or "single" if no other reading
                                     has the page at all)
  A field the first reading missed is added when two other readings have it.
  Because the vote is on aligned sequences, it does not matter how each model
  divided the page into entries (periodical issues, film series, merged lines).

Checks after the vote
  - renewal number against renewal date ("10Dec75; R620730"): numbers rise with
    the date; one far from others of the same week is flagged
  - a cross-reference ("R91609. SEE ...") must repeat a main entry's number
  - distinct renewal numbers counted against the catalog's reported totals

Pages
  A page whose reading looped, came back empty or as a table, or where the
  readings disagree widely, is listed in redo_pages.csv. A broken first reading is
  replaced on that page by the next healthy one. Re-run those pages with another
  model and add its folder to --readings:
     python cce_transcribe.py --input F:\cce_renewals --model richardyoung/lightonocr-3-4b
            --pages-file F:\cce_compare\redo_pages.csv
     python cce_compare.py --readings ...0-8b ...glm-ocr F:\cce_renewals_ocr ...

Output (--out)
  entries.csv     one row per entry, fields as voted, status, page link, text
  disputes.csv    every field not unanimously agreed: each reading's value, the
                  decision and why, and the words around it
  pages.csv       per page: readings used, agreement, problems, flags, verdict
  redo_pages.csv  source,index of pages to transcribe again (--pages-file)
  summary.csv     per source: renewals counted vs reported, agreement, flags
"""
import argparse
import collections
import csv
import difflib
import gzip
import json
import re
import statistics
from datetime import date
from pathlib import Path

MONTHS = {m: i for i, m in enumerate("Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split(), 1)}

# ── Fields ───────────────────────────────────────────────────────────────────

R_RX = re.compile(r"\b(RR|R)\s?(\d{1,6})(?:\s?-\s?(?:RR|R)?\s?(\d{1,6}))?\b")
REG_RX = re.compile(r"\b(?!RR?\s?\d)([A-Z]{1,3})(?:(5|0|I)-|-)?\s?(\d{2,7})\b")
DATE_RX = re.compile(r"(?<![\dA-Za-z])([0-9lI]{1,2})\s?([A-Z0][a-z]{2})\.?\s?([0-9lIO]{2})(?![\d])")
NUM_FIX = re.compile(r"\b(RR|[A-Z]{1,3})(-?)([0-9lIO]{3,7})\b")
INLINE_LOOP = re.compile(r"(.{10,80}?)(?:\s*\1){4,}")
NOT_REG = {"IN", "NO", "OF", "TO", "AT", "ON", "BY", "VOL", "PT", "OP", "NOS", "BK", "CH", "SEC", "ART", "AND", "THE"}


def _numfix(m: re.Match) -> str:
    digits = m.group(3)
    if sum(c.isdigit() for c in digits) < 2 or digits.isdigit():
        return m.group(0)
    return m.group(1) + m.group(2) + digits.replace("l", "1").replace("I", "1").replace("O", "0")


def norm_text(t: str) -> str:
    t = t.replace("\u2013", "-").replace("\u2014", "-").replace("\u00a0", " ")
    t = NUM_FIX.sub(_numfix, t)                    # "Ll083" -> "L1083", "R9ll56" -> "R91156"
    t = re.sub(r"(\d)Ju1(\d\d)\b", r"\1Jul\2", t)
    t = re.sub(r"\s+([,.;:)])", r"\1", t)          # "R92269 ," -> "R92269,"
    t = re.sub(r"\b(RR|R)\s+(\d)", r"\1\2", t)
    return t


def fields_pos(t: str, normalised: bool = False) -> list[tuple[int, str, str]]:
    """(position, type, value) for every field, in reading order."""
    if not normalised:
        t = norm_text(t)
    out = []
    for m in R_RX.finditer(t):
        pre, a, b = m.groups()
        if b:
            lo = int(a)
            hi = int(a[:len(a) - len(b)] + b) if len(b) < len(a) else int(b)
            if 0 < hi - lo <= 200:
                out += [(m.start(), "R", f"{pre}{x}") for x in range(lo, hi + 1)]
                continue
            out += [(m.start(), "R", f"{pre}{a}"), (m.start(), "R", f"{pre}{b}")]
        else:
            out.append((m.start(), "R", f"{pre}{a}"))
    for m in REG_RX.finditer(t):
        pre, mid, num = m.groups()
        if pre not in ("R", "RR") and pre not in NOT_REG:
            out.append((m.start(), "REG", f"{pre}{mid + '-' if mid else ''}{num}"))
    for m in DATE_RX.finditer(t):
        d, mo, y = m.groups()
        mo = "O" + mo[1:] if mo[0] == "0" else mo
        if mo not in MONTHS:
            continue
        d = d.replace("l", "1").replace("I", "1")
        y = y.replace("l", "1").replace("I", "1").replace("O", "0")
        if d.isdigit() and y.isdigit() and 1 <= int(d) <= 31:
            out.append((m.start(), "DATE", f"{int(d)}{mo}{y}"))
    return sorted(out, key=lambda x: (x[0], x[1]))


def date_ord(d: str):
    m = re.fullmatch(r"(\d{1,2})([A-Z][a-z]{2})(\d{2})", d)
    if not m or m.group(2) not in MONTHS:
        return None
    try:
        return date(1900 + int(m.group(3)), MONTHS[m.group(2)], int(m.group(1))).toordinal()
    except ValueError:
        return None


def renewal_pairs(t: str) -> list[tuple[str, str]]:
    """(R number, renewal date) as printed next to each other: "10Dec75; R620730"
    (date first, 1954 on) or "R89105, 18Jan52" (number first, earlier)."""
    t = norm_text(t)
    out, seen = [], set()
    for m in re.finditer(r"([0-9]{1,2}[A-Z][a-z]{2}[0-9]{2})[;,]?\s*(RR?\d{3,6})\b", t):
        out.append((m.group(2), m.group(1)))
        seen.add(m.start(2))
    for m in re.finditer(r"\b(RR?\d{3,6})[,;]\s*([0-9]{1,2}[A-Z][a-z]{2}[0-9]{2})\b", t):
        if m.start(1) not in seen:
            out.append((m.group(1), m.group(2)))
    return out


# prefixes a section's registration numbers can have
SECTION_PREFIXES = {
    "film": {"L", "LP", "LU", "M", "MP", "MU"},
    "music": {"E", "EP", "EU", "EF", "EFO"},
}

# ── Page text ────────────────────────────────────────────────────────────────


def split_parts(text: str):
    bits = re.split(r"^--- (header|footer|column (\d+)) ---\s*$", text, flags=re.M)
    if len(bits) == 1:
        return [("1", text)]
    out = [("1", bits[0])] if bits[0].strip() else []
    for i in range(1, len(bits), 3):
        out.append((bits[i] if bits[i] in ("header", "footer") else bits[i + 1], bits[i + 2]))
    return out


def clean_columns(raw: str):
    """[(column, text)] without head/foot, markup or loops; and the problems found."""
    issues = set()
    cols = []
    for col, body in split_parts(raw):
        if col in ("header", "footer"):
            continue
        if re.search(r"<(table|td|tr|p)\b", body, flags=re.I):
            issues.add("html")
            body = re.sub(r"</?(p|br|tr|td|th|li|div)[^>]*>", "\n", body, flags=re.I)
            body = re.sub(r"<[^>]+>", "", body)
        body = re.sub(r"^\s*(#+\s*|[-*]\s+|>\s*)", "", body, flags=re.M)
        body = re.sub(r"\*\*|__", "", body)
        body = re.sub(r"^\s*-{3,}\s*$", "", body, flags=re.M)
        lines = []
        for l in body.split("\n"):
            if len(l) > 200:
                m = INLINE_LOOP.search(l)
                if m:
                    issues.add("loop")
                    lines.append(l[:m.start() + len(m.group(1))])
                    break
            lines.append(l)
        else:
            if len(lines) > 8:
                ks = [re.sub(r"\s+", " ", l.strip()) for l in lines if l.strip()]
                if ks and collections.Counter(ks).most_common(1)[0][1] >= 6 and \
                        len(collections.Counter(ks).most_common(1)[0][0]) >= 15:
                    run = max((sum(1 for _ in g) for _, g in __import__("itertools").groupby(ks)), default=1)
                    if run >= 4:
                        issues.add("loop")
        cols.append((col, "\n".join(lines)))
    if not any(c.strip() for _, c in cols):
        issues.add("empty")
    return cols, issues


def page_tokens(cols):
    """Field tokens of a whole page, in reading order: (col, pos, type, value, text)."""
    toks = []
    for col, body in cols:
        nt = norm_text(body)
        for pos, typ, v in fields_pos(nt, normalised=True):
            toks.append((col, pos, typ, v, nt))
    return toks


class Reading:
    def __init__(self, root: Path, name: str, label: str):
        self.dir = root / name
        self.label = label
        self.exists = (self.dir / "pages.jsonl").exists()
        self.pages = {}
        if self.exists:
            for l in (self.dir / "pages.jsonl").read_text(encoding="utf-8").splitlines():
                if l.strip():
                    r = json.loads(l)
                    self.pages[r["index"]] = r
        self.meta = {}
        streams = list(self.dir.glob("*.md")) if self.exists else []
        if streams:
            first = streams[0].open(encoding="utf-8").readline()
            m = re.search(r"; (\{.*\}) -->", first)
            if m:
                try:
                    self.meta = json.loads(m.group(1))
                except ValueError:
                    pass
        self._cache = {}

    def raw(self, i: int) -> str:
        p = self.dir / "pages" / f"p{i:04d}.md"
        return p.read_text(encoding="utf-8") if p.exists() else ""

    def page(self, i: int):
        if i not in self._cache:
            raw = self.raw(i)
            self._cache[i] = clean_columns(raw) if raw.strip() else ([], {"missing"})
        return self._cache[i]

    def textlayer(self, i: int):
        p = self.dir / "pages" / f"p{i:04d}.textlayer.txt"
        return p.read_text(encoding="utf-8") if p.exists() else None

# ── Third reading ────────────────────────────────────────────────────────────


def third_pages(prim: Reading, others, ia_dir, manifest):
    """{page index: text} from the text layer or archive.org OCR, and a label."""
    pages = {}
    for i in prim.pages:
        t = prim.textlayer(i) or next((o.textlayer(i) for o in others if o.exists and o.textlayer(i)), None)
        if t:
            pages[i] = t
    if pages:
        return pages, "pdf text layer"
    item = prim.meta.get("ia_item")
    if not item and manifest:
        y, h, c = str(prim.meta.get("year", "")), prim.meta.get("half", ""), prim.meta.get("cls", "")
        item = manifest.get((y, h, c)) or next((v for (yy, hh, cc), v in manifest.items()
                                                 if yy == y and cc == c), None)
    if not (item and ia_dir and (ia_dir / f"{item}.json.gz").exists()):
        return {}, "none"
    with gzip.open(ia_dir / f"{item}.json.gz", "rt", encoding="utf-8") as f:
        ia = json.load(f)["pages"]
    # match pages by the numbers they share
    index = collections.defaultdict(set)
    for k, t in enumerate(ia):
        for _, typ, v in fields_pos(t):
            if typ in ("R", "REG") and len(v) >= 5:
                index[v].add(k)
    anchor = {}
    for i in prim.pages:
        cols, _ = prim.page(i)
        score = collections.Counter()
        for _, _, typ, v, _ in page_tokens(cols):
            if typ in ("R", "REG") and len(v) >= 5 and len(index.get(v, ())) <= 3:
                for k in index.get(v, ()):
                    score[k] += 1
        best = score.most_common(2)
        if best and best[0][1] >= 3 and (len(best) == 1 or best[0][1] >= 2 * best[1][1]):
            anchor[i] = best[0][0]
    if not anchor:
        return {}, "none"
    keys = sorted(anchor)
    out = {}
    for i in prim.pages:
        if i in anchor:
            out[i] = ia[anchor[i]]
            continue
        near = min(keys, key=lambda k: abs(k - i))
        j = anchor[near] + (i - near)
        if 0 <= j < len(ia):
            out[i] = ia[j]
    return out, f"archive.org OCR ({item}, {len(anchor)}/{len(prim.pages)} pages matched)"

# ── Entries (from the page's first healthy reading) ─────────────────────────


HEADING = re.compile(r"^(?!SEE\b|NM\b)[A-Z][A-Z'\-]{2,}(?:,| [A-Z(]|\.| [a-z])")
BASIS_END = re.compile(r"\((?:A|C|E|W|Wr|NK|PWH|PCB|PCW|PPW)[^()]*\)\s*$")


def split_headings(block: str):
    lines = block.split("\n")
    out, cur = [], []
    for l in lines:
        if cur and HEADING.match(l) and (BASIS_END.search(cur[-1]) or (
                re.search(r"[).]\s*$", cur[-1]) and R_RX.search(norm_text("\n".join(cur))))):
            out.append("\n".join(cur))
            cur = []
        cur.append(l)
    out.append("\n".join(cur))
    return out


def build_entries(page_cols: dict):
    """page_cols: {page: [(col, text)]} -> blocks, entries. A heading alone joins the
    entry below; the tail of an entry carried to the next column or page joins back."""
    blocks = []
    for pg in sorted(page_cols):
        for col, body in page_cols[pg]:
            first = True
            for b in re.split(r"\n\s*\n", body):
                b = "\n".join(l.rstrip() for l in b.strip().split("\n") if l.strip())
                if not b or re.fullmatch(r"[A-Z]\.?", b):
                    continue
                for piece in split_headings(b):
                    nt = norm_text(piece)
                    blocks.append({"id": len(blocks), "page": pg, "col": col, "text": piece, "nt": nt,
                                   "toks": fields_pos(nt, normalised=True), "top": first})
                    first = False
    entries, pending = [], None
    for b in blocks:
        has_r = any(t[1] == "R" for t in b["toks"])
        is_entry = has_r or "\u00a9" in b["text"] or BASIS_END.search(b["text"])
        prev = entries[-1] if entries else None
        if (not has_r and b["top"] and prev is not None and pending is None
                and "\u00a9" not in b["text"] and not HEADING.match(b["text"])
                and not re.search(r"\)\s*$|SEE .*\.\s*$", prev["text"])):
            prev["blocks"].append(b["id"])
            prev["text"] += "\n" + b["text"]
            continue
        if not is_entry:
            pending = pending or {"blocks": [], "text": "", "page": b["page"], "col": b["col"]}
            pending["blocks"].append(b["id"])
            pending["text"] = (pending["text"] + "\n" + b["text"]).strip()
            continue
        e = pending or {"blocks": [], "text": "", "page": b["page"], "col": b["col"]}
        pending = None
        e["blocks"].append(b["id"])
        e["text"] = (e["text"] + "\n" + b["text"]).strip()
        entries.append(e)
    if pending:
        entries.append(pending)
    for k, e in enumerate(entries):
        for bid in e["blocks"]:
            blocks[bid]["entry"] = k
    return blocks, entries

# ── Alignment and votes ─────────────────────────────────────────────────────


def align(a, b):
    """Map positions of token list a to b (same type only); return (mapping, extras of b)."""
    sa = [f"{t[2]}:{t[3]}" for t in a]
    sb = [f"{t[2]}:{t[3]}" for t in b]
    mapping, used = {}, set()
    sm = difflib.SequenceMatcher(None, sa, sb, autojunk=False)
    for op, i1, i2, j1, j2 in sm.get_opcodes():
        if op == "equal":
            for k in range(i2 - i1):
                mapping[i1 + k] = j1 + k
                used.add(j1 + k)
        elif op == "replace":
            for k in range(min(i2 - i1, j2 - j1)):
                if a[i1 + k][2] == b[j1 + k][2]:
                    mapping[i1 + k] = j1 + k
                    used.add(j1 + k)
    extras = [j for j in range(len(b)) if j not in used]
    return mapping, extras


def family(label: str) -> str:
    """Readings from the same model family make the same mistakes (all three LightOn
    sizes read R90839 as R90639), so a family's readings count as one vote."""
    l = label.lower()
    if "lighton" in l or l in ("default", ""):
        return "lighton"
    if "glm" in l:
        return "glm"
    return l


def nvotes(who) -> int:
    return len({family(w) for w in who})


def context(nt: str, pos: int, width: int = 70) -> str:
    return nt[max(0, pos - width):pos + width].replace("\n", " / ")


def split_reg(v):
    m = re.fullmatch(r"([A-Z]+)(?:\d-)?(\d+)", v)
    return (m.group(1), int(m.group(2))) if m else (v, None)


def compare_source(name, readings, ia_dir, manifest, counts):
    prim = readings[0]
    labels = [r.label for r in readings]
    third, third_kind = third_pages(prim, readings[1:], ia_dir, manifest)
    third_cache = {}

    def third_toks(i):
        if i not in third_cache:
            t = third.get(i)
            third_cache[i] = page_tokens([("1", t)]) if t else None
        return third_cache[i]

    # choose, page by page, the reading that supplies entries
    page_cols, page_src, page_issues = {}, {}, {}
    for i in sorted(prim.pages):
        chosen = None
        issues = {}
        for r in readings:
            if not r.exists:
                continue
            cols, iss = r.page(i)
            issues[r.label] = iss
            if chosen is None and not (iss & {"loop", "empty", "missing", "html"}):
                chosen = r
        if chosen is None:          # nothing healthy: take the first with any text
            chosen = next((r for r in readings if r.exists and "missing" not in r.page(i)[1]
                           and "empty" not in r.page(i)[1]), prim)
        page_cols[i] = chosen.page(i)[0]
        page_src[i] = chosen
        page_issues[i] = issues
    blocks, entries = build_entries(page_cols)
    by_page = collections.defaultdict(list)
    for b in blocks:
        by_page[b["page"]].append(b)

    voted = [{"R": [], "REG": [], "DATE": []} for _ in entries]
    notes = [[] for _ in entries]
    flags_n = [0] * len(entries)
    disputes, page_rows = [], []
    rec_of = lambda i: prim.pages.get(i, {})

    def dispute(i, entry, field, first_val, chosen, decision, votes, why, ctx):
        rec = rec_of(i)
        disputes.append({"entry_id": f"{name}#{entry}" if entry is not None else "", "source": name,
                         "page_index": i, "scan": rec.get("scan", ""), "printed_page": rec.get("printed_page", ""),
                         "link": rec.get("link", ""), "field": field, "first_reading": first_val,
                         "chosen": chosen, "decision": decision, "votes": votes, "why": why, "context": ctx,
                         "_entry": entry})

    for i in sorted(prim.pages):
        src = page_src[i]
        P = [(b["id"], pos, typ, v, b["nt"]) for b in by_page[i] for pos, typ, v in b["toks"]]
        others = []
        for r in readings:
            if r is src or not r.exists:
                continue
            cols, iss = r.page(i)
            if iss & {"loop", "empty", "missing"}:
                continue
            others.append((r.label, page_tokens(cols), False))
        tt = third_toks(i)
        if tt:
            others.append(("third", tt, True))
        votes = [collections.defaultdict(list) for _ in P]
        for k, t in enumerate(P):
            votes[k][t[3]].append(src.label)
        extras = collections.defaultdict(lambda: {"who": [], "anchor": None, "ctx": ""})
        agree_pairs = None
        for lab, T, is_third in others:
            mapping, ext = align(P, T)
            for k, j in mapping.items():
                votes[k][T[j][3]].append(lab)
            if agree_pairs is None and not is_third:
                eq = sum(1 for k, j in mapping.items() if T[j][3] == P[k][3])
                agree_pairs = (2 * eq / (len(P) + len(T))) if (P or T) else 1.0
            inv = {j: k for k, j in mapping.items()}
            for j in ext:
                key = (T[j][2], T[j][3])
                if key in {(p[2], p[3]) for p in P}:
                    continue
                x = extras[key]
                x["who"].append(lab)
                if x["anchor"] is None:
                    prevk = max((inv[jj] for jj in range(j) if jj in inv), default=None)
                    x["anchor"] = prevk
                    x["ctx"] = context(T[j][4], T[j][1])
        n_models_here = 1 + sum(1 for _, _, th in others if not th)
        page_flags = 0
        for k, t in enumerate(P):
            bid, pos, typ, v, nt = t
            e = blocks[bid].get("entry")
            vt = votes[k]
            ranked = sorted(vt.items(), key=lambda kv: (-nvotes(kv[1]), -len(kv[1])))
            top_n = nvotes(ranked[0][1])
            tied = [val for val, who in ranked if nvotes(who) == top_n]
            n_voters = sum(len(w) for w in vt.values())
            vote_str = " | ".join(f"{val}: {','.join(w)}" for val, w in ranked)
            chosen, decision, why = v, "", ""
            if len(ranked) == 1 and n_voters == len(others) + 1:
                decision = "agree"
            elif len(tied) == 1 and top_n >= 2:
                chosen = ranked[0][0]
                decision = "confirmed" if chosen == v else "corrected"
            elif len(tied) > 1:
                decision, why = "tie", "readings split evenly"
            elif n_models_here == 1 and not others:
                decision = "single"
            else:
                decision, why = "flagged", f"only {','.join(ranked[0][1])} has it"
            if e is not None:
                voted[e][typ].append(chosen)
            if decision not in ("agree", "single"):
                dispute(i, e, typ, v, chosen, decision, vote_str, why, context(nt, pos))
                if decision in ("tie", "flagged"):
                    page_flags += 1
                    if e is not None:
                        flags_n[e] += 1
                elif e is not None:
                    notes[e].append(f"{typ} {v}->{chosen}" if chosen != v else "")
        # fields the entry-giving reading missed
        for (typ, v), x in extras.items():
            who = sorted(set(x["who"]))
            anchor_e = blocks[P[x["anchor"]][0]].get("entry") if x["anchor"] is not None and P else \
                (blocks[by_page[i][0]["id"]].get("entry") if by_page[i] else None)
            if nvotes(who) >= 2:
                if anchor_e is not None:
                    voted[anchor_e][typ].append(v)
                    notes[anchor_e].append(f"{typ} {v} added")
                dispute(i, anchor_e, typ, "", v, "added", f"{v}: {','.join(who)}",
                        f"{src.label} missed it", x["ctx"])
            elif typ in ("R", "REG") and who != ["third"]:
                dispute(i, anchor_e, typ, "", "", "flagged", f"{v}: {','.join(who)}",
                        f"only {who[0]} has it", x["ctx"])
                page_flags += 1
                if anchor_e is not None:
                    flags_n[anchor_e] += 1
        rec = rec_of(i)
        iss = page_issues[i]
        problems = [f"{lab}: {','.join(sorted(s))}" for lab, s in iss.items() if s - {"missing"}]
        verdict = "ok"
        reasons = []
        if any(s & {"loop", "empty", "html"} for s in iss.values()):
            reasons.append("bad reading")
        if agree_pairs is not None and agree_pairs < 0.85 and len(P) >= 10:
            reasons.append(f"agreement {agree_pairs:.2f}")
        if page_flags >= 8:
            reasons.append(f"{page_flags} flags")
        if reasons:
            verdict = "redo"
        page_rows.append({"source": name, "page_index": i, "scan": rec.get("scan", ""),
                          "printed_page": rec.get("printed_page", ""), "link": rec.get("link", ""),
                          "entries_from": src.label, "fields": len(P),
                          "readings": ",".join([src.label] + [lab for lab, _, _ in others]),
                          "agreement": f"{agree_pairs:.3f}" if agree_pairs is not None else "",
                          "flags": page_flags, "problems": "; ".join(problems),
                          "verdict": verdict, "why": "; ".join(reasons)})

    # registration numbers tied between readings: the series check
    allowed = SECTION_PREFIXES.get(prim.meta.get("cls", ""))
    series = collections.defaultdict(list)
    reg_date = {}
    for k, e in enumerate(entries):
        nt = norm_text(e["text"])
        last = None
        for pos, typ, v in fields_pos(nt, normalised=True):
            if typ == "DATE":
                last = (pos, v)
            elif typ == "REG" and last and pos - last[0] <= 30:
                reg_date[(k, v)] = last[1]
                o = date_ord(last[1])
                pre, num = split_reg(v)
                if o and num is not None and v in voted[k]["REG"]:
                    series[pre].append((o, num))

    def expected(pre, o):
        near = [n for oo, n in series.get(pre, ()) if abs(oo - o) <= 30]
        return statistics.median(near) if len(near) >= 4 else None
    for d in disputes:
        if d["field"] != "REG" or d["decision"] != "tie" or d["_entry"] is None:
            continue
        cands = [c.split(":")[0].strip() for c in d["votes"].split(" | ")][:2]
        if len(cands) < 2:
            continue
        k = d["_entry"]
        choice, how = None, ""
        if allowed:
            ok = [c for c in cands if split_reg(c)[0] in allowed]
            if len(ok) == 1:
                choice, how = ok[0], "prefix of the other not used in this section"
        if not choice:
            dt = reg_date.get((k, d["first_reading"]))
            o = date_ord(dt) if dt else None
            if o:
                dist = {}
                for c in cands:
                    pre, num = split_reg(c)
                    ex = expected(pre, o)
                    if ex is not None and num is not None:
                        dist[c] = abs(num - ex)
                if len(dist) == 2:
                    a, b = sorted(dist, key=dist.get)
                    if dist[b] > 50 and dist[a] < 0.25 * dist[b]:
                        choice, how = a, f"{b} out of line with its series around {dt}"
        if choice:
            regs = voted[k]["REG"]
            if d["chosen"] in regs and choice != d["chosen"]:
                regs[regs.index(d["chosen"])] = choice
            d["chosen"], d["decision"], d["why"] = choice, "series check", how
            flags_n[k] = max(0, flags_n[k] - 1)

    # renewal numbers against renewal dates
    year = str(prim.meta.get("year", ""))
    ok_years = {int(year[2:]) + d for d in (-1, 0, 1)} if year.isdigit() else None
    pts = []
    for k, e in enumerate(entries):
        vr = set(voted[k]["R"])
        for r, d in renewal_pairs(e["text"]):
            o = date_ord(d)
            if r in vr and r.startswith("R") and not r.startswith("RR") and o and \
                    (ok_years is None or int(d[-2:]) in ok_years):
                pts.append((o, int(r[1:]), k, r, d))
    out_seq = 0
    if len(pts) >= 20:
        by_day = collections.defaultdict(list)
        for o, n, *_ in pts:
            by_day[o].append(n)
        days = sorted(by_day)
        for o, n, k, r, d in pts:
            near = [x for dd in days if abs(dd - o) <= 3 for x in by_day[dd]]
            if len(near) < 5:
                continue
            med = statistics.median(near)
            if abs(n - med) > 3000:
                out_seq += 1
                flags_n[k] += 1
                e = entries[k]
                dispute(e["page"], k, "R", r, r, "flagged", "", f"out of sequence for {d} (others ~R{int(med)})",
                        context(norm_text(e["text"]), norm_text(e["text"]).find(r)))

    # cross-references must repeat a main entry's number
    xref, main = collections.defaultdict(set), set()
    for k, e in enumerate(entries):
        nt = norm_text(e["text"])
        xs = set()
        for m in R_RX.finditer(nt):
            if re.match(r"[.,;]?\s*(?:R{1,2}\d+[.,;]?\s*)*SEE\b", nt[m.end():m.end() + 40]):
                xs |= {v for _, ty, v in fields_pos(m.group(0), normalised=True) if ty == "R"}
        for v in xs & set(voted[k]["R"]):
            xref[v].add(k)
        main |= set(voted[k]["R"]) - xs
    n_xref = 0
    if len(main) > 20:
        for v, ks in xref.items():
            if v not in main:
                for k in ks:
                    n_xref += 1
                    flags_n[k] += 1
                    e = entries[k]
                    dispute(e["page"], k, "R", v, v, "flagged", "", "cross-reference matches no main entry",
                            context(norm_text(e["text"]), norm_text(e["text"]).find(v)))

    rows = []
    for k, e in enumerate(entries):
        rec = rec_of(e["page"])
        st = "flagged" if flags_n[k] else ("resolved" if any(notes[k]) else "ok")
        rows.append({"entry_id": f"{name}#{k}", "source": name, "year": prim.meta.get("year", ""),
                     "half": prim.meta.get("half", ""), "class": prim.meta.get("cls", ""),
                     "page_index": e["page"], "scan": rec.get("scan", ""), "printed_page": rec.get("printed_page", ""),
                     "col": e["col"], "link": rec.get("link", ""),
                     "r_numbers": ";".join(dict.fromkeys(voted[k]["R"])),
                     "reg_numbers": ";".join(voted[k]["REG"]), "dates": ";".join(voted[k]["DATE"]),
                     "status": st, "notes": "; ".join(n for n in notes[k] if n),
                     "text": e["text"][:3000]})
    rn = {r for row in rows for r in row["r_numbers"].split(";") if r}
    y, h, c = prim.meta.get("year", ""), prim.meta.get("half", ""), prim.meta.get("cls", "")
    rep = counts.get((str(y), h, c), "")
    st = collections.Counter(r["status"] for r in rows)
    dec = collections.Counter(d["decision"] for d in disputes)
    summ = {"source": name, "year": y, "half": h, "class": c, "pages": len(prim.pages),
            "pages_redo": sum(1 for p in page_rows if p["verdict"] == "redo"),
            "entries": len(rows), "renewals_counted": len(rn), "renewals_reported": rep,
            "difference": (len(rn) - int(rep)) if str(rep).isdigit() else "",
            "entries_ok": st["ok"], "entries_resolved": st["resolved"], "entries_flagged": st["flagged"],
            "fields_corrected": dec["corrected"] + dec["series check"], "fields_added": dec["added"],
            "fields_flagged": dec["flagged"] + dec["tie"], "r_out_of_sequence": out_seq, "xref_unmatched": n_xref,
            "readings": ",".join(r.label for r in readings if r.exists), "third_reading": third_kind}
    return rows, disputes, page_rows, summ


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--readings", nargs="+", help="cce_transcribe output folders, most trusted first")
    ap.add_argument("--primary", help=argparse.SUPPRESS)
    ap.add_argument("--secondary", help=argparse.SUPPRESS)
    ap.add_argument("--ia-ocr", help="folder from cce_ia_ocr.py")
    ap.add_argument("--manifest", help="cce_renewals_manifest_1947-1978.csv (archive.org item for Online Books PDFs)")
    ap.add_argument("--counts", help="cce_renewal_counts_1947-1977.csv")
    ap.add_argument("--sources", nargs="*", help="only sources whose name contains one of these")
    ap.add_argument("--out", help="output folder (default: <first reading>_compare)")
    a = ap.parse_args()
    dirs = a.readings or [d for d in (a.primary, a.secondary) if d]
    if not dirs:
        ap.error("give --readings")
    roots = [Path(d) for d in dirs]
    out = Path(a.out) if a.out else roots[0].parent / f"{roots[0].name}_compare"
    out.mkdir(parents=True, exist_ok=True)
    ia_dir = Path(a.ia_ocr) if a.ia_ocr else None
    counts, manifest = {}, {}
    for opt in ("counts", "manifest", "ia_ocr"):
        p = getattr(a, opt)
        if p and not Path(p).exists():
            print(f"Note: {p} not found; going on without it")
            setattr(a, opt, None)
    ia_dir = Path(a.ia_ocr) if a.ia_ocr else None
    if a.counts:
        for r in csv.DictReader(open(a.counts, encoding="utf-8")):
            counts[(r["year"], r["half"], r["class"])] = r["renewals_reported"]
    if a.manifest:
        for r in csv.DictReader(open(a.manifest, encoding="utf-8")):
            if r.get("source") == "ia" and r.get("item"):
                manifest[(r["year"], r["half"], r["class"])] = r["item"]

    def label(p: Path):
        m = re.search(r"_ocr_?(.*)$", p.name)
        return (m.group(1) or "default") if m else p.name
    labels = [label(p) for p in roots]
    names = sorted(d.name for d in roots[0].iterdir() if (d / "pages.jsonl").exists())
    if a.sources:
        names = [n for n in names if any(s.lower() in n.lower() for s in a.sources)]

    files = {k: open(out / f"{k}.csv", "w", newline="", encoding="utf-8-sig")
             for k in ("entries", "disputes", "pages", "summary")}
    cols = {"entries": ["entry_id", "source", "year", "half", "class", "page_index", "scan", "printed_page", "col",
                        "link", "r_numbers", "reg_numbers", "dates", "status", "notes", "text"],
            "disputes": ["entry_id", "source", "page_index", "scan", "printed_page", "link", "field",
                         "first_reading", "chosen", "decision", "votes", "why", "context"],
            "pages": ["source", "page_index", "scan", "printed_page", "link", "entries_from", "fields", "readings",
                      "agreement", "flags", "problems", "verdict", "why"],
            "summary": ["source", "year", "half", "class", "pages", "pages_redo", "entries", "renewals_counted",
                        "renewals_reported", "difference", "entries_ok", "entries_resolved", "entries_flagged",
                        "fields_corrected", "fields_added", "fields_flagged", "r_out_of_sequence",
                        "xref_unmatched", "readings", "third_reading"]}
    writers = {k: csv.DictWriter(files[k], fieldnames=cols[k], extrasaction="ignore") for k in files}
    for w in writers.values():
        w.writeheader()
    redo = []
    tot = collections.Counter()
    for n, name in enumerate(names, 1):
        readings = [Reading(r, name, lab) for r, lab in zip(roots, labels)]
        try:
            rows, disputes, page_rows, summ = compare_source(name, readings, ia_dir, manifest, counts)
        except Exception as ex:           # one bad source shouldn't stop the run
            import traceback
            print(f"[{n}/{len(names)}] {name}: FAILED ({type(ex).__name__}: {ex}); skipped")
            with open(out / "errors.txt", "a", encoding="utf-8") as ef:
                ef.write(f"{name}\n{traceback.format_exc()}\n")
            continue
        writers["entries"].writerows(rows)
        writers["disputes"].writerows(disputes)
        writers["pages"].writerows(page_rows)
        writers["summary"].writerow(summ)
        redo += [(p["source"], p["page_index"], p["why"]) for p in page_rows if p["verdict"] == "redo"]
        for k in ("pages", "pages_redo", "entries", "renewals_counted", "entries_flagged", "fields_flagged"):
            tot[k] += summ[k]
        print(f"[{n}/{len(names)}] {name}: {summ['entries']} entries, {summ['renewals_counted']} renewals"
              + (f" (reported {summ['renewals_reported']})" if summ["renewals_reported"] else "")
              + f"; flagged {summ['fields_flagged']} fields; redo {summ['pages_redo']}/{summ['pages']} pages"
              + f"; third: {summ['third_reading'][:40]}", flush=True)
    for f in files.values():
        f.close()
    with open(out / "redo_pages.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["source", "index", "why"])
        w.writerows(redo)
    print(f"\n{tot['entries']} entries, {tot['renewals_counted']} renewals; {tot['fields_flagged']} fields flagged "
          f"in {tot['entries_flagged']} entries; {tot['pages_redo']} of {tot['pages']} pages to redo")
    print(f"Output: {out.resolve()}")


if __name__ == "__main__":
    main()
