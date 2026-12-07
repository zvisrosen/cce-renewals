import json, glob, os, re, pickle, sys
sys.path.insert(0,"/home/claude/res")
from common import cc
MON="Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()
D2={"O":"0","o":"0","D":"0","Q":"0","I":"1","l":"1","|":"1","i":"1","!":"1","S":"5","s":"5","B":"8","Z":"2","z":"2","g":"9","q":"9","G":"6"}
L2={"0":"O","1":"l","5":"S","8":"B","2":"Z","6":"G"}
def fixdig(s): return "".join(D2.get(c,c) for c in s)
def paddle_norm(t):
    # renewal numbers: R + 4-6 digit-like chars
    t=re.sub(r"(?<![A-Za-z0-9])R\s?([0-9OoIl|SBZ]{4,6})(?=[^A-Za-z0-9]|$)", lambda m:"R"+fixdig(m.group(1)), t)
    t=re.sub(r"(?<![A-Za-z0-9])RI([0-9OoIl|SBZ]{3,5})(?=[^A-Za-z0-9]|$)", lambda m:"R1"+fixdig(m.group(1)), t)
    # dates: day month year with letter/digit swaps
    def fd(m):
        d,mo,y=m.group(1),m.group(2),m.group(3)
        mo2=mo[0].upper()+"".join(L2.get(c,c) for c in mo[1:]).lower()
        mo2=mo2.replace("Ju1","Jul").replace("0ct","Oct")
        if mo2 not in MON: return m.group(0)
        d,y=fixdig(d),fixdig(y)
        if not (d.isdigit() and y.isdigit() and 1<=int(d)<=31): return m.group(0)
        return f"{int(d)}{mo2}{y}"
    t=re.sub(r"(?<![A-Za-z0-9])([0-9OoIl|]{1,2})([A-Z0][a-z0-9]{2})([0-9OoIlSBZ]{2})(?=[^A-Za-z0-9]|$)", fd, t)
    # registration numbers: letter prefix + digit-like tail
    t=re.sub(r"(?<![A-Za-z0-9])([A-Z]{1,3})([0-9OIlSBZ]{3,7})(?=[^A-Za-z0-9]|$)",
             lambda m: m.group(1)+fixdig(m.group(2)) if sum(c.isdigit() for c in m.group(2))>=3 else m.group(0), t)
    return t
def load(root, paddle=False):
    pages={}
    for pj in glob.glob(root+"/*/pages.jsonl"):
        d=os.path.dirname(pj)
        for line in open(pj,encoding="utf-8"):
            p=json.loads(line)
            if not p.get("done"): continue
            f=os.path.join(d,"pages",f"p{p['index']:04d}.md")
            if not os.path.exists(f): continue
            t=open(f,encoding="utf-8").read()
            if paddle: t=paddle_norm(t)
            toks={"R":set(),"REG":set(),"DATE":set()}
            try:
                for _,ty,v in cc.fields_pos(t): toks[ty].add(v)
            except Exception as e: pass
            pages[(p["source"],p["scan"])]={"t":toks,"flags":p.get("flags",[]),"n":len(t)}
    return pages
if __name__=="__main__":
    mu=load("/tmp/mp/cce_renewals_ocr_MinerU2-5-Pro-2605-1-2B")
    pd=load("/tmp/mp/cce_renewals_ocr_PP-OCRv5-server",True)
    print(len(mu),len(pd))
    pickle.dump((mu,pd),open("/tmp/r4_readers.pkl","wb"))
