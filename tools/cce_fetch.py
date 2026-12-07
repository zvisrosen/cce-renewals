#!/usr/bin/env python3
"""
cce_fetch.py - download Catalog of Copyright Entries renewal sections, 1947-1978,
using cce_renewals_manifest_1947-1978.csv (built from the Online Books Page year pages).

Sources
  * Online Books Page "cache" PDFs: renewal-only extracts for drama, maps, art,
    commercial prints and some periodicals.  Always renewals only.
  * Internet Archive volumes, two modes:
      --images  (recommended) fetch ONLY the renewal pages, as page images, using the
                item's small *_page_numbers.json to find the range.  No full volumes.
      default   download the whole volume PDF; add --slice to cut out the renewal
                section (and --delete-full to discard the volume afterwards).
  * Google Books / HathiTrust-only rows -> manual_todo.csv.

  Sections the Online Books Page PDFs already cover are skipped for scans unless
  --include-covered.  Renewal-only volumes (Parts 14A/14B 1947-50, music Part 5C
  1951-56) are fetched whole as one "Year" folder.  Printed start pages missing from the
  archive's page map are estimated from neighboring numbered pages.  Pages already on
  disk under an older folder name are hard-linked, not re-downloaded.  A page image that
  404s is pulled as a JP2 from the item's image archive; failures go to missing_pages.csv.
  If a start still can't be resolved, open the row's view_url, find the first renewal
  page, and put the viewer's n-number (e.g. n712) in the manifest's renewals_start.

Usage
  python cce_fetch.py --dry-run
  python cce_fetch.py --images --classes music film
  python cce_fetch.py --slice --delete-full --years 1958-1977
  Classes: 14A_nonmusic 14B_music books contrib periodicals drama music maps art
           prints film performing_arts visual_arts serials
  Default: every class except books/contrib (Gutenberg/NYPL cover those).

Certificate errors ("self-signed certificate in certificate chain") mean something on
the machine or network (antivirus HTTPS scanning, a campus or corporate proxy) re-signs
HTTPS traffic.  Fix:  pip install truststore   - the script then uses the Windows
certificate store, which trusts that interceptor.  Or set SSL_CERT_FILE to its CA file.

--slice needs pypdf (pip install pypdf).  Re-running skips files already on disk.
"""
import argparse, csv, json, os, re, shutil, ssl, sys, time, urllib.request, urllib.error

try:  # use the OS certificate store (fixes TLS-intercepting antivirus/proxies)
    import truststore
    truststore.inject_into_ssl()
except ImportError:
    pass

UA = "cce-renewals-fetch/1.2 (copyright records research)"
DEFAULT_SKIP = {"books", "contrib"}
# Pages to take after the start when the manifest gives no end point.
FALLBACK_PAGES = {"music": 220, "14A_nonmusic": 600, "14B_music": 400, "periodicals": 80,
                  "film": 40, "drama": 40, "maps": 20, "art": 20, "prints": 15,
                  "performing_arts": 40, "visual_arts": 20, "serials": 60}
RENEWAL_ONLY_VOLUMES = {"14A_nonmusic", "14B_music"}  # plus music 1951-56 (Part 5C)
HALF_ORDER = {"Year": 0, "JanJun": 1, "JulDec": 2, "Q1": 1, "Q2": 2, "Q3": 3, "Q4": 4}


class CertError(Exception):
    pass


def get(url, dest=None, tries=4, delay=2.0):
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=120) as r:
                if dest is None:
                    return r.read()
                tmp = dest + ".part"
                with open(tmp, "wb") as f:
                    while True:
                        b = r.read(1 << 20)
                        if not b:
                            break
                        f.write(b)
                os.replace(tmp, dest)
                return True
        except urllib.error.HTTPError as e:
            if e.code in (403, 404):
                print(f"  ! {e.code} {url}")
                return None
            print(f"  ! {e} (retry {i + 1})")
        except urllib.error.URLError as e:
            if isinstance(e.reason, ssl.SSLCertVerificationError):
                raise CertError(str(e.reason))
            print(f"  ! {e} (retry {i + 1})")
        except Exception as e:
            print(f"  ! {e} (retry {i + 1})")
        time.sleep(delay * (i + 1))
    return None


def ia_metadata(item):
    raw = get(f"https://archive.org/metadata/{item}")
    return json.loads(raw) if raw else None


def pick_pdf(meta):
    files = meta.get("files", [])
    pdfs = [f for f in files if f.get("name", "").lower().endswith(".pdf")]
    for fmt in ("Text PDF", "Additional Text PDF", "Image Container PDF"):
        for f in pdfs:
            if f.get("format") == fmt:
                return f["name"], int(f.get("size", 0) or 0)
    if pdfs:
        return pdfs[0]["name"], int(pdfs[0].get("size", 0) or 0)
    return None, 0


def norm_label(x):
    m = re.fullmatch(r"\s*\[?(\d+)\]?\s*", str(x or ""))
    if m:
        return m.group(1).lstrip("0") or "0"
    return str(x or "").strip()


def load_page_map(path):
    """Printed page labels, index = BookReader/PDF page index (0-based).
    Assumes page_numbers.json lists exactly the leaves in the access formats."""
    if not os.path.exists(path):
        return None
    try:
        d = json.load(open(path))
    except Exception:
        return None
    return [norm_label(p.get("pageNumber")) for p in d.get("pages", [])] or None


def load_leafnums(path):
    try:
        return [p.get("leafNum") for p in json.load(open(path)).get("pages", [])]
    except Exception:
        return None


def coverage(labels):
    if not labels:
        return "no page map"
    nums = [int(l) for l in labels if l.isdigit()]
    return f"{len(nums)}/{len(labels)} leaves labeled" + (f", printed {min(nums)}-{max(nums)}" if nums else "")


def interpolate(target, labels, half, after=None):
    """Estimate the index of an unlabeled printed page from nearby labeled pages."""
    if not labels or not target.isdigit():
        return None
    t = int(target)
    ests = sorted(i + (t - int(l)) for i, l in enumerate(labels)
                  if l.isdigit() and 0 < abs(t - int(l)) <= 30)
    groups, cur = [], []
    for e in ests:  # cluster agreeing estimates; separate clusters = restarted numbering
        if cur and e - cur[-1] > 3:
            groups.append(cur); cur = []
        cur.append(e)
    if cur:
        groups.append(cur)
    groups = [max(set(g), key=g.count) for g in groups if len(g) >= 3]
    groups = [g for g in groups if 0 <= g < len(labels)]
    if after is not None:
        groups = [g for g in groups if g > after]
    if not groups:
        return None
    return groups[-1] if half in ("JulDec", "Q3", "Q4") and after is None else groups[0]


def resolve(token, labels, half, after=None):
    """token: 'n123' = 0-based BookReader/PDF index; '123' = printed page."""
    if not token:
        return None
    if token.startswith("n"):
        return int(token[1:])
    if labels is None:
        return None
    token = norm_label(token)
    hits = [i for i, lab in enumerate(labels) if lab == token]
    if after is not None:
        hits = [i for i in hits if i > after]
    if not hits:
        return interpolate(token, labels, half, after)
    # Both halves in one item often restart page numbering: second half -> last match.
    return hits[-1] if half in ("JulDec", "Q3", "Q4") and after is None else hits[0]


def page_range(r, later_same_class, labels, n):
    """Return (start, end_exclusive, how) or (None, None, 'UNRESOLVED')."""
    if r.get("whole"):
        st = resolve(r["renewals_start"], labels, "JanJun") if r["renewals_start"] else 0
        return (st or 0), n, "whole_volume"
    start = resolve(r["renewals_start"], labels, r["half"])
    if start is None and not r["renewals_start"]:
        return 0, n, "end_of_volume"  # whole volume is renewals (1947-49 Part 14A/14B)
    if start is None:
        return None, None, "UNRESOLVED"
    end = resolve(r["next_section_start"], labels, r["half"], after=start)
    cap = FALLBACK_PAGES.get(r["class"], 40)
    if end is not None and end - start <= 3 * cap:
        return start, end, "next_section"
    renewal_only = r["class"] in RENEWAL_ONLY_VOLUMES or (r["class"] == "music" and int(r["year"]) <= 1956)
    if later_same_class and renewal_only:
        nxt = later_same_class[0]
        end = resolve(nxt["renewals_start"], labels, nxt["half"], after=start)
        if end is not None:
            return start, end, "next_half"
    return start, min(n, start + FALLBACK_PAGES.get(r["class"], 40)), "fallback_cap"


def is_renewal_only(r):
    return r["class"] in RENEWAL_ONLY_VOLUMES or (r["class"] == "music" and int(r["year"]) <= 1956)


def merge_renewal_only(rs):
    """Volumes that are all renewals (Parts 14A/14B, music Part 5C 1951-56) are fetched whole,
    as one Year section, instead of guessing where the second half begins."""
    out, seen = [], set()
    for r in rs:
        if is_renewal_only(r):
            key = (r["year"], r["class"])
            if key in seen:
                continue
            seen.add(key)
            m = dict(r, half="Year", next_section_start="", whole=True)
            out.append(m)
        else:
            out.append(r)
    return out


def index_existing(images_dir):
    """Map item -> {page index: path} for page images already on disk (any folder name)."""
    idx = {}
    if not os.path.isdir(images_dir):
        return idx
    for d in os.listdir(images_dir):
        if "_" not in d:
            continue
        item = d.rsplit("_", 1)[1]
        full = os.path.join(images_dir, d)
        for f in os.listdir(full):
            m = re.fullmatch(r"n(\d+)\.(jpg|jp2)", f)
            if m and os.path.getsize(os.path.join(full, f)) > 0:
                idx.setdefault(item, {})[int(m.group(1))] = os.path.join(full, f)
    return idx


def fetch_page(item, i, dest, leafnums, meta_box):
    """BookReader page image; on failure, the page's JP2 pulled out of the item's image archive."""
    url = f"https://archive.org/download/{item}/page/n{i}.jpg"
    if get(url, dest, tries=3):
        return True
    time.sleep(3)
    if get(url, dest, tries=2):
        return True
    if meta_box[0] is None:
        meta_box[0] = ia_metadata(item) or {}
    leaf = leafnums[i] if leafnums and i < len(leafnums) and leafnums[i] is not None else i
    for f in meta_box[0].get("files", []):
        nm = f.get("name", "")
        if not re.search(r"_jp2\.(zip|tar)$", nm):
            continue
        base = nm.rsplit(".", 1)[0]          # e.g. ITEM_jp2
        stem = base[:-4]                     # e.g. ITEM
        jp2 = dest[:-4] + ".jp2"
        if get(f"https://archive.org/download/{item}/{nm}/{base}%2F{stem}_{leaf:04d}.jp2", jp2, tries=2):
            try:
                from PIL import Image
                Image.open(jp2).convert("RGB").save(dest, quality=92)
                os.remove(jp2)
            except Exception:
                pass  # keep the .jp2 if Pillow can't convert it
            print(f"  (n{i} fetched from {nm})")
            return True
    print(f"  ! n{i}: not available as page image or JP2")
    return False


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--manifest", default="cce_renewals_manifest_1947-1978.csv")
    ap.add_argument("--out", default="cce_renewals")
    ap.add_argument("--classes", nargs="*")
    ap.add_argument("--years", default="1947-1978")
    ap.add_argument("--images", action="store_true", help="fetch only renewal pages as images (no full volumes)")
    ap.add_argument("--no-ia", action="store_true", help="skip Internet Archive volumes")
    ap.add_argument("--no-cache", action="store_true", help="skip Online Books Page renewal PDFs")
    ap.add_argument("--slice", action="store_true", help="cut renewal sections from full IA PDFs")
    ap.add_argument("--delete-full", action="store_true", help="delete each full IA PDF after slicing")
    ap.add_argument("--include-covered", action="store_true",
                    help="also fetch scans for sections the Online Books Page PDFs already cover")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--sleep", type=float, default=1.0)
    a = ap.parse_args()
    try:
        run(a)
    except CertError as e:
        sys.exit(f"\nCertificate verification failed ({e}).\n"
                 "Something on this machine or network is re-signing HTTPS (antivirus web\n"
                 "scanning or a proxy).  Run:  pip install truststore   and try again.")


def run(a):
    y0, y1 = (int(x) for x in a.years.split("-")) if "-" in a.years else (int(a.years),) * 2
    rows = [r for r in csv.DictReader(open(a.manifest, newline=""))
            if y0 <= int(r["year"]) <= y1 and
            (r["class"] in a.classes if a.classes else r["class"] not in DEFAULT_SKIP)]
    print(f"{len(rows)} manifest rows selected")
    covered = [r for r in rows if r["onlinebooks_renewal_pdf"]]
    for sub in ("ia", "onlinebooks", "slices", "images"):
        os.makedirs(os.path.join(a.out, sub), exist_ok=True)

    # 1. Online Books Page renewal-only PDFs
    if not a.no_cache:
        for url in sorted({r["onlinebooks_renewal_pdf"] for r in rows if r["onlinebooks_renewal_pdf"]}):
            dest = os.path.join(a.out, "onlinebooks", url.rsplit("/", 1)[-1])
            if os.path.exists(dest):
                continue
            print("onlinebooks", url)
            if not a.dry_run:
                get(url, dest)
                time.sleep(a.sleep)

    if not a.include_covered:
        rows = [r for r in rows if not r["onlinebooks_renewal_pdf"]]
        print(f"{len(covered)} rows already covered by Online Books Page renewal PDFs; "
              f"{len(rows)} left for scans (use --include-covered to fetch scans for all)")

    # 2. Manual list
    manual = [r for r in rows if r["source"] != "ia"]
    with open(os.path.join(a.out, "manual_todo.csv"), "w", newline="") as f:
        w = csv.writer(f)
        cols = ["year", "half", "class", "source", "item", "renewals_start", "view_url",
                "onlinebooks_renewal_pdf", "gutenberg_ebook"]
        w.writerow(cols)
        for r in manual:
            w.writerow([r[k] for k in cols])
    print(f"{len(manual)} Google/HathiTrust rows -> manual_todo.csv")
    if a.no_ia:
        return

    # 3. Internet Archive
    by_item = {}
    for r in rows:
        if r["source"] == "ia":
            by_item.setdefault(r["item"], []).append(r)
    log = open(os.path.join(a.out, "range_log.csv"), "w", newline="")
    lw = csv.writer(log)
    lw.writerow(["year", "half", "class", "item", "first_page", "last_page", "how"])
    mlog = open(os.path.join(a.out, "missing_pages.csv"), "a", newline="")
    mw = csv.writer(mlog)
    existing = index_existing(os.path.join(a.out, "images"))
    total_bytes, total_pages = 0, 0
    for item, rs in sorted(by_item.items()):
        rs.sort(key=lambda r: (r["class"], HALF_ORDER.get(r["half"], 9)))
        rs = merge_renewal_only(rs)
        idir = os.path.join(a.out, "ia")
        pn = os.path.join(idir, f"{item}_page_numbers.json")
        tags = [f"{r['year']}_{r['half']}_{r['class']}" for r in rs]  # used by --slice

        if a.images:
            if not os.path.exists(pn) and get(f"https://archive.org/download/{item}/{item}_page_numbers.json", pn) is None:
                print(f"  ! {item}: no page_numbers.json")
            labels, leafnums = load_page_map(pn), load_leafnums(pn)
            meta = None
            if labels:
                n = len(labels)
            else:
                meta = ia_metadata(item) or {}
                n = int((meta.get("metadata") or {}).get("imagecount") or 0) or 10 ** 6
            for idx, r in enumerate(rs):
                tag = f"{r['year']}_{r['half']}_{r['class']}"
                later = [x for x in rs[idx + 1:] if x["class"] == r["class"]]
                s, e, how = page_range(r, later, labels, n)
                lw.writerow([r["year"], r["half"], r["class"], item, "" if s is None else s + 1, e or "", how])
                if s is None:
                    print(f"  ! {tag} {item}: can't resolve start '{r['renewals_start']}' ({coverage(labels)})"
                          f" - put the n-number from the archive viewer in the manifest's renewals_start")
                    continue
                total_pages += e - s
                print(f"{tag} {item}: pages {s + 1}-{e} ({e - s}, {how})")
                if a.dry_run:
                    continue
                d = os.path.join(a.out, "images", f"{tag}_{item}")
                os.makedirs(d, exist_ok=True)
                have = existing.get(item, {})
                for i in range(s, e):
                    dest = os.path.join(d, f"n{i:04d}.jpg")
                    if os.path.exists(dest) or os.path.exists(dest[:-4] + ".jp2"):
                        continue
                    if i in have:  # already fetched under an earlier folder name: link, don't re-download
                        try:
                            os.link(have[i], dest)
                        except OSError:
                            shutil.copy2(have[i], dest)
                        continue
                    if fetch_page(item, i, dest, leafnums, meta_box := [meta]):
                        have[i] = dest
                    else:
                        mw.writerow([tag, item, f"n{i}"])
                        mlog.flush()
                    meta = meta_box[0]
                    time.sleep(a.sleep / 4)
            log.flush()
            continue

        want = [os.path.join(a.out, "slices", f"{t}_{item}.pdf") for t in tags]
        if a.slice and all(os.path.exists(p) for p in want):
            continue
        meta = ia_metadata(item)
        if not meta or "files" not in meta:
            print(f"  ! no metadata for {item} (dark or renamed?)")
            continue
        name, size = pick_pdf(meta)
        total_bytes += size
        print(f"{item}: {name} {size / 1e6:.0f} MB  [{', '.join(tags)}]")
        if a.dry_run or not name:
            continue
        pdf = os.path.join(idir, name)
        if not os.path.exists(pdf):
            get(f"https://archive.org/download/{item}/{name}", pdf)
        if not os.path.exists(pn):
            get(f"https://archive.org/download/{item}/{item}_page_numbers.json", pn)
        time.sleep(a.sleep)
        if a.slice and os.path.exists(pdf):
            slice_item(pdf, pn, item, rs, want, lw)
            log.flush()
            if a.delete_full:
                os.remove(pdf)
    if a.dry_run:
        if a.images:
            print(f"\nRenewal pages to fetch: {total_pages:,} across {len(by_item)} items")
        else:
            print(f"\nIA total: {total_bytes / 1e9:.1f} GB across {len(by_item)} items")


def slice_item(pdf, pn, item, rs, outs, lw):
    from pypdf import PdfReader, PdfWriter
    reader = PdfReader(pdf)
    n = len(reader.pages)
    labels = load_page_map(pn)
    if labels is not None and len(labels) != n:
        print(f"  ! {item}: page map has {len(labels)} entries, PDF has {n}; printed-page lookups may be off")
    for idx, (r, out) in enumerate(zip(rs, outs)):
        if os.path.exists(out):
            continue
        later = [x for x in rs[idx + 1:] if x["class"] == r["class"]]
        s, e, how = page_range(r, later, labels, n)
        lw.writerow([r["year"], r["half"], r["class"], item, "" if s is None else s + 1, e or "", how])
        if s is None:
            print(f"  ! {r['year']} {r['half']} {r['class']}: can't resolve start '{r['renewals_start']}'")
            continue
        w = PdfWriter()
        for i in range(s, max(s + 1, min(e, n))):
            w.add_page(reader.pages[i])
        with open(out, "wb") as f:
            w.write(f)
        print(f"  -> {os.path.basename(out)}  pdf pages {s + 1}-{e} ({how})")


if __name__ == "__main__":
    main()
