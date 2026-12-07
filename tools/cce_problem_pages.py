#!/usr/bin/env python3
r"""
cce_problem_pages.py - zip the page images with the most unresolved checks, so
they can be read directly.

Reads cce_renewals_checks.csv, ranks pages by how many checks they hold, and
puts the top N page images in a zip with a list (pages.csv) saying which image
is which page. Page images come from the cce_fetch folders; pages of PDFs
(Online Books, HathiTrust) are rendered at 300 dpi.

Usage
  python cce_problem_pages.py --checks cce_renewals_checks.csv --input F:\Downloads\cce_renewals --top 250
Writes cce_problem_pages.zip next to the checks file (or --out).
"""
import argparse
import collections
import csv
import io
import re
import sys
import zipfile
from pathlib import Path


def find_source_dir(root: Path, source: str):
    d = root / "images" / source
    return d if d.is_dir() else next((p for p in root.rglob(source) if p.is_dir()), None)


def find_pdf(root: Path, source: str):
    return next(iter(root.rglob(f"{source}.pdf")), None)


def image_file(folder: Path, scan: str):
    if (folder / scan).is_file():
        return folder / scan
    m = re.fullmatch(r"n0*(\d+)", scan)
    for p in folder.iterdir():
        if p.is_file() and p.suffix.lower() in (".jpg", ".jpeg", ".png", ".jp2", ".tif", ".tiff"):
            if p.stem == scan or (m and re.fullmatch(rf"n0*{m.group(1)}", p.stem)):
                return p
    return None


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--checks", required=True)
    ap.add_argument("--input", required=True, help="the cce_renewals folder (images\\, onlinebooks\\ ...)")
    ap.add_argument("--top", type=int, default=250)
    ap.add_argument("--out")
    a = ap.parse_args()
    root = Path(a.input)
    count, info = collections.Counter(), {}
    with open(a.checks, encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            k = (r["source"], r["scan"])
            count[k] += 1
            info[k] = r
    pages = count.most_common(a.top)
    out = Path(a.out) if a.out else Path(a.checks).with_name("cce_problem_pages.zip")
    missing = []
    rows = []
    with zipfile.ZipFile(out, "w", zipfile.ZIP_STORED) as z:
        for rank, ((source, scan), n) in enumerate(pages, 1):
            r = info[(source, scan)]
            base = f"{rank:03d}_{source}_{re.sub(r'[^A-Za-z0-9]+', '', scan)}"
            m = re.fullmatch(r"pdf p(\d+)", scan)
            try:
                if m:
                    pdf = find_pdf(root, source)
                    if not pdf:
                        raise FileNotFoundError("PDF not found")
                    import pypdfium2 as pdfium
                    doc = pdfium.PdfDocument(str(pdf))
                    img = doc[int(m.group(1)) - 1].render(scale=300 / 72).to_pil().convert("L")
                    doc.close()
                    buf = io.BytesIO()
                    img.save(buf, "JPEG", quality=85)
                    name = base + ".jpg"
                    z.writestr(name, buf.getvalue())
                else:
                    folder = find_source_dir(root, source)
                    f = image_file(folder, scan) if folder else None
                    if not f:
                        raise FileNotFoundError("image not found")
                    name = base + f.suffix.lower()
                    z.write(f, name)
            except Exception as ex:
                missing.append(f"{source} {scan}: {ex}")
                continue
            rows.append({"image": name, "source": source, "scan": scan, "printed_page": r["printed_page"],
                         "checks": n, "link": r["link"]})
            print(f"[{rank}/{len(pages)}] {name} ({n} checks)")
        buf = io.StringIO()
        w = csv.DictWriter(buf, fieldnames=["image", "source", "scan", "printed_page", "checks", "link"])
        w.writeheader()
        w.writerows(rows)
        z.writestr("pages.csv", buf.getvalue())
    print(f"\n{len(rows)} pages, {sum(r['checks'] for r in rows)} checks -> {out}")
    if missing:
        print(f"Not found ({len(missing)}):")
        for m in missing:
            print("  " + m)


if __name__ == "__main__":
    main()
