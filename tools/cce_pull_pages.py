#!/usr/bin/env python3
"""
cce_pull_pages.py - copy the page images listed in pages_to_review.csv out of the
cce_fetch.py image folders, so they can be checked by eye.

Usage
  python cce_pull_pages.py --input F:\\Downloads\\cce_renewals --list pages_to_review.csv
  (writes to F:\\Downloads\\cce_renewals\\pages_to_review\\ unless --out is given)
  python cce_pull_pages.py --input F:\\Downloads\\cce_renewals --list pages_borrowed.csv --batch 1
  (lists with a "batch" column: copies only that batch, to <list name>_batch<N>\\)

Each image is copied as  <year>_<half>_<class>_p<printed page>_<leaf>.<ext>
e.g. 1971_JulDec_music_p2609_n0927.jpg. The scan leaf is worked out from the
neighbouring page, so if a copied image shows the wrong page, the right one is
a leaf or two either side; --spread 1 also copies the leaves either side.
"""
import argparse, csv, os, re, shutil, sys


def find_image(folder, leaf):
    if not os.path.isdir(folder):
        return None
    files = sorted(f for f in os.listdir(folder) if re.search(r"\.(jpe?g|jp2|png|tiff?)$", f, re.I))
    m = re.fullmatch(r"n(\d+)", leaf)
    if m:
        n = int(m.group(1))
        for f in files:
            k = re.fullmatch(r"n?0*(\d+)\.\w+", f)        # n0138.jpg, or 00001167.jpg
            if k and int(k.group(1)) == n:
                return os.path.join(folder, f)
        return None
    m = re.fullmatch(r"pdf p(\d+)", leaf)
    if m:
        n = int(m.group(1))
        for f in files:                       # p0016.png, page_16.jpg, ..._016.png
            k = re.search(r"(\d+)\.\w+$", f)
            if k and int(k.group(1)) == n:
                return os.path.join(folder, f)
        if 0 < n <= len(files):               # fall back to position in the folder
            return os.path.join(folder, files[n - 1])
    return None


_pdfs = None


def render_pdf_page(root, folder_name, leaf, dest):
    """For Online Books volumes kept as PDFs: find <folder_name>.pdf anywhere under
    root and render the page as a PNG (needs: pip install pymupdf)."""
    global _pdfs
    m = re.fullmatch(r"pdf p(\d+)", leaf)
    if not m:
        return False
    if _pdfs is None:
        _pdfs = {}
        for d, _, fs in os.walk(root):
            for f in fs:
                if f.lower().endswith(".pdf"):
                    _pdfs.setdefault(os.path.splitext(f)[0].lower(), os.path.join(d, f))
    path = _pdfs.get(folder_name.lower())
    if not path:
        return False
    try:
        import pymupdf as fitz
    except ImportError:
        sys.exit("A PDF volume needs PyMuPDF to render its pages: pip install pymupdf")
    doc = fitz.open(path)
    n = int(m.group(1))
    if not 1 <= n <= doc.page_count:
        return False
    doc[n - 1].get_pixmap(dpi=300).save(dest)
    return True


def shift(leaf, d):
    m = re.fullmatch(r"n(\d+)", leaf)
    if m:
        return f"n{int(m.group(1)) + d:0{len(m.group(1))}d}"
    m = re.fullmatch(r"pdf p(\d+)", leaf)
    return f"pdf p{int(m.group(1)) + d}" if m else leaf


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", required=True, help="the cce_renewals folder (contains images\\)")
    ap.add_argument("--list", default="pages_to_review.csv")
    ap.add_argument("--out", default=None)
    ap.add_argument("--spread", type=int, default=0, help="also copy this many leaves either side")
    ap.add_argument("--batch", type=int, default=None, help="only this batch of a list with a batch column")
    a = ap.parse_args()
    base = os.path.splitext(os.path.basename(a.list))[0]
    out = a.out or os.path.join(a.input, "pages_to_review" if base == "pages_to_review" and a.batch is None
                                else base + (f"_batch{a.batch}" if a.batch is not None else ""))
    os.makedirs(out, exist_ok=True)
    found = missing = 0
    for r in csv.DictReader(open(a.list, encoding="utf-8-sig")):
        if a.batch is not None and r.get("batch") and int(r["batch"]) != a.batch:
            continue
        folder = os.path.join(a.input, "images", r["image_folder"])
        for d in range(-a.spread, a.spread + 1):
            leaf = shift(r["scan_leaf"], d)
            src = find_image(folder, leaf)
            tag = f"{r['catalog_year']}_{r['half']}_{r['class']}_p{r['printed_page']}_{leaf.replace(' ', '')}"
            if d:
                tag += f"_({'+' if d > 0 else ''}{d})"
            if src:
                shutil.copy2(src, os.path.join(out, tag + os.path.splitext(src)[1]))
                found += 1
            elif render_pdf_page(a.input, r["image_folder"], leaf, os.path.join(out, tag + ".png")):
                found += 1
            elif d == 0:
                print(f"not found: {r['image_folder']} {r['scan_leaf']} (printed page {r['printed_page']})")
                missing += 1
    print(f"copied {found} images to {out}; {missing} not found")


if __name__ == "__main__":
    main()
