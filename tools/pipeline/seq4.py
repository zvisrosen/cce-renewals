import pickle, bisect, sys, collections, re
sys.path.insert(0,"/home/claude/res")
from common import cc
out,still=pickle.load(open("/tmp/final3.pkl","rb"))
by=pickle.load(open("/tmp/rdate.pkl","rb")); days=sorted(by)
def r_range(o,w=4):
    i=bisect.bisect_left(days,o-w); j=bisect.bisect_right(days,o+w)
    v=sorted(n for d in days[i:j] for n in by[d])
    if len(v)<5: return None
    return v[int(0.03*(len(v)-1))]-150, v[int(0.97*(len(v)-1))]+150
byid={e["entry_id"]:e for e in out}
def cands(r):
    c=[r["current_value"]] if r["current_value"] else []
    for part in r["readings"].split(" | "):
        if ":" in part:
            v=part.split(":")[0].strip()
            if v and v not in c: c.append(v)
    return c
left=[]; n=collections.Counter()
for r in still:
    e=byid.get(r["entry_id"])
    if r["field"]!="R" or not r["problem"].startswith("readings disagree") or not e:
        left.append(r); continue
    cs=[c for c in cands(r) if c[1:].isdigit()]
    cat=int(e["year"])
    ds=[d for d in e["dates"].split(";") if d and (o:=cc.date_ord(d)) and abs(int(d[-2:])+1900-cat)<=1]
    rng=[x for d in ds if (x:=r_range(cc.date_ord(d)))]
    ok=[c for c in cs if any(lo<=int(c[1:])<=hi for lo,hi in rng)]
    if rng and len(ok)==1:
        vals=[x for x in e["r_numbers"].split(";") if x]; cur=r["current_value"]
        if cur in vals and ok[0]!=cur: vals[vals.index(cur)]=ok[0]
        elif ok[0] not in vals: vals.append(ok[0])
        e["r_numbers"]=";".join(dict.fromkeys(vals))
        e["resolution"]+=("; " if e["resolution"] else "")+(f"R {cur}->{ok[0]}" if cur!=ok[0] else f"R {cur} kept")+" (the only reading that fits the renewal-number sequence for its date)"
        n["settled"]+=1
    else:
        left.append(r); n["open"]+=1
ids={r["entry_id"] for r in left}
oc_by=collections.defaultdict(list)
for r in left: oc_by[r["entry_id"]].append(f"{r['field']}: {r['readings'] or r['current_value']} — {r['problem']}")
for e in out:
    if e["status"]=="check" and e["entry_id"] not in ids:
        e["status"]="resolved"; e["to_check"]=""
    elif e["entry_id"] in ids: e["to_check"]="; ".join(oc_by[e["entry_id"]])
print(n, "open checks",len(left))
pickle.dump((out,left),open("/tmp/final4.pkl","wb"))
