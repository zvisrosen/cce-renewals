#!/usr/bin/env python3
r"""
CCE Transcribe -- Catalog of Copyright Entries pages to text with LightOnOCR
=============================================================================
A version of htr_transcribe.py for the CCE renewals project. It reads what
cce_fetch.py downloaded, transcribes each page with LightOnOCR-3 through
Ollama, and records where every piece of text came from: the scan, the page
within it, the page number printed in the catalog, and the column.

Usage:
  python cce_transcribe.py --input cce_renewals
  python cce_transcribe.py --input cce_renewals --sources music --limit 5
  python cce_transcribe.py --input M:\hathi\1954_music.pdf
  python cce_transcribe.py --input cce_renewals --rebuild        (no model calls)
  python cce_transcribe.py --input cce_renewals --model glm-ocr   (second reading; writes
                                  to cce_renewals_ocr_glm-ocr and sends "Text Recognition:")

What it reads (from --input, a folder or a single PDF):
  images\<tag>_<item>\n0123.jpg   page images from cce_fetch.py --images; the item's
                                  page_numbers.json in ia\ gives printed page numbers
  any .pdf in the folder tree     Online Books Page renewal PDFs and manual
                                  HathiTrust/Google downloads (the ia\ folder of full
                                  volumes is skipped unless you point --input at it).
                                  Name manual downloads like cce_fetch's folders, e.g.
                                  1954_Year_music_mdp.39015039642098.pdf, and the year,
                                  half and class are recorded with every page.

Output (default: <input>_ocr, or <input>_ocr_<model> for another model), one
folder per source:
  <source>\pages\p0001.md         the transcription, one file per page, in parts:
                                  --- header ---, --- column 1 --- ..., --- footer ---
  <source>\pages\p0001.textlayer.txt
                                  PDFs only: the OCR text already embedded in the PDF
                                  (Google's, for HathiTrust copies), kept as a second
                                  witness for checking registration numbers
  <source>\pages.jsonl            per page: scan position, link to the page, printed
                                  page number (and how it was found), running head,
                                  foot, columns, flags
  <source>\<source>.md            the whole source as one stream, each column headed
                                  [[CCE source=... scan=n0712 page=1573 col=2]]
                                  so every entry can be traced to the printed page
  pages_summary.csv               every page of every source in one table

Printed page numbers come from two places and are checked against each other:
the archive's page map (archive.org images) and the page number LightOn reads
at the top or bottom of the page. A number is accepted when its neighbours run
in sequence with it; gaps are filled from the sequence and marked "inferred".

Columns: each page is cut into its columns before transcription (gutters are
found from the ink profile, printed column rules are ignored), so the model
never has to choose a reading order and every column is traceable. Use
--columns 1 to send whole pages instead. The running head ("266  CATALOG OF
COPYRIGHT ENTRIES  Jan.-June") and, on a section's first page, its title and
introductory note are cut off above the columns and read whole; so is the
bottom matter (a press signature and folio, a scanner's "Digitized by" footer).
The head is where the page number is read; scanner footers are dropped.

HathiTrust downloads begin with a generated notice page; it is skipped, and
page links still point at the page's position in the PDF.

Re-running skips pages already done. --redo-flagged retries flagged pages.
--rebuild re-derives page numbers and the stream files from saved pages.

Requirements:  python -m pip install requests pillow numpy pypdfium2
Model:         ollama pull richardyoung/lightonocr-3-4b

Adapted from htr_transcribe.py (Local HTR, MIT License).
"""

import argparse
import base64
import csv
import json
import re
import sys
import threading
import faulthandler
faulthandler.enable()
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta
from io import BytesIO
from pathlib import Path
from typing import Callable, Optional

from PIL import Image

if sys.platform == "win32":
    import io as _io
    sys.stdout = _io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
    sys.stderr = _io.TextIOWrapper(sys.stderr.buffer, encoding="utf-8", errors="replace")

Image.MAX_IMAGE_PIXELS = None

DEFAULT_MODEL = "richardyoung/lightonocr-3-4b"
IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".tif", ".tiff", ".jp2", ".webp"}
# LightOnOCR settings: bare image, its own sampling, no repeat penalty, 2048 px.
DIMS = [2048, 1536, 1120]
NUM_CTX = 16384
NUM_PREDICT = 8192
COL_MARK = "--- column {n} ---"

# ── Sources ───────────────────────────────────────────────────────────────────

SRC_TAG = re.compile(r"^(?P<year>19\d\d)_(?P<half>Year|JanJun|JulDec|Q[1-4])_(?P<cls>.+?)_(?P<item>[A-Za-z0-9.\-]+)$")
OBP_TAG = re.compile(r"^(?P<cls>Art|ComPrints|Drama|Maps|Periodicals)-(?P<year>19\d\d)(?P<half>JanJun|JulDec)?$")
OBP_CLASS = {"Art": "art", "ComPrints": "prints", "Drama": "drama", "Maps": "maps",
             "Periodicals": "periodicals"}


class Page:
    def __init__(self, source: "Source", index: int, loader: Callable[[], Image.Image],
                 scan_ref: str, textlayer: Optional[Callable[[], str]] = None):
        self.textlayer = textlayer  # the PDF's own (Google/IA) OCR text, kept as a second witness
        self.source = source
        self.index = index          # 1-based position within the source
        self.loader = loader
        self.scan_ref = scan_ref    # "n0712" (archive.org leaf) or "pdf p3"

    @property
    def key(self) -> str:
        return f"{self.source.name}#{self.index}"

    @property
    def out(self) -> Path:
        return self.source.dir / "pages" / f"p{self.index:04d}.md"


class Source:
    def __init__(self, name: str, kind: str, path: Path, out_root: Path):
        self.name = name
        self.kind = kind            # "ia_images" or "pdf"
        self.path = path
        self.dir = out_root / name
        self.pages: list[Page] = []
        self.meta = {"source": name, "kind": kind, "path": str(path)}
        m = SRC_TAG.match(name)
        if m:
            self.meta.update(year=m["year"], half=m["half"], cls=m["cls"])
            self.meta["ia_item" if kind == "ia_images" else "item"] = m["item"]
        else:
            m = OBP_TAG.match(path.stem)
            if m:
                self.meta.update(year=m["year"], half=m["half"] or "Year",
                                 cls=OBP_CLASS[m["cls"]], obp_pdf=path.name)
        self.ia_labels: Optional[list[str]] = None


_pdf_lock = threading.Lock()


def pdf_page_count(path: Path) -> int:
    import pypdfium2 as pdfium
    with _pdf_lock:
        doc = pdfium.PdfDocument(str(path))
        try:
            return len(doc)
        finally:
            doc.close()


def render_pdf_page(path: Path, page_no: int, dpi: int) -> Image.Image:
    import pypdfium2 as pdfium
    with _pdf_lock:
        doc = pdfium.PdfDocument(str(path))
        try:
            return doc[page_no - 1].render(scale=dpi / 72).to_pil()
        finally:
            doc.close()


def pdf_text(path: Path, page_no: int) -> str:
    import pypdfium2 as pdfium
    with _pdf_lock:
        doc = pdfium.PdfDocument(str(path))
        try:
            tp = doc[page_no - 1].get_textpage()
            return tp.get_text_range() or ""
        finally:
            doc.close()


def is_hathi_cover(path: Path) -> bool:
    """HathiTrust downloads start with a generated notice page, not a catalog page."""
    try:
        t = pdf_text(path, 1)
    except Exception:
        return False
    return "hathitrust" in t.lower() and ("hdl.handle.net" in t or "babel.hathitrust" in t)


def load_ia_labels(ia_dir: Path, item: str) -> Optional[list[str]]:
    p = ia_dir / f"{item}_page_numbers.json"
    if not p.exists():
        return None
    try:
        pages = json.loads(p.read_text(encoding="utf-8")).get("pages", [])
    except Exception:
        return None
    out = []
    for e in pages:
        m = re.fullmatch(r"\s*\[?(\d+)\]?\s*", str(e.get("pageNumber") or ""))
        out.append((m.group(1).lstrip("0") or "0") if m else "")
    return out


def discover(inp: Path, out_root: Path, dpi: int, ia_dir: Optional[Path]) -> list[Source]:
    sources: list[Source] = []
    if inp.is_file():
        return [pdf_source(inp, inp.stem, out_root, dpi)]

    ia_dir = ia_dir or (inp / "ia")
    img_root = inp / "images" if (inp / "images").is_dir() else inp
    for d in sorted(x for x in img_root.iterdir() if x.is_dir() and x.name not in ("ia", "_ocr")):
        imgs = sorted(f for f in d.iterdir() if f.suffix.lower() in IMAGE_EXTS)
        if not imgs:
            continue
        s = Source(d.name, "ia_images", d, out_root)
        item = s.meta.get("ia_item")
        if item:
            s.ia_labels = load_ia_labels(ia_dir, item)
        for i, f in enumerate(imgs, 1):
            m = re.match(r"n(\d+)", f.stem)
            s.pages.append(Page(s, i, (lambda f=f: Image.open(f)),
                                f"n{int(m.group(1)):04d}" if m else f.name))
        sources.append(s)

    for pdf in sorted(inp.rglob("*.pdf"), key=lambda p: str(p).lower()):
        rel = pdf.relative_to(inp)
        if (rel.parts and rel.parts[0] == "ia") or out_root.resolve() in pdf.resolve().parents:
            continue
        try:
            n = pdf_page_count(pdf)
        except Exception as e:
            print(f"  SKIPPED (can't open): {rel}: {e}")
            continue
        sources.append(pdf_source(pdf, pdf.stem, out_root, dpi, n))
    return sources


def pdf_source(pdf: Path, name: str, out_root: Path, dpi: int, n: Optional[int] = None) -> "Source":
    s = Source(name, "pdf", pdf, out_root)
    n = n or pdf_page_count(pdf)
    first = 2 if is_hathi_cover(pdf) else 1
    if first == 2:
        s.meta["hathitrust_cover_skipped"] = True
    for i in range(first, n + 1):      # index = page number within the PDF
        s.pages.append(Page(s, i, (lambda p=pdf, i=i: render_pdf_page(p, i, dpi)), f"pdf p{i}",
                            textlayer=(lambda p=pdf, i=i: pdf_text(p, i))))
    return s

# ── Columns ───────────────────────────────────────────────────────────────────

def find_columns(img: Image.Image, max_cols: int = 3) -> list[tuple[int, int]]:
    """x-ranges of the text columns, found from gutters in the ink profile.
    Returns [(0, width)] when no clear gutter is found."""
    import numpy as np
    W, H = img.size
    scale = 1000 / W if W > 1000 else 1.0
    small = img.convert("L").resize((max(1, int(W * scale)), max(1, int(H * scale))))
    a = np.asarray(small, dtype=np.float32)
    lo, hi = np.percentile(a, 5), np.percentile(a, 95)
    if hi - lo < 30:
        return [(0, W)]
    ink = a < (lo + hi) / 2
    h, w = ink.shape
    # Ignore scanner borders: columns/rows that are mostly dark
    colfrac = ink.mean(axis=0)
    rowfrac = ink.mean(axis=1)
    xs = np.where((colfrac > 0.003) & (colfrac < 0.6))[0]
    ys = np.where((rowfrac > 0.003) & (rowfrac < 0.6))[0]
    if len(xs) < 10 or len(ys) < 10:
        return [(0, W)]
    x0, x1 = int(xs[0]), int(xs[-1])
    y0, y1 = int(ys[0]), int(ys[-1])
    body = ink[y0 + int(0.08 * (y1 - y0)): y1 - int(0.04 * (y1 - y0)), x0:x1 + 1]
    if body.shape[0] < 20:
        return [(0, W)]
    prof = body.mean(axis=0)
    # Erase thin printed column rules: minimum over a small window
    k = max(3, int(0.008 * w))
    pad = np.pad(prof, k, mode="edge")
    mins = np.array([pad[i:i + 2 * k + 1].min() for i in range(len(prof))])
    cw = len(prof)
    thresh = max(0.004, 0.06 * float(np.median(prof)))
    low = mins <= thresh
    gutters = []
    i = 0
    while i < cw:
        if low[i]:
            j = i
            while j < cw and low[j]:
                j += 1
            if j - i >= max(4, int(0.012 * cw)) and 0.2 * cw < (i + j) / 2 < 0.8 * cw:
                gutters.append((i, j))
            i = j
        else:
            i += 1
    if not gutters:
        return [(0, W)]
    # Keep gutters that split the text into columns of similar width
    for n in range(min(max_cols, len(gutters) + 1), 1, -1):
        target = [cw * k / n for k in range(1, n)]
        chosen = []
        for t in target:
            g = min(gutters, key=lambda g: abs((g[0] + g[1]) / 2 - t))
            if abs((g[0] + g[1]) / 2 - t) < 0.12 * cw and g not in chosen:
                chosen.append(g)
        if len(chosen) == n - 1:
            edges = [0] + [int((g[0] + g[1]) / 2) for g in sorted(chosen)] + [cw]
            widths = [edges[k + 1] - edges[k] for k in range(n)]
            # each column must carry text across most of its width (a ragged-right
            # blank inside one column is not a gutter)
            filled = all(float((prof[edges[k] + 2:edges[k + 1] - 2] > thresh).mean()) > 0.7
                         for k in range(n))
            if min(widths) > 0.6 * max(widths) and filled:
                cols, padx = [], int(0.006 * w)
                for k in range(n):
                    a0 = x0 + edges[k] - (padx if k else 2 * padx)
                    a1 = x0 + edges[k + 1] + (padx if k < n - 1 else 2 * padx)
                    cols.append((max(0, int(a0 / scale)), min(W, int(a1 / scale))))
                return cols
    return [(0, W)]

def find_head_cut(img: Image.Image, cols: list[tuple[int, int]]) -> int:
    """y where the full-width top matter ends, or 0: the running head (page number,
    catalog title, period) and, on a section's first page, its centred title and
    introductory note. Cutting it off keeps those lines whole instead of slicing
    them into the columns. Only for multi-column pages.

    Works on horizontal bands of ink separated by white rows across the whole text
    width. Column body text almost never leaves a row white across all columns, so
    the bands above the body are the top matter."""
    if len(cols) < 2:
        return 0
    import numpy as np
    W, H = img.size
    scale = 1300 / W if W > 1300 else 1.0
    small = img.convert("L").resize((max(1, int(W * scale)), max(1, int(H * scale))))
    a = np.asarray(small, dtype=np.float32)
    lo, hi = np.percentile(a, 5), np.percentile(a, 95)
    ink = a < (lo + hi) / 2
    xa = max(int(cols[0][0] * scale), int(0.035 * ink.shape[1]))   # clear of a margin watermark
    xb = min(int(cols[-1][1] * scale), ink.shape[1] - int(0.01 * ink.shape[1]))
    h, width = ink.shape[0], xb - xa
    region = ink[:, xa:xb]
    rows = region.mean(axis=1)
    blank = region.sum(axis=1) <= max(2, int(0.006 * (xb - xa)))   # column rules alone still count as white
    bands, y = [], 0
    while y < int(0.45 * h):
        if blank[y]:
            y += 1
            continue
        y0 = y
        while y < h and not blank[y]:
            y += 1
        colink = region[y0:y].sum(axis=0)
        xs = np.flatnonzero(colink)
        l, r = xs[0] / width, 1 - xs[-1] / width
        # a printed horizontal rule (possibly skewed over several rows): ink in almost
        # every x across the full width, but only a few pixels deep
        span = colink[xs[0]:xs[-1] + 1]
        if 1 - l - r < 0.05 and (y - y0) <= 0.005 * h:
            continue        # a speck, or the tail of a descender
        rule = (l < 0.12 and r < 0.12 and (y - y0) <= 0.025 * h
                and (span > 0).mean() > 0.92 and np.median(span) <= 6)
        bands.append({"y0": y0, "y1": y, "l": l, "r": r, "rule": bool(rule)})
    if not bands:
        return 0
    # pieces of one line set at slightly different heights (a page number printed
    # lower than the title beside it) belong together
    merged = [bands[0]]
    for b in bands[1:]:
        m = merged[-1]
        if (not m["rule"] and not b["rule"] and b["y0"] - m["y1"] <= 0.008 * h
                and b["y1"] - m["y0"] <= 0.035 * h):
            m.update(y1=b["y1"], l=min(m["l"], b["l"]), r=min(m["r"], b["r"]))
        else:
            merged.append(b)
    bands = merged

    def gap_after(i: int) -> int:
        return (bands[i + 1]["y0"] if i + 1 < len(bands) else h) - bands[i]["y1"]

    end, i = None, 0
    b0 = bands[0]
    # running head: one short line near the top, then a rule or clear white space
    if b0["y0"] < 0.12 * h and b0["y1"] - b0["y0"] <= 0.03 * h and not b0["rule"]:
        nxt = bands[1] if len(bands) > 1 else None
        if (nxt and nxt["rule"]) or gap_after(0) >= 0.012 * h:
            end, i = 0, 1
    while i < len(bands) and bands[i]["rule"]:
        end, i = i, i + 1
    # centred matter below it: section title, introductory note
    while i < len(bands) and bands[i]["l"] > 0.1 and bands[i]["r"] > 0.1 \
            and bands[i]["y1"] < 0.4 * h and bands[i]["y1"] - bands[i]["y0"] < 0.2 * h:
        end, i = i, i + 1
    if end is None:
        return 0
    if bands[end]["rule"] and end > 0:      # leave a rule under the head with the columns
        end -= 1
    y1 = bands[end]["y1"]
    return int((y1 + min(gap_after(end), int(0.04 * h)) / 2) / scale)

def find_foot_cut(img: Image.Image, cols: list[tuple[int, int]]) -> int:
    """y where the bottom matter begins, or 0 if the body runs to the end: a printed
    folio or press signature ("230442 O - 52 - 18 ... 265") and a scanner's footer
    such as Google's "Digitized by / Original from". These are short lines set off
    by white space below the last line of the columns."""
    import numpy as np
    W, H = img.size
    scale = 1300 / W if W > 1300 else 1.0
    small = img.convert("L").resize((max(1, int(W * scale)), max(1, int(H * scale))))
    a = np.asarray(small, dtype=np.float32)
    lo, hi = np.percentile(a, 5), np.percentile(a, 95)
    ink = a < (lo + hi) / 2
    w = ink.shape[1]
    xa = max(int(cols[0][0] * scale), int(0.035 * w))   # keep clear of a margin watermark
    xb = min(int(cols[-1][1] * scale), w - int(0.01 * w))
    region = ink[:, xa:xb]
    h = region.shape[0]
    blank = region.sum(axis=1) <= max(2, int(0.006 * (xb - xa)))
    groups, y = [], h - 1
    while y > int(0.8 * h):           # bands from the bottom up
        if blank[y]:
            y -= 1
            continue
        y1 = y
        while y > 0 and not blank[y]:
            y -= 1
        groups.append((y + 1, y1 + 1))
    cut = 0
    for i, (g0, g1) in enumerate(groups):
        if g1 - g0 > 0.035 * h or g0 < 0.84 * h:
            break                     # a block of column text, not a short bottom line
        above = groups[i + 1][1] if i + 1 < len(groups) else int(0.8 * h)
        if g0 - above >= 0.006 * h:   # set off by white space: the bottom matter can start here
            cut = (above + g0) // 2
    return int(cut / scale)

# ── Model ─────────────────────────────────────────────────────────────────────

def preprocess(img: Image.Image) -> Image.Image:
    try:
        import numpy as np
        arr = np.asarray(img.convert("L"), dtype=np.float32)
        lo, hi = np.percentile(arr, 2), np.percentile(arr, 98)
        if hi > lo:
            arr = np.clip((arr - lo) / (hi - lo) * 255, 0, 255)
        return Image.fromarray(arr.astype("uint8")).convert("RGB")
    except ImportError:
        return img.convert("RGB")


def to_b64(img: Image.Image, max_dim: int) -> str:
    w, h = img.size
    if max(w, h) > max_dim:
        s = max_dim / max(w, h)
        img = img.resize((int(w * s), int(h * s)), Image.LANCZOS)
    buf = BytesIO()
    img.save(buf, format="JPEG", quality=92)
    return base64.b64encode(buf.getvalue()).decode()


class Ollama:
    def __init__(self, api: str, keep_alive: str = "15m"):
        import requests
        self.api = api.rstrip("/")
        self.keep_alive = keep_alive
        self.prompt = ""      # LightOn wants the bare image; GLM-OCR wants "Text Recognition:"
        self.dims = list(DIMS)  # longest side tried first, then smaller on failure
        self.http = requests.Session()

    def has(self, model: str) -> bool:
        r = self.http.get(f"{self.api}/api/tags", timeout=5)
        r.raise_for_status()
        return any(m["name"] == model or m["name"].startswith(model + ":")
                   for m in r.json().get("models", []))

    def warm(self, model: str) -> None:
        try:
            self.http.post(f"{self.api}/api/generate",
                           json={"model": model, "keep_alive": self.keep_alive}, timeout=300)
        except Exception:
            pass

    def unload(self, model: str) -> None:
        try:
            self.http.post(f"{self.api}/api/generate", json={"model": model, "keep_alive": 0},
                           timeout=15)
        except Exception:
            pass

    def ocr(self, model: str, img: Image.Image) -> str:
        import requests
        dims, last, think = list(self.dims), "", True
        while dims:
            payload = {"model": model,
                       "messages": [{"role": "user", "content": self.prompt, "images": [to_b64(img, dims[0])]}],
                       "options": {"num_ctx": NUM_CTX, "num_predict": NUM_PREDICT},
                       "keep_alive": self.keep_alive, "stream": False}
            if think:
                payload["think"] = False
            try:
                r = self.http.post(f"{self.api}/api/chat", json=payload, timeout=900)
                if r.status_code == 400 and think and "think" in r.text.lower():
                    think = False
                    continue
                if r.status_code == 500:
                    last = r.text[:200]
                    dims.pop(0)
                    continue
                r.raise_for_status()
                text = r.json()["message"]["content"]
                return re.sub(r"<think>.*?</think>", "", text, flags=re.S).strip()
            except requests.RequestException as e:
                last = str(e)
                break
        return f"[ERROR: {last}]"

class HFModel:
    """A Hugging Face vision model run in-process with transformers, for models
    Ollama cannot serve with images (MinerU2.5). Same interface as Ollama.
    Needs: pip install torch torchvision transformers accelerate (CUDA build of torch).

    Speed: transformers generates one token per step however many images are in
    the batch, so the time per step is almost the same for 1 image or 8. Requests
    from all page workers (each column, head and foot strip) go into one queue, and
    a single GPU thread reads them in batches of up to --batch images."""
    def __init__(self, model_id: str, batch: int = 8):
        self.model_id = model_id
        self.prompt = "\nText Recognition:"     # MinerU2.5's text-block prompt
        self.dims = list(DIMS)
        self.batch = max(1, batch)
        self._m = self._p = None
        self._q = None
        self._thread = None

    def has(self, model: str) -> bool:
        return True

    def unload(self, model: str):
        self._m = None

    def warm(self, model: str):
        import os
        # transformers loads weights on a pool of threads; on Windows with Python 3.15
        # that crashes (access violation). Load on one thread, onto the CPU, then move.
        os.environ.setdefault("HF_DEACTIVATE_ASYNC_LOAD", "1")
        os.environ.setdefault("HF_ENABLE_PARALLEL_LOADING", "false")
        import torch
        from transformers import AutoProcessor
        try:
            from transformers import AutoModelForImageTextToText as Auto
        except ImportError:
            from transformers import Qwen2VLForConditionalGeneration as Auto
        self._p = AutoProcessor.from_pretrained(self.model_id)
        self._p.tokenizer.padding_side = "left"          # needed for batched generation
        print("  loading weights ...", flush=True)
        try:
            self._m = Auto.from_pretrained(self.model_id, dtype=torch.bfloat16, attn_implementation="sdpa")
        except Exception:
            self._m = Auto.from_pretrained(self.model_id, dtype=torch.bfloat16)
        if torch.cuda.is_available():
            self._m = self._m.to("cuda")
        self._m.eval()
        print(f"  model on {self._m.device}, batch {self.batch}", flush=True)
        import queue
        self._q = queue.Queue()
        self._thread = threading.Thread(target=self._serve, daemon=True)
        self._thread.start()

    def _prep(self, img: Image.Image) -> Image.Image:
        im = img.convert("RGB")
        top = self.dims[0]
        if max(im.size) > top:
            k = top / max(im.size)
            im = im.resize((max(1, int(im.size[0] * k)), max(1, int(im.size[1] * k))), Image.LANCZOS)
        return im

    def _generate(self, ims: list, max_new: int) -> list:
        import torch
        msgs = [{"role": "user", "content": [{"type": "image"}, {"type": "text", "text": self.prompt}]}]
        text = self._p.apply_chat_template(msgs, tokenize=False, add_generation_prompt=True)
        inp = self._p(text=[text] * len(ims), images=ims, return_tensors="pt", padding=True).to(self._m.device)
        with torch.inference_mode():
            # no no_repeat_ngram_size: it is checked in Python at every step and is very
            # slow; runaway loops are cut afterwards by clean() instead
            out = self._m.generate(**inp, max_new_tokens=max_new or NUM_PREDICT, do_sample=False,
                                   repetition_penalty=1.02)
        return [t.strip() for t in self._p.batch_decode(out[:, inp["input_ids"].shape[1]:],
                                                        skip_special_tokens=True)]

    def _serve(self):
        """Each queue item is one request: all the images of one ocr_many call (a page's
        columns, or a head strip). Requests are never split across batches, so a page
        isn't left waiting for a later batch to finish its last column."""
        import queue
        held = None
        while True:
            reqs = [held if held is not None else self._q.get()]
            held = None
            n = len(reqs[0][0])
            deadline = time.time() + 0.25
            while n < self.batch:
                try:
                    r = self._q.get(timeout=max(0.0, deadline - time.time()))
                except queue.Empty:
                    break
                if n + len(r[0]) > self.batch or r[1] != reqs[0][1]:
                    held = r          # starts the next batch
                    break
                reqs.append(r)
                n += len(r[0])
            ims = [im for r in reqs for im in r[0]]
            max_new = reqs[0][1]
            try:
                res = self._generate(ims, max_new)
            except Exception as e:
                if len(ims) > 1:
                    print(f"  batch of {len(ims)} failed ({str(e)[:80]}); reading one at a time. "
                          f"If this repeats, lower --batch.", flush=True)
                res = []
                for im in ims:
                    try:
                        import torch; torch.cuda.empty_cache()
                    except Exception:
                        pass
                    try:
                        res.append(self._generate([im], max_new)[0])
                    except Exception as e2:
                        res.append(f"[ERROR: {e2}]")
            k = 0
            for r in reqs:
                m = len(r[0])
                r[2]["text"] = res[k:k + m]
                k += m
                r[2]["done"].set()

    def ocr_many(self, model: str, imgs: list, max_new: int = 0) -> list:
        if self._m is None:
            self.warm(model)
        box = {"done": threading.Event()}
        self._q.put(([self._prep(im) for im in imgs], max_new, box))
        box["done"].wait()
        return box["text"]

    def ocr(self, model: str, img: Image.Image, max_new: int = 0) -> str:
        return self.ocr_many(model, [img], max_new)[0]


class PaddleModel:
    """PaddleOCR PP-OCRv5: a conventional text detector plus line recogniser (not a
    language model), so its mistakes are independent of the vision-LLM readings and
    it cannot invent plausible text. Fast. Needs, in the same Python:
        python -m pip install paddlepaddle-gpu==3.2.0 -i https://www.paddlepaddle.org.cn/packages/stable/cu126/
        python -m pip install paddleocr
    --model paddle (server models, default) or paddle:mobile."""
    def __init__(self, size: str = "server"):
        self.size = size if size in ("server", "mobile") else "server"
        self.prompt = ""
        self.dims = list(DIMS)
        self._ocr = None
        self._lock = threading.Lock()

    def has(self, model: str) -> bool:
        return True

    def unload(self, model: str):
        self._ocr = None

    def warm(self, model: str):
        import os
        os.environ.setdefault("PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK", "True")
        from paddleocr import PaddleOCR
        kw = dict(use_doc_orientation_classify=False, use_doc_unwarping=False,
                  use_textline_orientation=False,
                  text_detection_model_name=f"PP-OCRv5_{self.size}_det",
                  text_recognition_model_name=f"PP-OCRv5_{self.size}_rec")
        try:
            self._ocr = PaddleOCR(device="gpu", **kw)
        except Exception as e:
            print(f"  GPU not available to Paddle ({e}); using CPU", flush=True)
            self._ocr = PaddleOCR(device="cpu", **kw)
        print(f"  PP-OCRv5 {self.size} loaded", flush=True)

    @staticmethod
    def _lines(res) -> str:
        """Group detected boxes into text lines (top to bottom, left to right)."""
        texts = list(res["rec_texts"])
        boxes = res.get("rec_boxes")
        if boxes is None or len(boxes) != len(texts):
            return "\n".join(texts)
        items = []
        for t, bx in zip(texts, boxes):
            x0, y0, x1, y1 = [float(v) for v in bx]
            if t.strip():
                items.append((y0, y1, x0, t))
        items.sort(key=lambda r: ((r[0] + r[1]) / 2, r[2]))
        lines, cur = [], []
        for it in items:
            if cur:
                cy0 = sum(c[0] for c in cur) / len(cur)
                cy1 = sum(c[1] for c in cur) / len(cur)
                mid = (it[0] + it[1]) / 2
                if cy0 <= mid <= cy1:
                    cur.append(it)
                    continue
                lines.append(cur)
            cur = [it]
        if cur:
            lines.append(cur)
        return "\n".join(" ".join(c[3] for c in sorted(l, key=lambda c: c[2])) for l in lines)

    def ocr_many(self, model: str, imgs: list, max_new: int = 0) -> list:
        import numpy as np
        if self._ocr is None:
            self.warm(model)
        arrs = [np.asarray(im.convert("RGB"))[:, :, ::-1].copy() for im in imgs]   # BGR
        with self._lock:
            try:
                out = list(self._ocr.predict(arrs))
            except Exception as e:
                return [f"[ERROR: {e}]"] * len(imgs)
        return [self._lines(r) for r in out]

    def ocr(self, model: str, img: Image.Image, max_new: int = 0) -> str:
        return self.ocr_many(model, [img], max_new)[0]

# ── Cleanup ───────────────────────────────────────────────────────────────────

BOILERPLATE = re.compile(
    r"^\W*(digitized by|original from|generated (on|at|for)|public domain|"
    r"https?://(www\.)?hathitrust|http://www\.hathitrust|google-digitized|"
    r"university of michigan|university of california|uc southern regional)", re.I)


# Scanner footers, matched loosely because OCR mangles them ("JRBANA-CHAMPAIGN", "riginal fror").
# Only applied to the footer strip, where a claimant like "University of Illinois" cannot occur.
SCAN_FOOTER = re.compile(r"(?i)digiti[sz]ed|go+gle|original\s*fr|riginal f|niversity|nivers|urbana|"
                         r"champaign|hathi|generated|public domain|handle\.net|https?:|www\.|"
                         r"\.(com|edu|org|net|gov)\b|^\W*$")
URLISH = re.compile(r"(?i)https?:|www\.|\.(com|edu|org|net|gov)/")


def ocr_strip(ol: "Ollama", model: str, strip: Image.Image) -> str:
    """Read a running head or foot. These strips are very wide and mostly white,
    and LightOn sometimes returns nothing for them as they are, so: trim to the
    ink, pad toward a 4:1 shape, and if that is still empty read the left,
    middle and right thirds separately (number / title / number)."""
    import numpy as np
    g = np.asarray(strip.convert("L"), dtype=np.float32)
    lo, hi = np.percentile(g, 2), np.percentile(g, 98)
    ink = g < (lo + hi) / 2
    ys, xs = np.flatnonzero(ink.any(axis=1)), np.flatnonzero(ink.any(axis=0))
    if not len(ys):
        return ""
    m = 12
    box = (max(0, xs[0] - m), max(0, ys[0] - m), min(strip.size[0], xs[-1] + m), min(strip.size[1], ys[-1] + m))
    s = strip.crop(box)

    def padded(im: Image.Image) -> Image.Image:
        w, h = im.size
        H = max(h + 2 * m, w // 4)
        canvas = Image.new(im.mode, (w + 2 * m, H), "white")
        canvas.paste(im, (m, (H - h) // 2))
        return canvas

    def read(im: Image.Image) -> str:
        t = clean(ol.ocr(model, padded(im)))[0]
        t = "\n".join(l for l in t.split("\n") if not URLISH.search(l))
        return "" if t.startswith("[ERROR") else t.strip()

    t = read(s)
    if t:
        return t
    w = s.size[0]
    parts = [read(s.crop((int(w * a), 0, int(w * b), s.size[1]))) for a, b in ((0, .3), (.3, .7), (.7, 1))]
    return "  ".join(p.replace("\n", " ") for p in parts if p)


INLINE_LOOP = re.compile(r"(.{10,80}?)(?:\s*\1){4,}")


def clean(text: str) -> tuple[str, list[str]]:
    flags = []
    t = re.sub(r"^```[a-zA-Z]*\s*\n|\n```\s*$", "", text.strip())
    lines = [l for l in t.split("\n") if not BOILERPLATE.match(l.strip())]
    # Repetition loop. The catalog legitimately repeats lines (an author heading over
    # several entries, "BENZIGER BROTHERS, INC." seven times on one page), so only a
    # run is a loop: the same line 4+ times in a row, or a block of lines that keeps
    # repeating to the end of the output (what a model does when it runs away).
    def norm(l: str) -> str:
        return re.sub(r"\s+", " ", l.strip())
    keys = [norm(l) for l in lines]
    cut_at = None
    run = 1
    for idx in range(1, len(keys)):
        run = run + 1 if keys[idx] and keys[idx] == keys[idx - 1] else 1
        if run >= 4 and len(keys[idx]) >= 3:
            cut_at = idx - run + 2
            break
    if cut_at is None:
        n = len(keys)
        for per in range(1, 13):
            if n < 3 * per:
                break
            block = keys[n - per:]
            if sum(len(k) for k in block) < 40:
                continue
            reps = 1
            while n - (reps + 1) * per >= 0 and keys[n - (reps + 1) * per:n - reps * per] == block:
                reps += 1
            if reps >= 3:
                cut_at = n - (reps - 1) * per
                break
    if cut_at is not None:
        lines = lines[:cut_at]
        flags.append("loop_cut")
    # a loop inside one long line ("THE LIBRARY OF CONGRESS THE LIBRARY OF CONGRESS ...")
    for k, l in enumerate(lines):
        if len(l) > 200:
            m = INLINE_LOOP.search(l)
            if m:
                lines[k] = l[:m.start() + len(m.group(1))]
                lines = lines[:k + 1]
                if "loop_cut" not in flags:
                    flags.append("loop_cut")
                break
    t = "\n".join(lines).strip()
    if len(t.split()) < 5:
        flags.append("empty")
    return t, flags

# ── Printed page numbers ──────────────────────────────────────────────────────

ROMAN = re.compile(r"^(?=[ivxlc]+$)c{0,3}(xc|xl|l?x{0,3})(ix|iv|v?i{0,3})$")
NUM_LINE = re.compile(r"^\W*(\d{1,4})\W*$")
NUM_EDGE = re.compile(r"^\W*(\d{1,4})\s+\D{3,}|\D{3,}\s(\d{1,4})\W*$")
# Running heads name the catalog, the part or the period
HEAD_WORDS = re.compile(r"\b(CATALOG|COPYRIGHT|ENTRIES|RENEWALS?|REGISTRATIONS?|MUSIC|DRAMAS?|MAPS|"
                        r"ATLASES|PERIODICALS|BOOKS|MOTION|PICTURES|FILMSTRIPS|PRINTS|LABELS|"
                        r"ART|PART|JANUARY|JUNE|JULY|DECEMBER|INDEX)\b")


def roman_to_int(s: str) -> int:
    v = {"i": 1, "v": 5, "x": 10, "l": 50, "c": 100}
    total = 0
    for a, b in zip(s, s[1:] + " "):
        total += -v[a] if b != " " and v[b] > v[a] else v[a]
    return total


def split_parts(text: str) -> list[tuple[str, str]]:
    """[(part, body)] where part is 'header' or a column number."""
    bits = re.split(r"^--- (header|footer|column (\d+)) ---\s*$", text, flags=re.M)
    if len(bits) == 1:
        return [("1", text)]
    out = [("1", bits[0])] if bits[0].strip() else []
    for i in range(1, len(bits), 3):
        out.append((bits[i] if bits[i] in ("header", "footer") else bits[i + 1], bits[i + 2]))
    return out


def page_candidates(text: str) -> list[str]:
    """Page numbers printed at the top or bottom of a page (running head/foot)."""
    parts = split_parts(text)
    head = [b for p, b in parts if p == "header"]
    if head:
        # Even pages: "266  CATALOG OF COPYRIGHT ENTRIES  Jan.–June" (number at left).
        # Odd pages: "1952  BOOKS—RENEWALS  267" (year at left, number at right).
        # If both ends are numbers, the right one is the page.
        line = " ".join(l.strip().strip("#*|_ ") for l in head[0].split("\n") if l.strip())
        toks = line.split()
        if toks:
            def num(t: str) -> Optional[str]:
                t = t.strip(".,;:—–-()[]")
                if re.fullmatch(r"\d{1,4}", t):
                    return t.lstrip("0") or "0"
                if ROMAN.match(t.lower()) and len(t) <= 6:
                    return t.lower()
                return None
            left, right = num(toks[0]), num(toks[-1]) if len(toks) > 1 else None
            if right:
                return [right]
            if left:
                return [left]
    foot = [b for p, b in parts if p == "footer"]
    if foot:
        for l in foot[0].split("\n"):
            m = NUM_LINE.match(l.strip())
            if m:
                return [m.group(1).lstrip("0") or "0"]
            if ROMAN.match(l.strip().lower()) and len(l.strip()) <= 6:
                return [l.strip().lower()]
    edge = []
    for _, col in [(p, b) for p, b in parts if p not in ("header", "footer")]:
        lines = [l.strip().strip("#*|_ ").strip() for l in col.split("\n")]
        lines = [l for l in lines if l]
        edge += lines[:2] + lines[-2:]
    out = []
    for l in edge:
        if len(l.split()) > 9 or re.search(r"\d{1,2}[A-Z][a-z]{2}\d{2}|[A-Z]{1,3}\d{3,}", l):
            continue        # catalog entries (dates, registration numbers), not headers
        m = NUM_LINE.match(l)
        if m:
            out.append(m.group(1).lstrip("0") or "0")
            continue
        if ROMAN.match(l.lower()) and len(l) <= 6:
            out.append(l.lower())
            continue
        m = NUM_EDGE.match(l)
        if m and HEAD_WORDS.search(l):
            out.append((m.group(1) or m.group(2)).lstrip("0"))
    return out


def int_to_roman(n: int) -> str:
    out = ""
    for v, r in ((100, "c"), (90, "xc"), (50, "l"), (40, "xl"), (10, "x"), (9, "ix"),
                 (5, "v"), (4, "iv"), (1, "i")):
        while n >= v:
            out += r
            n -= v
    return out


def as_int(label: str) -> Optional[int]:
    if label.isdigit():
        return int(label)
    if label and ROMAN.match(label):
        return roman_to_int(label)
    return None


def reconcile(cands: list[list[str]], ia: list[str]) -> list[tuple[str, str]]:
    """Choose a printed page number for each page in a source.
    cands[i]: numbers read by OCR on page i; ia[i]: archive page-map label or "".
    Returns (label, how) where how is ia_map+ocr, ocr_seq, ia_map, inferred, ia_map_only,
    disagree or unknown."""
    n = len(cands)
    vals = [[as_int(c) for c in cs if as_int(c) is not None] for cs in cands]
    roman = [any(c and not c.isdigit() for c in cs) for cs in cands]

    def fmt(i: int, v: int) -> str:
        near = [roman[j] for j in range(max(0, i - 2), min(n, i + 3)) if cands[j]]
        return int_to_roman(v) if near and all(near) else str(v)

    def seq_ok(i: int, v: int) -> bool:
        for d in (1, 2):
            for j, sign in ((i - d, -1), (i + d, 1)):
                if 0 <= j < n and (v + sign * d) in vals[j]:
                    return True
        return False

    confirmed: list[Optional[int]] = [None] * n
    for i in range(n):
        for v in vals[i]:
            if seq_ok(i, v):
                confirmed[i] = v
                break
    out: list[tuple[str, str]] = []
    for i in range(n):
        iav = as_int(ia[i]) if i < len(ia) and ia[i] else None
        c = confirmed[i]
        if c is not None and iav is not None:
            out.append((fmt(i, c), "ia_map+ocr") if c == iav else (fmt(i, c), f"disagree(ia_map={iav})"))
            continue
        if c is not None:
            out.append((fmt(i, c), "ocr_seq"))
            continue
        # Infer from the nearest confirmed neighbours on both sides
        prev = next(((j, confirmed[j]) for j in range(i - 1, -1, -1) if confirmed[j] is not None), None)
        nxt = next(((j, confirmed[j]) for j in range(i + 1, n) if confirmed[j] is not None), None)
        guess = None
        if prev and nxt and prev[1] + (i - prev[0]) == nxt[1] - (nxt[0] - i):
            guess = prev[1] + (i - prev[0])
        elif prev and not nxt and i - prev[0] <= 2:
            guess = prev[1] + (i - prev[0])
        elif nxt and not prev and nxt[0] - i <= 2:
            guess = nxt[1] - (nxt[0] - i)
        if iav is not None and (guess is None or guess == iav):
            out.append((str(iav), "ia_map" if guess == iav else "ia_map_only"))
        elif iav is not None:
            out.append((str(iav), f"disagree(seq={guess})"))
        elif guess is not None and guess > 0:
            out.append((fmt(i, guess), "inferred"))
        else:
            raw = cands[i][0] if cands[i] else ""
            out.append((raw, "unconfirmed" if raw else "unknown"))
    return out

# ── Per-source outputs ────────────────────────────────────────────────────────

def ia_link(item: str, scan_ref: str) -> str:
    m = re.fullmatch(r"n(\d+)", scan_ref)
    return f"https://archive.org/details/{item}/page/n{int(m.group(1))}/mode/1up" if m else ""


def rebuild(src: Source, meta_by_key: dict) -> list[dict]:
    """Re-derive printed pages and write pages.jsonl and the stream file."""
    texts, cands, ia = [], [], []
    for p in src.pages:
        t = p.out.read_text(encoding="utf-8") if p.out.exists() else ""
        texts.append(t)
        cands.append(page_candidates(t) if t else [])
        lab = ""
        if src.ia_labels is not None:
            m = re.fullmatch(r"n(\d+)", p.scan_ref)
            if m and int(m.group(1)) < len(src.ia_labels):
                lab = src.ia_labels[int(m.group(1))]
        ia.append(lab)
    pages_n = reconcile(cands, ia)
    rows = []
    stream = [f"<!-- CCE source: {src.name}; {json.dumps(src.meta)} -->\n"]
    item = src.meta.get("ia_item", "")
    for p, t, (label, how), c in zip(src.pages, texts, pages_n, cands):
        info = meta_by_key.get(p.key, {})
        rec = {**{k: v for k, v in src.meta.items() if k != "path"}, "index": p.index,
               "scan": p.scan_ref, "printed_page": label, "page_source": how,
               "ocr_page_candidates": c, "columns": info.get("columns", ""),
               "flags": info.get("flags", []), "done": p.out.exists(),
               "link": ia_link(item, p.scan_ref) if item else f"{src.path.name}#page={p.index}"}
        rows.append(rec)
        if not t:
            rec["running_head"] = rec["foot"] = ""
            stream.append(f"[[CCE source={src.name} scan={p.scan_ref} page={label or '?'} "
                          f"status=not_transcribed]]\n")
            continue
        chunks = split_parts(t)
        rec["running_head"] = next((b.strip() for q, b in chunks if q == "header"), "")
        rec["foot"] = next((b.strip() for q, b in chunks if q == "footer"), "")
        for col, body in [(q, b) for q, b in chunks if q not in ("header", "footer")]:
            stream.append(f"[[CCE source={src.name} scan={p.scan_ref} page={label or '?'} "
                          f"page_source={how} col={col}]]\n{body.strip()}\n")
    src.dir.mkdir(parents=True, exist_ok=True)
    with open(src.dir / "pages.jsonl", "w", encoding="utf-8", newline="\n") as f:
        for r in rows:
            f.write(json.dumps(r) + "\n")
    (src.dir / f"{src.name}.md").write_text("\n".join(stream), encoding="utf-8", newline="\n")
    return rows

# ── Main ──────────────────────────────────────────────────────────────────────

def main() -> None:
    ap = argparse.ArgumentParser(description="Transcribe CCE pages with LightOnOCR, keeping page provenance",
                                 formatter_class=argparse.RawDescriptionHelpFormatter, epilog=__doc__)
    ap.add_argument("--input", required=True, help="cce_fetch output folder, any folder of PDFs, or one PDF")
    ap.add_argument("--output", help="Output folder (default: <input>_ocr)")
    ap.add_argument("--ia-dir", help="Folder with <item>_page_numbers.json (default: <input>\\ia)")
    ap.add_argument("--sources", nargs="*", help="Only sources whose name contains one of these words")
    ap.add_argument("--model", default=DEFAULT_MODEL)
    ap.add_argument("--max-side", type=int, help="longest image side sent to the model (default 2048; "
                    "1540 for LightOnOCR-3 1B, which was trained at that size)")
    ap.add_argument("--prompt", help='Text sent with each image (default: none for LightOn, '
                    '"Text Recognition:" for glm-ocr)')
    ap.add_argument("--columns", default="auto", help="auto (default), or 1, 2, 3 to force")
    ap.add_argument("--workers", type=int, default=2)
    ap.add_argument("--batch", type=int, default=15, help="images per GPU batch for hf: models (default 15, about three pages; lower it if you run out of GPU memory)")
    ap.add_argument("--limit", type=int, help="Stop after N pages")
    ap.add_argument("--pages-file", help="only the pages listed (redo_pages.csv from cce_compare.py)")
    ap.add_argument("--force", action="store_true", help="re-transcribe pages already done (with --pages-file)")
    ap.add_argument("--dpi", type=int, default=300, help="PDF render DPI (default 300)")
    ap.add_argument("--redo-flagged", action="store_true")
    ap.add_argument("--rebuild", action="store_true", help="Only re-derive page numbers and streams")
    ap.add_argument("--no-preprocess", action="store_true")
    ap.add_argument("--ollama-api", default="http://localhost:11434")
    args = ap.parse_args()

    inp = Path(args.input)
    if not inp.exists():
        sys.exit(f"ERROR: '{inp}' not found.")
    mname = "PP-OCRv5-" + (args.model.split(":")[1] if ":" in args.model else "server") \
        if args.model.split(":")[0].lower() == "paddle" else args.model.split("/")[-1]
    tag = "" if args.model == DEFAULT_MODEL else "_" + re.sub(r"[^A-Za-z0-9]+", "-", mname).strip("-")
    out_root = Path(args.output) if args.output else inp.parent / f"{inp.stem if inp.is_file() else inp.name}_ocr{tag}"
    try:
        sources = discover(inp, out_root, args.dpi, Path(args.ia_dir) if args.ia_dir else None)
    except ImportError:
        sys.exit("ERROR: PDF support needs pypdfium2:  python -m pip install pypdfium2")
    if args.sources:
        sources = [s for s in sources if any(w.lower() in s.name.lower() for w in args.sources)]
    if not sources:
        sys.exit("ERROR: no page-image folders or PDFs found.")
    out_root.mkdir(parents=True, exist_ok=True)
    log_path = out_root / "transcription_log.jsonl"

    # Latest log record per page: columns used, flags
    meta_by_key: dict[str, dict] = {}
    if log_path.exists():
        for line in log_path.read_text(encoding="utf-8").splitlines():
            try:
                rec = json.loads(line)
                meta_by_key[rec["page"]] = rec
            except (json.JSONDecodeError, KeyError):
                continue

    all_pages = [p for s in sources for p in s.pages]
    flagged = {k for k, r in meta_by_key.items() if set(r.get("flags", [])) & {"empty", "loop_cut", "failed", "head_unread"}}
    if args.pages_file:
        # lines "source,index" (redo_pages.csv from cce_compare.py)
        want = set()
        for line in Path(args.pages_file).read_text(encoding="utf-8-sig").splitlines():
            parts = [x.strip() for x in line.split(",")]
            if len(parts) >= 2 and parts[1].isdigit():
                want.add((parts[0], int(parts[1])))
        all_pages = [p for p in all_pages if (p.source.name, p.index) in want]
        print(f"Pages file    : {len(want)} listed, {len(all_pages)} found")
    todo = [p for p in all_pages if not p.out.exists() or args.force
            or (args.redo_flagged and p.key in flagged)]
    if args.limit:
        todo = todo[:args.limit]
    print(f"\nSources       : {len(sources)}")
    print(f"Pages found   : {len(all_pages)}")
    print(f"To transcribe : {0 if args.rebuild else len(todo)}")
    print(f"Output        : {out_root.resolve()}")

    if todo and not args.rebuild:
        if args.model.startswith("hf:"):
            ol = HFModel(args.model[3:], args.batch)
        elif args.model.split(":")[0].lower() == "paddle":
            ol = PaddleModel(args.model.split(":")[1] if ":" in args.model else "server")
        else:
            ol = Ollama(args.ollama_api)
        local = isinstance(ol, (HFModel, PaddleModel))
        if args.prompt is not None:
            ol.prompt = args.prompt
        elif not local:
            ol.prompt = "Text Recognition:" if "glm" in args.model.lower() else ""
        top = args.max_side or (1540 if re.search(r"lightonocr.*[:\-_]1b\b", args.model.lower()) else DIMS[0])
        ol.dims = [top] + [d for d in DIMS if d < top]
        try:
            if not local and not ol.has(args.model):
                sys.exit(f"ERROR: model '{args.model}' isn't in Ollama:  ollama pull {args.model}")
        except Exception as e:
            sys.exit(f"ERROR: can't reach Ollama at {args.ollama_api} ({e}). Is it running?")
        print("\nLoading model ...", flush=True)
        ol.warm(args.model)
        print("  test read ...", flush=True)
        test = Image.new("RGB", (600, 120), "white")
        from PIL import ImageDraw
        ImageDraw.Draw(test).text((10, 40), "R89105, 18Jan52. Test 123", fill="black")
        probe = ol.ocr(args.model, test, 64) if local else ol.ocr(args.model, test)
        print(f"  test read gave: {probe[:60]!r}", flush=True)
        if probe.startswith("[ERROR") and re.search(r"(?i)not supported|mmproj|vision", probe):
            sys.exit(f"ERROR: this model can't take images here: {probe}\n"
                     "For MinerU2.5 use the Hugging Face build: --model hf:opendatalab/MinerU2.5-Pro-2605-1.2B")

        def work(page: Page) -> dict:
            t0 = time.time()
            try:
                img = page.loader()
                img = img.convert("RGB") if args.no_preprocess else preprocess(img)
            except Exception as e:
                return {"page": page, "text": f"[ERROR loading page: {e}]", "flags": ["failed"],
                        "cols": [], "seconds": time.time() - t0}
            if args.columns == "auto":
                cols = find_columns(img)
            else:
                n = max(1, int(args.columns))
                W = img.size[0]
                cols = [(int(W * k / n), int(W * (k + 1) / n)) for k in range(n)]
            cut = find_head_cut(img, cols)
            foot = find_foot_cut(img, cols) if len(cols) > 1 else 0
            bottom = foot or img.size[1]
            W = img.size[0]
            lx, rx = max(0, cols[0][0] - int(0.015 * W)), min(W, cols[-1][1] + int(0.015 * W))
            # head and foot strips are read alongside the columns, so that with a batching
            # model (hf:) they go into the same GPU batch instead of waiting for one of their own
            strips: dict = {}
            def read_strip(name, box):
                strips[name] = ocr_strip(ol, args.model, img.crop(box))
            threads = []
            if cut:
                threads.append(threading.Thread(target=read_strip, args=("head", (lx, 0, rx, cut))))
            if foot:
                threads.append(threading.Thread(target=read_strip, args=("foot", (lx, foot, rx, img.size[1]))))
            for th in threads:
                th.start()
            crops = [img if (a, b) == (0, img.size[0]) and not cut and not foot else
                     img.crop((a, cut, b, bottom)) for a, b in cols]
            raws = ol.ocr_many(args.model, crops) if hasattr(ol, "ocr_many") else \
                [ol.ocr(args.model, c) for c in crops]
            for th in threads:
                th.join()
            parts, flags = [], []
            if cut:
                head = strips.get("head", "")
                if not head:
                    flags.append("head_unread")
                parts.append("--- header ---\n" + head)
            for k, raw in enumerate(raws, 1):
                if raw.startswith("[ERROR"):
                    text, f = raw, ["failed"]
                else:
                    text, f = clean(raw)
                flags += [x for x in f if x not in flags]
                parts.append(text if len(cols) == 1 else COL_MARK.format(n=k) + "\n" + text)
            if foot:
                ft = "\n".join(l for l in strips.get("foot", "").split("\n") if not SCAN_FOOTER.search(l))
                parts.append("--- footer ---\n" + ft.strip())
            if page.textlayer:
                try:
                    tl = page.textlayer()
                    if tl.strip():
                        page.out.parent.mkdir(parents=True, exist_ok=True)
                        page.out.with_suffix(".textlayer.txt").write_text(tl, encoding="utf-8")
                except Exception:
                    pass
            if len(cols) > 1 and "empty" in flags:
                # one empty column (e.g. a short last page) is fine; all empty is not
                if any(len(p.split()) > 8 for p in parts):
                    flags.remove("empty")
            return {"page": page, "text": "\n\n".join(parts), "flags": flags,
                    "cols": [list(c) for c in cols], "head_cut": cut, "foot_cut": foot,
                    "seconds": time.time() - t0}

        done = 0
        started = time.time()
        pool = ThreadPoolExecutor(max_workers=max(1, args.workers))
        futures = [pool.submit(work, p) for p in todo]
        with open(log_path, "a", encoding="utf-8", newline="\n") as log_fh:
            try:
                for fut in as_completed(futures):
                    r = fut.result()
                    pg: Page = r["page"]
                    pg.out.parent.mkdir(parents=True, exist_ok=True)
                    pg.out.write_text(r["text"] + "\n", encoding="utf-8", newline="\n")
                    rec = {"ts": datetime.now().isoformat(timespec="seconds"), "page": pg.key,
                           "scan": pg.scan_ref, "model": args.model, "columns": r["cols"], "head_cut": r.get("head_cut", 0), "foot_cut": r.get("foot_cut", 0),
                           "flags": r["flags"], "seconds": round(r["seconds"], 1)}
                    meta_by_key[pg.key] = rec
                    log_fh.write(json.dumps(rec) + "\n")
                    log_fh.flush()
                    done += 1
                    rate = done / max(time.time() - started, 0.1)
                    eta = datetime.now() + timedelta(seconds=(len(todo) - done) / rate)
                    print(f"[{done:5d}/{len(todo)}  ETA {eta:%H:%M}]  {pg.source.name[:40]:<40} "
                          f"{pg.scan_ref:<8} cols={len(r['cols'])}  {r['seconds']:5.1f}s  "
                          f"[{','.join(r['flags']) or 'ok'}]", flush=True)
            except KeyboardInterrupt:
                print("\nInterrupted. Finishing pages in flight; re-run to continue.")
                pool.shutdown(wait=True, cancel_futures=True)
        pool.shutdown(wait=True)
        ol.unload(args.model)

    # ── Page numbers, streams, summary ──
    summary = []
    for s in sources:
        if any(p.out.exists() for p in s.pages):
            summary += rebuild(s, meta_by_key)
    if summary:
        cols = ["source", "year", "half", "cls", "index", "scan", "printed_page", "page_source",
                "columns", "flags", "done", "link"]
        with open(out_root / "pages_summary.csv", "w", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore")
            w.writeheader()
            for r in summary:
                w.writerow({**r, "columns": len(r["columns"]) if r["columns"] else "",
                            "flags": ",".join(r["flags"])})
        hows: dict[str, int] = {}
        for r in summary:
            if r["done"]:
                k = r["page_source"].split("(")[0]
                hows[k] = hows.get(k, 0) + 1
        print("\nPrinted page numbers: " + ", ".join(f"{k} {v}" for k, v in sorted(hows.items())))
        bad = [r for r in summary if r["done"] and r["page_source"].split("(")[0] in
               ("disagree", "unknown", "unconfirmed")]
        if bad:
            print(f"Check {len(bad)} page(s) marked disagree/unknown/unconfirmed in pages_summary.csv")
    print(f"Output: {out_root.resolve()}")


if __name__ == "__main__":
    main()
