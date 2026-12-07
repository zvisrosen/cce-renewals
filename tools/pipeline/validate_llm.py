import json,re,collections,sys
sys.path.insert(0,"/home/claude/res")
from common import cc
MON="Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()
def nd(d):
    d=re.sub(r"[\s.]","",d or ""); d=re.sub(r"^(\d{1,2})0ct(\d\d)$",r"\1Oct\2",d)
    m=re.fullmatch(r"0?(\d{1,2})([A-Za-z]{3})(\d{2})",d)
    return f"{int(m.group(1))}{m.group(2).title()}{m.group(3)}" if m and m.group(2).title() in MON else ""
def nr(x):
    x=re.sub(r"[\s\-]","",(x or "").upper()); m=re.fullmatch(r"([A-Z]{1,4})0*(\d{1,7})",x); return f"{m.group(1)}{int(m.group(2))}" if m else ""
def unit_vals(t,rid):
    """(regs, dates) in the stretch of text before the renewal number rid, back to the previous renewal number"""
    res=[]
    for txt in (t.get("second_reading",""), t.get("text_before","")+"\n"+t.get("entry_text","")+"\n"+t.get("text_after","")):
        nt=cc.norm_text(txt); toks=cc.fields_pos(nt,normalised=True)
        rp=[p for p,ty,v in toks if ty=="R" and v==rid]
        for p in rp:
            prev=[q for q,ty,v in toks if ty=="R" and q<p and v!=rid]
            lo=max(prev) if prev else max(0,p-800)
            regs=[nr(v) for q,ty,v in toks if ty=="REG" and lo<=q<p]
            dates=[v for q,ty,v in toks if ty=="DATE" and lo<=q<p+20]
            res.append((regs,dates))
    return res
def check(t,a):
    rid=t["id"]; cat=int(t["catalog_year"])
    rd,cd,rg=nd(a.get("renewal_date")),nd(a.get("copyright_date")),nr(a.get("reg"))
    why=[]
    if rg.startswith("R") and not rg.startswith("RE"): rg=""; why.append("reg was an R number")
    if cd and rd and cd==rd: cd=""; why.append("copyright date = renewal date")
    if rd and abs(1900+int(rd[-2:])-cat)>1: rd=""; why.append("renewal date outside catalog year")
    if cd and not 26<= cat-(1900+int(cd[-2:])) <=30: cd=""; why.append("copyright date not ~28 years earlier")
    u=unit_vals(t,rid)
    if rg and u and not any(rg in regs[-1:] or rg.replace("EP","EF") in [x.replace("EP","EF") for x in regs[-1:]] for regs,_ in u):
        rg=""; why.append("reg isn't the one printed with this renewal")
    if cd and u and not any(cd in dates for _,dates in u):
        cd=""; why.append("copyright date not in this unit")
    return rd,cd,rg,why
