#!/usr/bin/env python3
"""
cce_vision_parse.py - read the still-incomplete renewals straight from the page
images with a local vision model (Qwen3-VL in Ollama), one page column at a time.

    # 1. check a model on 40 columns whose renewals are already known
    python cce_vision_parse.py --bench cce_vision_bench.jsonl --input F:\\Downloads\\cce_renewals --model qwen3-vl:8b-instruct

    # 2. run the tasks, worst pages first; stop and restart any time
    python cce_vision_parse.py --tasks cce_vision_tasks.jsonl --input F:\\Downloads\\cce_renewals --model qwen3-vl:8b-instruct

Put this file next to cce_transcribe.py (it borrows its page loading and column
finding). Answers go to cce_vision_results.jsonl, one line per renewal; send that back.
Needs: Ollama 0.12.7 or later, `ollama pull qwen3-vl:8b-instruct`, pip install requests.
"""
import argparse, base64, collections, io, json, re, sys, time, threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
import requests

sys.path.insert(0, str(Path(__file__).resolve().parent))
import cce_transcribe as ct        # noqa: E402

RULES = """This image is one column of a page from the U.S. Catalog of Copyright Entries, renewal section (1947-1977). Read it carefully.

Layouts:
- to ~1953:  TITLE; credits. © 21Oct19, E162490. R9686, 12Feb47, Claimant Name (A)
- ~1953 on:  TITLE; credits. © 26Sep49; EU180037. Claimant Name (A); 1Nov76; R645089.
- 1973 on, each entry is also headed by its own number on a line ("R645089.").
- The © date and registration number (EU180037, EP12345, EF1234, B240870, A559135, D62530, L11124, M3367, F42699, K223099, J20742, or "Label 32038") are the ORIGINAL registration. The date beside the R number is the RENEWAL date. Dates are dayMonYY.
- Claimant codes: A author, W widow(er), C child, E executor, NK next of kin, PWH proprietor of work made for hire, PCW proprietor of composite work, PPW proprietor of posthumous work, P proprietor.
- Periodicals and series: a heading gives the title and owner ("HOUSE AND GARDEN. © The Conde Nast Publications, Inc. (PCW)"); each issue line below it is one renewal ("3, Mar49. © 21Feb49; B179623. 26Feb76; R627088."), and the heading's owner is its claimant. The heading may be above the top of this column.
- Ranges: "R245888-245893" are six renewals, paired in order with the © dates and registration numbers listed before them.

You will get a list of renewal numbers. For each one, find the entry or issue line whose renewal number it is, and give exactly what is printed for that one renewal (not a neighbour). If a renewal number isn't in this column, set found to "no" and leave the fields empty. "have" gives values already known for that renewal. Don't guess: leave a field "" if you can't read it."""

ITEM = {"type": "object", "properties": {
    "id": {"type": "string"}, "title": {"type": "string"}, "heading": {"type": "string"},
    "statement": {"type": "string"}, "copyright_date": {"type": "string"}, "reg": {"type": "string"},
    "renewal_date": {"type": "string"},
    "claimants": {"type": "array", "items": {"type": "object", "properties": {
        "name": {"type": "string"}, "code": {"type": "string"}, "of": {"type": "string"}},
        "required": ["name", "code", "of"]}},
    "found": {"type": "string", "enum": ["yes", "partial", "no"]}, "note": {"type": "string"}},
    "required": ["id", "title", "heading", "statement", "copyright_date", "reg", "renewal_date", "claimants", "found", "note"]}
SCHEMA = {"type": "object", "properties": {"results": {"type": "array", "items": ITEM}}, "required": ["results"]}
MON = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()


def norm_date(d):
    d = re.sub(r"[\s.]", "", d or "")
    d = re.sub(r"^(\d{1,2})0ct(\d\d)$", r"\1Oct\2", d)
    m = re.fullmatch(r"0?(\d{1,2})([A-Za-z]{3})(\d{2})", d)
    return f"{int(m.group(1))}{m.group(2).title()}{m.group(3)}" if m and m.group(2).title() in MON else ""


def norm_reg(x):
    x = (x or "").strip()
    if x.lower().startswith("label"):
        n = re.sub(r"\D", "", x)
        return f"Label {n}" if n else ""
    x = re.sub(r"[\s\-]", "", x.upper())
    m = re.fullmatch(r"([A-Z]{1,4})0*(\d{1,7})", x)
    return f"{m.group(1)}{int(m.group(2))}" if m else ""


class Pages:
    """Finds a page image by source name and scan reference ("n0412", "pdf p6")."""
    def __init__(self, inp, dpi):
        self.by = {}
        for s in ct.discover(Path(inp), Path(inp) / "_vision_tmp", dpi, None):
            for p in s.pages:
                self.by[(s.name, p.scan_ref)] = p
        self.lock = threading.Lock()
        self.cache = {}

    def column(self, source, scan, col, max_h):
        key = (source, scan)
        with self.lock:
            if key not in self.cache:
                p = self.by.get(key)
                if p is None:
                    return None
                img = p.loader().convert("RGB")
                self.cache = {key: (img, ct.find_columns(img))}      # keep one page
            img, cols = self.cache[key]
        try:
            k = int(col) - 1
        except ValueError:
            k = -1
        crop = img.crop((cols[k][0], 0, cols[k][1], img.size[1])) if 0 <= k < len(cols) and len(cols) > 1 else img
        if crop.size[1] > max_h:
            f = max_h / crop.size[1]
            crop = crop.resize((max(1, int(crop.size[0] * f)), max_h))
        buf = io.BytesIO()
        crop.save(buf, "PNG")
        return base64.b64encode(buf.getvalue()).decode()


def ask(api, model, task, img_b64, num_ctx):
    lines = [f"Class: {task['class']}   Catalog year: {task['catalog_year']}", "Renewal numbers to find:"]
    for t in task["targets"]:
        lines.append(f"- {t['id']}" + (f"   have: {json.dumps(t['have'])}" if t.get("have") else ""))
    body = {"model": model, "stream": False, "format": SCHEMA, "think": False,
            "options": {"temperature": 0, "num_ctx": num_ctx},
            "messages": [{"role": "system", "content": RULES},
                         {"role": "user", "content": "\n".join(lines), "images": [img_b64]}]}
    err = ""
    for attempt in range(3):
        try:
            r = requests.post(api + "/api/chat", json=body, timeout=900)
            if r.status_code == 400 and "think" in r.text and "think" in body:
                body.pop("think")
                continue
            r.raise_for_status()
            txt = re.sub(r"(?s)^.*?</think>", "", r.json()["message"]["content"]).strip()
            return json.loads(txt).get("results", [])
        except (requests.RequestException, json.JSONDecodeError, KeyError) as e:
            err = str(e)
            time.sleep(3 + 3 * attempt)
    return [{"id": t["id"], "error": err} for t in task["targets"]]


def clean(a, cat_year):
    a["copyright_date"] = norm_date(a.get("copyright_date"))
    a["renewal_date"] = norm_date(a.get("renewal_date"))
    a["reg"] = norm_reg(a.get("reg"))
    if a["reg"].startswith("R") and not a["reg"].startswith("RE"):
        a["reg"] = ""
    rid = a.get("id", "")
    dg = re.sub(r"\D", "", a["reg"])
    if dg and rid[1:].isdigit() and abs(int(dg) - int(rid[1:])) < 50:
        a["reg"] = ""                        # a misread renewal number
    if a["renewal_date"] and abs(1900 + int(a["renewal_date"][-2:]) - cat_year) > 1:
        a["renewal_date"] = ""
    if a["copyright_date"] and (a["copyright_date"] == a["renewal_date"]
                                or not 26 <= cat_year - (1900 + int(a["copyright_date"][-2:])) <= 30):
        a["copyright_date"] = ""
    a["claimants"] = [c for c in a.get("claimants", []) if c.get("name")]
    return a


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--tasks")
    g.add_argument("--bench")
    ap.add_argument("--input", required=True, help="the folder cce_transcribe.py reads (page images and PDFs)")
    ap.add_argument("--model", default="qwen3-vl:8b-instruct")
    ap.add_argument("--out", default="cce_vision_results.jsonl")
    ap.add_argument("--api", default="http://localhost:11434")
    ap.add_argument("--workers", type=int, default=2)
    ap.add_argument("--dpi", type=int, default=300)
    ap.add_argument("--max-height", type=int, default=2400, help="column image height sent to the model")
    ap.add_argument("--num-ctx", type=int, default=16384)
    ap.add_argument("--limit", type=int, help="stop after N columns")
    args = ap.parse_args()

    try:
        requests.get(args.api + "/api/tags", timeout=10).raise_for_status()
    except Exception as e:
        sys.exit(f"ERROR: Ollama isn't answering at {args.api} ({e}). Start it with: ollama serve")
    src = Path(args.tasks or args.bench)
    tasks = [json.loads(l) for l in src.open(encoding="utf-8") if l.strip()]
    out = Path(args.out if args.tasks else src.with_name(src.stem + "_" + re.sub(r"\W+", "-", args.model) + ".jsonl"))
    done = set()
    if out.exists():
        for l in out.open(encoding="utf-8"):
            try:
                d = json.loads(l)
                if "error" not in d:
                    done.add(d["id"])
            except Exception:
                pass
    todo = [t for t in tasks if any(x["id"] not in done for x in t["targets"])][: args.limit]
    print(f"Finding pages under {args.input} ...", flush=True)
    pages = Pages(args.input, args.dpi)
    n_rows = sum(len(t["targets"]) for t in todo)
    print(f"{len(tasks):,} columns, {len(todo):,} to do ({n_rows:,} renewals) -> {out}", flush=True)
    lock = threading.Lock()
    t0 = time.time()
    k = 0

    def work(task):
        img = pages.column(task["source"], task["scan"], task["col"], args.max_height)
        if img is None:
            return task, [{"id": t["id"], "error": "page not found under --input"} for t in task["targets"]]
        return task, ask(args.api, args.model, task, img, args.num_ctx)

    # one column at a time per page keeps the page cache useful; tasks are already grouped by page
    with out.open("a", encoding="utf-8") as fo, ThreadPoolExecutor(args.workers) as pool:
        futs = [pool.submit(work, t) for t in todo]
        for f in as_completed(futs):
            task, res = f.result()
            want = {t["id"] for t in task["targets"]}
            got = {}
            for a in res:
                if a.get("id") in want and (a.get("id") not in got or a.get("found") == "yes"):
                    got[a["id"]] = a
            with lock:
                for rid in want:
                    a = got.get(rid, {"id": rid, "found": "no", "note": "not returned"})
                    if "error" not in a:
                        a = clean(a, int(task["catalog_year"]))
                    a.update(id=rid, source=task["source"], scan=task["scan"], col=task["col"], via="vision")
                    fo.write(json.dumps(a, ensure_ascii=False) + "\n")
                fo.flush()
                k += 1
                if k % 10 == 0 or k == len(todo):
                    rate = (time.time() - t0) / k
                    print(f"  {k:,}/{len(todo):,} columns  {rate:.0f}s each  ~{(len(todo) - k) * rate / 3600:.1f} h left", flush=True)

    if args.bench:
        got = {}
        for l in out.open(encoding="utf-8"):
            d = json.loads(l)
            got[d["id"]] = d
        score = collections.Counter()
        miss = []
        for t in tasks:
            for rid, x in t["expected"].items():
                a = got.get(rid)
                if not a:
                    continue
                codes = sorted({re.sub(r"'?s$", "", p.split(" of ")[0].strip()) for c in a.get("claimants", [])
                                for p in re.split(r"\s*&\s*", c.get("code", "")) if p.strip()})
                for f, v, e in (("renewal_date", a.get("renewal_date", ""), x["renewal_date"]),
                                ("copyright_date", a.get("copyright_date", ""), x["copyright_date"]),
                                ("reg", a.get("reg", "").replace("EP", "EF"), norm_reg(x["reg"]).replace("EP", "EF")),
                                ("claimant codes", codes, x["codes"])):
                    res = "right" if v == e else ("wrong" if v else "blank")
                    score[(f, res)] += 1
                    if res == "wrong" and len(miss) < 15:
                        miss.append((rid, f, v, e))
        n = sum(score[("reg", r)] for r in ("right", "wrong", "blank"))
        print(f"\nAgainst the known values ({n} renewals; impossible dates blanked):")
        print(f"  {'field':15} {'right':>6} {'wrong':>6} {'blank':>6}")
        for f in ("renewal_date", "copyright_date", "reg", "claimant codes"):
            print(f"  {f:15} {score[(f, 'right')]:6} {score[(f, 'wrong')]:6} {score[(f, 'blank')]:6}")
        print("Some differences (id, field, model, known):")
        for m in miss:
            print("  ", m)


if __name__ == "__main__":
    main()
