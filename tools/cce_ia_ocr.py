#!/usr/bin/env python3
"""
cce_ia_ocr.py - fetch the Internet Archive's own OCR for the volumes whose page
images cce_fetch.py downloaded, as a third reading for cce_compare.py.

For every folder under <input>\\images (named like 1957_JanJun_film_<item>) it saves
<input>\\ia_ocr\\<item>.json.gz: the item's OCR text, one string per page, in the
archive's page order. cce_compare.py lines those pages up with the transcribed
pages itself (it checks the offset), so nothing here needs to be exact.

It uses, in order of preference:
  <item>_hocr_searchtext.txt.gz + <item>_hocr_pageindex.json.gz   (small)
  <item>_djvu.xml                                                (large, older items)

Usage
  python cce_ia_ocr.py --input F:\\Downloads\\cce_renewals
  python cce_ia_ocr.py --input F:\\Downloads\\cce_renewals --items catalogofcopyrig3125lib
  python cce_ia_ocr.py --input F:\\Downloads\\cce_renewals --manifest cce_renewals_manifest_1947-1978.csv

Re-running skips items already saved. Needs nothing beyond Python; uses truststore
if installed (same certificate fix as cce_fetch.py).
"""
import argparse, gzip, json, os, re, ssl, sys, time, urllib.error, urllib.request

try:
    import truststore
    truststore.inject_into_ssl()
except ImportError:
    pass

UA = "cce-renewals-fetch/1.2 (copyright records research)"


def get(url, tries=4, delay=2.0):
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=300) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            if e.code in (403, 404):
                return None
            print(f"  ! {e} (retry {i + 1})")
        except urllib.error.URLError as e:
            if isinstance(e.reason, ssl.SSLCertVerificationError):
                sys.exit(f"Certificate error: {e.reason}\n  pip install truststore  (see cce_fetch.py)")
            print(f"  ! {e} (retry {i + 1})")
        except Exception as e:
            print(f"  ! {e} (retry {i + 1})")
        time.sleep(delay * (i + 1))
    return None


def from_hocr(item, names):
    st = next((n for n in names if n.endswith("_hocr_searchtext.txt.gz")), None)
    pi = next((n for n in names if n.endswith("_hocr_pageindex.json.gz")), None)
    if not (st and pi):
        return None
    a, b = get(f"https://archive.org/download/{item}/{st}"), get(f"https://archive.org/download/{item}/{pi}")
    if not (a and b):
        return None
    text = gzip.decompress(a).decode("utf-8", "replace")
    index = json.loads(gzip.decompress(b).decode("utf-8"))
    return [text[p[0]:p[1]] for p in index]


def from_djvu(item, names):
    dj = next((n for n in names if n.endswith("_djvu.xml")), None)
    if not dj:
        return None
    print(f"  {dj} (large file) ...")
    raw = get(f"https://archive.org/download/{item}/{dj}")
    if not raw:
        return None
    x = raw.decode("utf-8", "replace")
    pages = []
    for obj in re.split(r"<OBJECT\b", x)[1:]:
        lines = []
        for line in re.findall(r"<LINE>(.*?)</LINE>", obj, flags=re.S):
            words = re.findall(r"<WORD[^>]*>(.*?)</WORD>", line, flags=re.S)
            lines.append(" ".join(w.strip() for w in words))
        pages.append("\n".join(lines))
    return pages


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--input", required=True, help="the cce_fetch output folder (contains images\\)")
    ap.add_argument("--out", help="default: <input>\\ia_ocr")
    ap.add_argument("--items", nargs="*", help="only these items")
    ap.add_argument("--manifest", help="cce_renewals_manifest_1947-1978.csv: also fetch the archive.org volumes "
                    "the Online Books PDFs were cut from")
    a = ap.parse_args()
    img = os.path.join(a.input, "images")
    out = a.out or os.path.join(a.input, "ia_ocr")
    os.makedirs(out, exist_ok=True)
    # folder names end in the archive.org item: 1957_JanJun_film_catalogofcopyrig3111213li
    items = {m.group(1) for d in os.listdir(img) if os.path.isdir(os.path.join(img, d))
             for m in [re.match(r"^\d{4}_[A-Za-z0-9]+_.+?_([A-Za-z0-9.\-]*\d[A-Za-z0-9.\-]*)$", d)] if m}
    if a.manifest:
        import csv
        for r in csv.DictReader(open(a.manifest, encoding="utf-8")):
            if r.get("source") == "ia" and r.get("item") and r.get("onlinebooks_renewal_pdf"):
                items.add(r["item"])
    items = sorted(items)
    if a.items:
        items = [i for i in items if i in a.items]
    print(f"{len(items)} items")
    failed = []
    for k, item in enumerate(items, 1):
        dest = os.path.join(out, f"{item}.json.gz")
        if os.path.exists(dest):
            continue
        print(f"[{k}/{len(items)}] {item}")
        meta = get(f"https://archive.org/metadata/{item}")
        names = [f.get("name", "") for f in json.loads(meta).get("files", [])] if meta else []
        kind, pages = "hocr", from_hocr(item, names)
        if pages is None:
            kind, pages = "djvu", from_djvu(item, names)
        if not pages:
            print("  ! no OCR text found")
            failed.append(item)
            continue
        with gzip.open(dest, "wt", encoding="utf-8") as f:
            json.dump({"item": item, "kind": kind, "pages": pages}, f)
        print(f"  {kind}: {len(pages)} pages")
        time.sleep(1)
    if failed:
        print(f"\nNo OCR for {len(failed)} items: {' '.join(failed)}")


if __name__ == "__main__":
    main()
