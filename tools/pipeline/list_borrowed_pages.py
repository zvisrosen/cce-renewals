"""Write data/pages_borrowed.csv: the page images holding renewals whose fields were
borrowed (number found without its entry text), most such renewals first, in
batches of 100 for tools/cce_pull_pages.py --batch N. The scan leaf is taken from
the Internet Archive OCR page where the number is printed, when it is there once.

    python list_borrowed_pages.py      (run in the repo; reads /tmp/iaocr)
"""
import csv,glob,collections,re,json,gzip,os,sys
IA = sys.argv[1] if len(sys.argv) > 1 else '/tmp/iaocr'
rows=[]
for f in sorted(glob.glob('data/renewals/*.csv')): rows+=list(csv.DictReader(open(f)))
item_of=lambda r:(re.search(r'archive\.org/details/([^/]+)/',r['link']) or [None,None])[1]
# per item: IA page index of each R number, and the shift from IA index to scan leaf
loc={}; shift={}
byitem=collections.defaultdict(list)
for r in rows:
  it=item_of(r)
  if it: byitem[(it,r['source'])].append(r)
for (it,src),v in byitem.items():
  p=os.path.join(IA, f'{it}.json.gz')
  if not os.path.exists(p): continue
  pages=json.load(gzip.open(p))['pages']
  where=collections.defaultdict(set)
  for i,t in enumerate(pages):
    for k in re.findall(r'R\s?(\d{5,6})\b',t or ''): where[k].add(i)
  d=collections.Counter()
  for r in v:
    if 'not its entry text' in r['notes']: continue
    w=where.get(r['renewal_key'][1:]); m=re.search(r'/page/n(\d+)',r['link'])
    if w and len(w)==1 and m: d[int(m.group(1))-next(iter(w))]+=1
  if not d: continue
  s=d.most_common(1)[0][0]; shift[(it,src)]=s
  for r in v:
    w=where.get(r['renewal_key'][1:])
    if w and len(w)==1: loc[r['renewal_key']]=next(iter(w))+s
pages=collections.OrderedDict(); moved=0
for r in rows:
  if 'not its entry text' not in r['notes']: continue
  m=re.search(r'/page/(n\d+)',r['link']) or re.search(r'#page=(\d+)',r['link'])
  if not m: continue
  if m.group(1).startswith('n'):
    n=int(m.group(1)[1:])
    if r['renewal_key'] in loc and loc[r['renewal_key']]!=n: n=loc[r['renewal_key']]; moved+=1
    leaf=f"n{n}"
  else: leaf=f"pdf p{m.group(1)}"
  k=(r['source'],leaf)
  p=pages.setdefault(k,{'catalog_year':r['catalog_year'],'half':r['catalog_half'],'class':r['class'].split(' ')[0],'printed_page':r['printed_page'],'image_folder':r['source'],'scan_leaf':leaf,'renewals':[]})
  p['renewals'].append(r['renewal_key'])
# printed page: from non-borrowed rows on the same leaf
pp=collections.defaultdict(collections.Counter)
for r in rows:
  m=re.search(r'/page/(n\d+)',r['link'])
  if m and 'not its entry text' not in r['notes'] and r['printed_page'].isdigit(): pp[(r['source'],m.group(1))][r['printed_page']]+=1
for (src,leaf),p in pages.items():
  if pp.get((src,leaf)): p['printed_page']=pp[(src,leaf)].most_common(1)[0][0]
out=sorted(pages.values(),key=lambda p:(-len(p['renewals']),p['catalog_year']))
for i,p in enumerate(out,1):
  p['batch']=(i-1)//100+1; p['count']=len(p['renewals']); p['renewals']=' '.join(sorted(p['renewals'],key=lambda k:int(k[1:]) if k[1:].isdigit() else 0))
f=['batch','catalog_year','half','class','printed_page','image_folder','scan_leaf','count','renewals']
w=csv.DictWriter(open('data/pages_borrowed.csv','w',newline=''),f); w.writeheader(); w.writerows(out)
print('moved',moved,'pages',len(out),'rows',sum(p['count'] for p in out),[p['count'] for p in out[:12]], sum(p['count'] for p in out[:100]),sum(p['count'] for p in out[:300]))
