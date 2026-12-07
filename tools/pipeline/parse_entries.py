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
    return f"19{m.group(3)}-{MON[m.group(2)]:02d}-{int(m.group(1)):02d}"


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


def parse_entry(e):
    raw = e["text"] or ""
    rows = []
    if re.search(r"\bSEE\b", raw) and not re.search(r"©|\b\d{1,2}[A-Z][a-z]{2}\d{2}\b", raw):
        for r in [x for x in e["r_numbers"].split(";") if x]:
            rows.append({"r": r, "parse": "cross-reference", "description": tidy(raw)})
        return rows
    t = unjoin(raw)
    t = LEAD_R.sub("", t, count=1)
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
        claim_txt = tidy(re.sub(r"^\s*[.;,]\s*", "", claim_txt))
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
    cut = rest.rfind(". ", 0, semi) if semi > 0 else rest.find(". ")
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
