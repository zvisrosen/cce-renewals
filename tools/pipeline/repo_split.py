import csv,collections,re
csv.field_size_limit(10**9)
R="/home/claude/repo/cce-renewals/data/"
HATHI={"1954_janjun_music":"mdp.39015039642098","1954_juldec_music":"mdp.39015039642098"}
def fix_link(link, scan=""):
    if link.startswith("http") or not link: return link
    m=re.match(r"([A-Za-z]+-\d{4}[A-Za-z]*\.pdf)#page=(\d+)", link)
    if m: return f"https://onlinebooks.library.upenn.edu/cce/cache/{m.group(1)}#page={m.group(2)}"
    src=link.split("#")[0]; n=re.search(r"(\d+)\.jpg", scan or "")
    if src in HATHI and n: return f"https://babel.hathitrust.org/cgi/pt?id={HATHI[src]}&seq={int(n.group(1))}"
    if src=="1975_juldec_music" and n: return f"https://archive.org/details/catalogofcopyrig32952libr/page/n{int(n.group(1))-7}/mode/1up"
    return link
rows=list(csv.DictReader(open("/home/claude/cce_renewals_parsed.csv",encoding="utf-8-sig")))
cols=list(rows[0].keys())
scans={}
import gzip
for f in __import__("glob").glob(R+"entries/*.csv.gz"):
    ent=list(csv.DictReader(gzip.open(f,"rt",encoding="utf-8")))
    for e in ent:
        scans[e["entry_id"]]=e["scan"]; e["link"]=fix_link(e["link"],e["scan"])
    with gzip.open(f,"wt",encoding="utf-8",newline="") as g:
        w=csv.DictWriter(g,list(ent[0].keys())); w.writeheader(); w.writerows(ent)
for r in rows: r["link"]=fix_link(r["link"],scans.get(r["entry_id"],""))
by=collections.defaultdict(list)
for r in rows: by[r["catalog_year"]].append(r)
for y,L in sorted(by.items()):
    with open(R+f"renewals/{y}.csv","w",encoding="utf-8",newline="") as f:
        w=csv.DictWriter(f,cols); w.writeheader(); w.writerows(L)
yr={r["renewal_key"]:r["catalog_year"] for r in rows}
cl=list(csv.DictReader(open("/home/claude/cce_renewal_claimants.csv",encoding="utf-8-sig")))
with open(R+"claimants.csv","w",encoding="utf-8",newline="") as f:
    w=csv.writer(f); w.writerow(["renewal_key","catalog_year","name","as_printed","code","basis","of"])
    for c in cl: w.writerow([c["renewal_key"],yr.get(c["renewal_key"],""),c["name"],c["as_printed"],c["code"],c["basis"],c["of"]])
rc=[]
for r in rows:
    reasons=[]
    if r["parse"]!="full": reasons.append(("incomplete: "+r["parse"], "missing "+", ".join(f for f,v in (("renewal date",r["renewal_date"]),("registration no.",r["reg_key"] or r["label_no"]),("copyright date",r["reg_date"]),("claimant",r["claimants"])) if not v)))
    if r["date_check"]: reasons.append(("date check",r["date_check"]))
    if re.fullmatch(r"R\d{1,3}",r["renewal_key"]) or re.match(r"R0",r["renewal_key"]): reasons.append(("suspect renewal number","not a plausible 1946-series renewal number"))
    if "local model" in r["notes"]: reasons.append(("model-filled","fields filled by a local model; verify against the page"))
    if "carried over from the heading above" in r["notes"]: reasons.append(("heading carried over","periodical/series title or owner taken from an earlier heading; verify"))
    for a,b in reasons: rc.append([r["renewal_key"],r["catalog_year"],r["catalog_half"],r["class"],r["source"],r["printed_page"],r["link"],a,b])
PRI={"incomplete":"high","OCR disagreement":"high","suspect renewal number":"high","model-filled":"medium","date check":"medium","heading carried over":"low"}
for o in csv.DictReader(open("/home/claude/cce_renewals_checks.csv",encoding="utf-8-sig")):
    m=re.search(r"(19\d\d)",o["source"])
    rc.append(["",m.group(1) if m else "","","",o["source"],o.get("printed_page",""),fix_link(o.get("link",""),o.get("scan","")),"OCR disagreement",f"{o['field']}: {o['readings'] or o['current_value']} — {o['problem']} (entry {o['entry_id']})"])
with open(R+"rechecks.csv","w",encoding="utf-8",newline="") as f:
    w=csv.writer(f); w.writerow(["priority","renewal_key","catalog_year","catalog_half","class","source","printed_page","link","reason","detail"])
    order={"high":0,"medium":1,"low":2}
    rc=[[PRI[x[7].split(":")[0]]]+x for x in rc]
    rc.sort(key=lambda x:(order[x[0]],x[3],x[6] or "",x[1]))
    w.writerows(rc)
print(len(rows),len(rc),collections.Counter(x[8].split(':')[0] for x in rc))
