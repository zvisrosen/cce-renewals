import sys,pickle,collections,time
sys.path.insert(0,"/home/claude/r4")
import importlib, parse_entries; importlib.reload(parse_entries)
from parse_entries import parse_entry
out,left=pickle.load(open("/tmp/final4.pkl","rb"))
t0=time.time(); res=[]; err=collections.Counter()
for e in out:
    if e["copy"]!="main" or not e["r_numbers"]: continue
    try: rows=parse_entry(e)
    except Exception as x: err[type(x).__name__+str(x)[:60]]+=1; rows=[]
    res.append((e,rows))
print("time",round(time.time()-t0),"errors",err.most_common(5))
pickle.dump(res,open("/tmp/parsed.pkl","wb"))
st=collections.Counter(); byc=collections.defaultdict(collections.Counter); miss=0; extra=0
for e,rows in res:
    want=set(x for x in e["r_numbers"].split(";") if x); got={r["r"] for r in rows}
    miss+=len(want-got); extra+=len(got-want)
    for r in rows:
        st[r["parse"]]+=1; byc[(e["class"],e["year"][:3])][r["parse"]]+=1
print(st, "R in entry not in parse",miss,"parsed R not in entry",extra)
for k in sorted(byc): 
    c=byc[k]; n=sum(c.values()); print(k,n,{a:f"{100*b/n:.0f}%" for a,b in c.items()})
