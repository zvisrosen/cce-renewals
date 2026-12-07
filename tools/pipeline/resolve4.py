import pickle, collections, re, csv, sys
out,oc=pickle.load(open("/tmp/final2.pkl","rb"))
MU,PD=pickle.load(open("/tmp/r4_readers.pkl","rb"))
byid={e["entry_id"]:e for e in out}
fld={"R":"r_numbers","REG":"reg_numbers","DATE":"dates"}
def fam(m):
    m=m.lower()
    return "lighton" if ("lighton" in m or m.strip()=="default") else "glm" if "glm" in m else "ia" if ("ia" in m or "archive" in m or "hocr" in m or "djvu" in m) else "text" if "text" in m else m.strip()
def cands(r):
    c={}
    for part in r["readings"].split(" | "):
        if ":" in part:
            v,ms=part.split(":",1); v=v.strip()
            if v: c.setdefault(v,set()).update(fam(x) for x in ms.split(",") if x.strip())
    if r["current_value"] and r["current_value"] not in c: c[r["current_value"]]=set()
    return c
stat=collections.Counter(); still=[]; acts=[]
for r in oc:
    key=(r["source"],r["scan"]); mu=MU.get(key); pd=PD.get(key); f=r["field"]
    if not mu and not pd: still.append(r); stat[(f,"no new reading")]+=1; continue
    cs=cands(r); cur=r["current_value"]
    sup={v:(fs|({"mineru"} if mu and v in mu["t"][f] else set())|({"paddle"} if pd and v in pd["t"][f] else set())) for v,fs in cs.items()}
    new={v for v in cs if (mu and v in mu["t"][f]) or (pd and v in pd["t"][f])}
    p=r["problem"]; dec=None
    if p.startswith("sequence") or p.startswith("cross-reference"):
        if cur in new: dec=("confirm",cur,"read the same by "+" and ".join(sorted(sup[cur]&{"mineru","paddle"}))+"; it is what the catalog prints")
    elif p.startswith("readings disagree"):
        sc=sorted(((len(s),v) for v,s in sup.items()),reverse=True)
        # LightOn and MinerU share some misreads (R68701, R90639 in the 1952 test), so
        # those two alone don't outvote another reading
        weak=sc and sup[sc[0][1]]<= {"lighton","mineru"} and len(sc)>1 and sc[1][0]>0
        if sc and new and sc[0][1] in new and sc[0][0]>=2 and (len(sc)==1 or sc[0][0]>sc[1][0]) and not weak:
            dec=("set",sc[0][1],f"{len(sup[sc[0][1]])} readings agree ("+", ".join(sorted(sup[sc[0][1]]))+")")
    elif p.startswith("only one") or p.startswith("not seen"):
        if cur in new: dec=("confirm",cur,"also read by "+" and ".join(sorted(sup[cur]&{"mineru","paddle"})))
        elif mu and pd:
            def near(a,b): return a!=b and len(a)==len(b) and sum(x!=y for x,y in zip(a,b))==1
            vars_={v for rd in (mu,pd) for v in rd["t"][f] if cur and near(cur,v)}
            if not vars_: dec=("drop",cur,"not read by MinerU or Paddle either")
            elif len(vars_)==1 and all(next(iter(vars_)) in rd["t"][f] for rd in (mu,pd)):
                v=next(iter(vars_)); dec=("set",v,"MinerU and Paddle both read "+v)
    if dec: acts.append((r,dec)); stat[(f,p.split(":")[0][:30],dec[0])]+=1
    else: still.append(r); stat[(f,p.split(":")[0][:30],"open")]+=1
for k,v in sorted(stat.items()): print(v,k)
# apply
note=collections.defaultdict(list)
for r,(kind,val,why) in acts:
    e=byid.get(r["entry_id"])
    if not e: continue
    f=fld[r["field"]]; vals=[x for x in e[f].split(";") if x]; cur=r["current_value"]
    if kind=="set":
        if cur in vals and val!=cur: vals[vals.index(cur)]=val
        elif val not in vals: vals.append(val)
        note[e["entry_id"]].append(f"{r['field']} {cur or '-'}->{val} ({why})" if val!=cur else f"{r['field']} {val} kept ({why})")
    elif kind=="confirm":
        note[e["entry_id"]].append(f"{r['field']} {val} kept ({why})")
    elif kind=="drop":
        if cur in vals: vals.remove(cur)
        note[e["entry_id"]].append(f"{r['field']} {cur} dropped ({why})")
    e[f]=";".join(dict.fromkeys(vals))
oc_by=collections.defaultdict(list)
for r in still: oc_by[r["entry_id"]].append(f"{r['field']}: {r['readings'] or r['current_value']} — {r['problem']}")
for e in out:
    if note[e["entry_id"]]: e["resolution"]="; ".join(x for x in [e["resolution"]]+note[e["entry_id"]] if x)
    if note[e["entry_id"]] or e["to_check"]:
        e["to_check"]="; ".join(oc_by[e["entry_id"]])
        e["status"]="check" if oc_by[e["entry_id"]] else "resolved"
print("open checks",len(still),"of",len(oc),"; entries still 'check'",sum(e["status"]=="check" for e in out))
pickle.dump((out,still),open("/tmp/final3.pkl","wb"))
