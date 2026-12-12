"""
Parse CCE renewal entries (1947-1977) into one row per renewal.

An entry's text holds one or more renewal "units". Each unit is built round its
renewal number (R), and has, in the two layouts the catalog used:
  to ~1953:  <description>. © <date>, <reg>. R<n>, <renewal date>, <claimant> (<code>)
  ~1953 on:  <description>. © <date>; <reg>. <claimant> (<code>); <renewal date>; R<n>.
1973 on, each entry is also headed by its own number ("R594990.") which is dropped.
Headings carry over to the units under them: an author or firm in capitals
("CAVACCHIOLI, ENRICO.", "KRUEGER BEVERAGE CO."), or a periodical's title and
owner ("House and Garden. © The Conde Nast Publications, Inc. (PCW)").
"""
import re, sys, collections
sys.path.insert(0, "/home/claude/res")
from common import cc

MON = {m: i for i, m in enumerate("Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split(), 1)}
CODES = {"A": "author", "W": "widow(er)", "Wr": "widow(er)", "C": "child", "E": "executor", "NK": "next of kin",
         "PWH": "proprietor of a work made for hire", "PCW": "proprietor of a composite work",
         "PPW": "proprietor of a posthumous work", "PCB": "proprietor of a work copyrighted by a corporate body",
         "P": "proprietor", "Ex": "executor", "Exr": "executor", "Admr": "administrator", "Ad": "administrator"}
CODE_RX = r"(?:A|W|Wr|C|E|NK|PWH|PCW|PPW|PCB|P|Ex|Exr|Admr|Ad|T|FWH|PVH|PWN|PWB|PCV|FCW|NR)"
FIX_CODE = {"FWH": "PWH", "PVH": "PWH", "PWN": "PWH", "PWB": "PWH", "PCV": "PCW", "FCW": "PCW", "NR": "NK"}
CLAIM_UNIT = re.compile(r"\(\s*(" + CODE_RX + r")\b([^()]{0,80})\)")
CMARK = re.compile(r"(?:©|○|@|\bC\b|\bO\b|\bQ\b|\(c\))(?:\s+on\s+[^;,©]{1,60})?\s*[;,]?\s*$")
LEAD_R = re.compile(r"^\s*[RPBK]\s?\d{3,6}\.?\s*(?:\(con\.?\)|\(cont\.?\))?\s*\n")
HEAD_LINE = re.compile(r"^\s*(?:\d{1,4}\s+)?R\d{5,6}\s*[-–—]\s*R\d{5,6}\b.*$", re.M)
CAPS_HEAD = re.compile(r"^([A-Z][A-Z0-9 .,'&()\-]{3,80}[A-Z.)])\.?\s*\n")


def iso(d):
    m = re.fullmatch(r"(\d{1,2})([A-Z][a-z]{2})(\d{2})", d or "")
    if not m:
        return ""
    mo = {"Peb": "Feb", "Jum": "Jun", "Dee": "Dec", "Mav": "May", "Aup": "Aug"}.get(m.group(2), m.group(2))
    if mo not in MON or not 1 <= int(m.group(1)) <= 31:
        return ""
    return f"19{m.group(3)}-{MON[mo]:02d}-{int(m.group(1)):02d}"


def reg_key(v):
    m = re.fullmatch(r"([A-Z]+)(?:(\d)-)?-?(\d+)", v or "")
    return f"{m.group(1)}{m.group(2) or ''}{int(m.group(3))}" if m else (v or "")


def tidy(s):
    s = re.sub(r"\s+", " ", s or "").strip()
    return re.sub(r"^[\s.;,:]+|[\s;,:]+$", "", s).strip()


def claimants(s):
    """'Harry Owens (A of w) & Amelia Rose (W)' -> [(name, code, of)]"""
    out = []
    pos = 0
    for m in CLAIM_UNIT.finditer(s):
        name = tidy(re.sub(r"^\s*(?:&|and|,)\s*", "", s[pos:m.start()]))
        name = re.sub(r"^(?:(?:[A-Z]{0,2}\d+|\d+)\.\s+)+", "", name)
        out.append((name, FIX_CODE.get(m.group(1), m.group(1)), tidy(re.sub(r"^\s*of\b", "", m.group(2)))))
        pos = m.end()
    return out


def unjoin(t):
    t = HEAD_LINE.sub("", t)
    t = re.sub(r"(\w)-\n(\w)", r"\1\2", t)      # hyphen at line end
    return t


R_LIST = re.compile(r"(R\s?\d{3,6}(?:\s?[-\u2013]\s?R?\s?\d{2,6})?)((?:\s?,\s?(?:and\s)?\d{4,6}(?:\s?[-\u2013]\s?\d{2,6})?)+)")
REG_LIST = re.compile(r"\b([A-Z]{1,3}(?:\d-)?)(\s?\d{4,7}(?:\s?[-\u2013]\s?\d{2,7})?)((?:\s?,\s?\d{5,7}(?:\s?[-\u2013]\s?\d{2,7})?)+)")


def fill_prefixes(t):
    """'R56248-56251, 56246-56247' -> 'R56248-56251, R56246-56247'; likewise for
    registration numbers 'E556992-556995, 556990-556991'."""
    t = R_LIST.sub(lambda m: m.group(1) + re.sub(r"(,\s?(?:and\s)?)(\d)", r"\1R\2", m.group(2)), t)
    t = REG_LIST.sub(lambda m: m.group(1) + m.group(2) + re.sub(r"(,\s?)(\d)", lambda k: k.group(1) + m.group(1).rstrip("-") + k.group(2), m.group(3)), t)
    return t


def _expand(prefix, a, b):
    a = int(a); hs = b
    hi = int(str(a)[:len(str(a)) - len(hs)] + hs) if len(hs) < len(str(a)) else int(hs)
    return [f"{prefix}{n}" for n in range(a, hi + 1)] if 0 <= hi - a < 400 else [f"{prefix}{a}"]


def expand_runs(flat, kind):
    """Ordered numbers of each comma-joined run of ranges in `flat` (after fill_prefixes).
    kind 'R' for renewal numbers, else registration numbers. Returns [(start, end, [numbers])]."""
    if kind == "R":
        item = r"R\s?(\d{3,6})(?:\s?[-\u2013]\s?R?\s?(\d{2,6}))?"
        run = re.compile(item + r"(?:\s?,\s?(?:and\s)?" + item + r")*")
    else:
        item = r"([A-Z]{1,3}(?:\d-)?)\s?(\d{4,7})(?:\s?[-\u2013]\s?(\d{2,7}))?"
        run = re.compile(item + r"(?:\s?,\s?" + item + r")*")
    out = []
    for m in run.finditer(flat):
        nums = []
        if kind == "R":
            for a, b in re.findall(r"R\s?(\d{3,6})(?:\s?[-\u2013]\s?R?\s?(\d{2,6}))?", m.group(0)):
                nums += _expand("R", a, b) if b else [f"R{int(a)}"]
        else:
            for pre, a, b in re.findall(r"([A-Z]{1,3}(?:\d-)?)\s?(\d{4,7})(?:\s?[-\u2013]\s?(\d{2,7}))?", m.group(0)):
                pre = pre.replace("-", "")
                nums += _expand(pre, a, b) if b else [f"{pre}{int(a)}"]
        out.append((m.start(), m.end(), nums))
    return out


def text_numbers(text):
    """All renewal and registration numbers implied by the ranges and lists in an entry."""
    flat = fill_prefixes(re.sub(r"\s+", " ", text or ""))
    rs = {n for _, _, ns in expand_runs(flat, "R") for n in ns}
    gs = {n for _, _, ns in expand_runs(flat, "REG") for n in ns if not re.match(r"RR?\d", n)}
    return rs, gs


def parse_entry(e):
    raw = e["text"] or ""
    rows = []
    if re.search(r"\bSEE\b", raw) and not re.search(r"©|\b\d{1,2}[A-Z][a-z]{2}\d{2}\b", raw):
        for r in [x for x in e["r_numbers"].split(";") if x]:
            rows.append({"r": r, "parse": "cross-reference", "description": tidy(raw)})
        return rows
    t = unjoin(raw)
    t = LEAD_R.sub("", t, count=1)
    t = fill_prefixes(t)
    head = ""
    m = CAPS_HEAD.match(t)
    if m and "©" not in m.group(1) and not re.search(r"\d{1,2}[A-Z][a-z]{2}\d{2}", m.group(1)) \
            and not re.fullmatch(r"[A-Z]{1,2}\s?\d+\.?", m.group(1).strip()) \
            and (", " in m.group(1) or re.search(r"\b(?:CO|INC|COMPANY|CORP|CORPORATION|LTD|SONS|BROS|SURVEYS|PRESS|SOCIETY)\b\.?\)?\.?$", m.group(1))) \
            and not re.match(r"\s*(?:a |an |by |By |w |m |Photoplay|photoplay|motion picture)", t[m.end():]):
        head = tidy(m.group(1))
        t = t[m.end():]
    nt = cc.norm_text(t)
    flat = nt.replace("\n", " ")
    toks = cc.fields_pos(nt, normalised=True)
    rpos = [(p, v) for p, ty, v in toks if ty == "R"]
    if not rpos:
        return rows
    dates = [(p, v) for p, ty, v in toks if ty == "DATE"]
    regs = [(p, v) for p, ty, v in toks if ty == "REG"]
    # a periodical's owner line: "<Title>. © <Owner> (PCW)" before the first dated ©
    owner = ""
    pm = re.match(r"(?s)^(.{0,200}?)(?:©|○|@)\s*([^©;\n]{3,120}?\((?:PCW|PWH|PCB|PPW|P)\))", flat)
    if pm and not re.search(r"\d{1,2}[A-Z][a-z]{2}\d{2}", pm.group(0)):
        if not head:
            head = tidy(pm.group(1))
        owner = tidy(pm.group(2))
    # group R numbers that came from one range ("R245888-245893") at one position
    groups = collections.OrderedDict()
    for p, v in rpos:
        groups.setdefault(p, []).append(v)
    start = pm.end() if pm and owner else 0
    plist, poff = [], 0
    prev = None
    for gp, rs in groups.items():
        mlen = re.match(r"R{1,2}\s?\d+(?:\s?-\s?R?\s?\d+)?", flat[gp:])
        rend = gp + (mlen.end() if mlen else 1)
        before = [d for d in dates if start <= d[0] < gp]
        after = [d for d in dates if rend <= d[0] < rend + 14]
        newfmt = bool(before) and re.fullmatch(r"\S{5,10}[\s;,.:]*", flat[before[-1][0]:gp]) is not None
        after = [d for d in after if re.fullmatch(r"[\s;,.:]*", flat[rend:d[0]])]
        cont = prev is not None and re.fullmatch(r"[\s,;&]*(?:and\s*)?", flat[prev[0]:gp]) is not None
        if cont and not prev[1][1] and after:
            cont = False           # "R56248-56251, R56246-56247; 23Dec49; ...": the date follows the last range
        if cont:               # "...; R245888-245893, R245895-245899": same date and claimant
            rdate_p, rdate = prev[1]
            unit_end, claim_txt, core_end = rend, prev[2], prev[3]
        elif newfmt:
            rdate_p, rdate = before[-1]
            unit_end = rend
            claim_txt = None
            core_end = rdate_p
        else:
            rdate_p, rdate = (after[0] if after else (None, ""))
            core_end = gp
            tail_from = (rdate_p + len(rdate) + 2) if rdate_p is not None else rend
            nxt = min([p for p in groups if p > gp] + [len(flat)])
            seg = flat[tail_from:nxt]
            cm = re.match(r"^[\s,;]*((?:[^©()]{1,150}?\(\s*" + CODE_RX + r"\b[^()]{0,80}\)\s*(?:,|&|and)?\s*)+)", seg)
            claim_txt = cm.group(1) if cm else ""
            unit_end = tail_from + (cm.end() if cm else 0)
            if not cm:
                unit_end = tail_from
        # the © block: last registration number before the renewal part, and the date before it
        if cont:
            start = prev[4]
        rg = [r for r in regs if start <= r[0] < core_end]
        cdates = [d for d in dates if start <= d[0] < core_end and d[0] != rdate_p]
        reg = rg[-1] if rg else None
        cdate = None
        if reg:
            prior = [d for d in cdates if d[0] < reg[0]]
            cdate = prior[-1] if prior else None
        elif cdates:
            cdate = cdates[-1]
        lab = re.search(r"Label\s+(\d+)", flat[start:core_end])
        # description: from the unit start to the © mark before the copyright date
        dend = cdate[0] if cdate else (reg[0] if reg else core_end)
        desc = CMARK.sub("", flat[start:dend])
        # claimant in the newer layout: between the © block and the renewal date
        if claim_txt is None:
            cfrom = (reg[0] + len(reg[1])) if reg else ((cdate[0] + len(cdate[1]) + 1) if cdate else start)
            if lab and lab.start() + start > cfrom:
                cfrom = start + lab.end()
            claim_txt = flat[cfrom:core_end]
        claim_txt = tidy(re.sub(r"^\s*(?:[-\u2013]\s?\d{2,7})?(?:\s?,\s?[A-Z]{0,3}\d{4,7}(?:\s?[-\u2013]\s?\d{2,7})?)*\s*[.;,]?\s*", "", claim_txt))
        cls = claimants(claim_txt)
        # a list of © dates and numbers followed by one or more ranges of renewal numbers:
        # "© 12Nov31, B133827; 12Dec31, B137622; ... 9Nov59; R245888-245893, R245895-245899"
        pairs = [(d, next((g for g in rg if g[0] > d[0]), None)) for d in cdates]
        pairs = [(d, g) for d, g in pairs if g]
        if cont and plist and poff < len(plist):
            pass                       # "R245888-245893, R245895-245899": carry on down the same list
        elif len(pairs) > 1:
            plist, poff = pairs, 0
        elif not rg and not cdates and plist and poff < len(plist):
            pass                       # continue the list from the previous group
        else:
            plist, poff = [], 0
        use_list = len(plist) > 1 and (len(rs) > 1 or not rg) and poff + len(rs) <= len(plist)
        for k, r in enumerate(rs):
            rr, rgv, cdv = r, reg[1] if reg else "", cdate[1] if cdate else ""
            if use_list:
                cdv, rgv = plist[poff + k][0][1], plist[poff + k][1][1]
                if len({g[0] for _, g in plist}) == 1:     # "© 1Dec20, ... 31Dec20, B473491-473521"
                    g0 = plist[0][1]
                    rm = re.match(r"([A-Z]{1,3})\s?(\d{2,7})\s?[-\u2013]\s?(\d{1,7})", flat[g0[0]:g0[0] + 25])
                    if rm:
                        lo = int(rm.group(2)); hs = rm.group(3)
                        hi = int(rm.group(2)[:len(rm.group(2)) - len(hs)] + hs) if len(hs) < len(rm.group(2)) else int(hs)
                        rgv = f"{rm.group(1)}{lo + poff + k}" if hi - lo + 1 == len(plist) else ""
            elif len(rs) > 1:
                rr_m = re.search(r"\b([A-Z]{1,3})\s?(\d{2,7})\s?-\s?(\d{1,7})\b", flat[start:core_end])
                if rr_m and reg:
                    lo = int(rr_m.group(2)); hs = rr_m.group(3)
                    hi = int(rr_m.group(2)[:len(rr_m.group(2)) - len(hs)] + hs) if len(hs) < len(rr_m.group(2)) else int(hs)
                    if hi - lo + 1 == len(rs):
                        rgv = f"{rr_m.group(1)}{lo + k}"
                    else:
                        cdv, rgv = "", ""
                else:
                    cdv, rgv = "", ""      # can't tell which © date goes with which number
            row = {"r": rr, "renewal_date": rdate, "reg": rgv,
                   "label": lab.group(1) if lab else "", "copyright_date": cdv,
                   "heading": head, "description": tidy(desc),
                   "claimant_text": claim_txt or owner,
                   "claimants": cls if cls else claimants(owner),
                   "parse": ""}
            if re.search(r"\(\s*See also\b[^)]*$", flat[max(0, gp - 200):gp], re.I):
                row.update(parse="see also", reg="", copyright_date="", claimants=[], claimant_text="")
                rows.append(row)
                continue
            row["parse"] = "full" if (rdate and (rgv or row["label"]) and cdv and row["claimants"]) else (
                "partial" if (rdate or rgv or cdv) else "number only")
            if not row["claimants"] and claim_txt == "" and e["class"] in ("maps",):
                row["parse"] = "full" if (rdate and rgv and cdv) else row["parse"]
            rows.append(row)
        if use_list:
            poff += len(rs)
        prev = (rend, (rdate_p, rdate), claim_txt, core_end, start)
        start = unit_end
    return _pair_runs(rows, flat)


def _pair_runs(rows, flat):
    """A run of renewal ranges ('R56248-56251, R56246-56247; 23Dec49; ...') after one
    copyright block with a run of registration ranges of the same length: pair them
    in order, and share the renewal date and claimant across the run."""
    if len(rows) < 2:
        return rows
    by = {r["r"]: r for r in rows}
    rruns = [x for x in expand_runs(flat, "R") if len(x[2]) > 1]
    gruns = expand_runs(flat, "REG")
    prev_end = 0
    for rs_, re_, rnums in rruns:
        members = [by[n] for n in rnums if n in by]
        if len(members) < 2:
            prev_end = re_; continue
        # registration numbers printed between the previous run and this one
        g = [n for gs_, ge_, ns in gruns if prev_end <= gs_ < rs_ for n in ns if not n.startswith("R")]
        seg = flat[prev_end:rs_]
        cds = list(dict.fromkeys(re.findall(r"\b\d{1,2}[A-Z][a-z]{2}\d{2}\b", seg[seg.rfind("©") if "©" in seg else 0:])))
        if len(g) == len(rnums) and (len(cds) <= 1 or len(cds) == len(g)):
            for i, (n, gnum) in enumerate(zip(rnums, g)):
                if n in by:
                    by[n]["reg"] = gnum
                    if len(cds) == len(g):
                        by[n]["copyright_date"] = cds[i]
                    elif cds and not by[n].get("copyright_date"):
                        by[n]["copyright_date"] = cds[0]
        for f in ("description", "heading"):
            v = next((m[f] for m in members if m.get(f)), "")
            for m in members:
                if not m.get(f):
                    m[f] = v
        for f in ("renewal_date", "claimant_text"):
            vals = {m[f] for m in members if m.get(f)}
            if len(vals) == 1:
                v = vals.pop()
                for m in members:
                    if not m.get(f):
                        m[f] = v
        cls = next((m["claimants"] for m in members if m.get("claimants")), [])
        for m in members:
            if not m.get("claimants") and cls:
                m["claimants"] = cls
            if m["parse"] in ("partial", "number only"):
                m["parse"] = "full" if (m["renewal_date"] and (m["reg"] or m.get("label")) and m["copyright_date"]
                                        and m["claimants"]) else "partial"
        prev_end = re_
    return rows


SEP = re.compile(r"(?:;\s|[.?!]\s(?=w\s|m\s|w\s&\sm|By\s|by\s|From\s|from\s|For\s|Lyrics|Words|Music|English\sw|NM:|Add\.\sti|\(In\s|[Aa]rr\.|Score|Pf\.|Orchestra|Piano|\d+\sreels|\d+\smin|Ed\.|Text|Libretto|Letra|Paroles|Worte|Book\s|(?:A\s)?[Pp]hotoplay|A\splay|A\sdrama)"
                 r"|,\s(?=an?\s(?:play|photoplay|motion\spicture|drama|comedy|opera|operetta|musical)|by\s|par\s|von\s|di\s|de\s|w\s|m\s))")


def strip_xrefs(desc):
    """Cross-references printed above an entry ('X. SEE Y.', a 'See' list of titles)."""
    ms = list(re.finditer(r"\b(?:SEE|See)\b", desc))
    if not ms:
        return desc, ""
    m = ms[-1]
    if m.start() > 0 and desc[m.start() - 1] == "(":       # "(See also ...)" inside the entry: leave
        return desc, ""
    rest = desc[m.end():]
    semi = rest.find("; ")
    caps = re.search(r"\.\s(?=(?:THE |A |AN |LE |LA |LES |DAS |DER |DIE |EL |IL )?[A-Z0-9][A-Z0-9'’\-]{2,}[,;.\s])", rest[:semi] if semi > 0 else rest)
    cut = caps.start() if caps else (rest.rfind(". ", 0, semi) if semi > 0 else rest.find(". "))
    if cut < 0:
        return desc, ""
    st = m.end() + cut + 2
    if len(desc) - st < 3:
        return desc, ""
    return desc[st:], tidy(desc[:st])


def split_desc(desc, cls):
    """(title, rest, cross-references) from a unit's description."""
    d, xr = strip_xrefs(desc)
    d = re.split(r"\s(?:©|○)\s", d)[0]
    if cls in ("maps", "periodicals", "serials"):
        return tidy(d.rstrip(".")), "", xr
    m = SEP.search(d)
    if m and m.start() >= 2:
        return tidy(d[:m.start() + (1 if d[m.start()] in "?!" else 0)]), tidy(d[m.end():]), xr
    return tidy(d.rstrip(".")), "", xr
