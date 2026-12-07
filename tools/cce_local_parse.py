#!/usr/bin/env python3
"""
cce_local_parse.py - fill in the fields the rule parser couldn't, using a local
model in Ollama. One JSON answer per renewal; resumable; nothing leaves your machine.

    # 1. check a model on 150 renewals whose fields are already known
    python cce_local_parse.py --bench cce_parse_bench.jsonl --model qwen3:14b

    # 2. run the real tasks (23,377 renewals); stop and restart any time
    python cce_local_parse.py --tasks cce_parse_tasks.jsonl --model qwen3:14b --out cce_parse_results.jsonl

Send cce_parse_results.jsonl back; it is merged on the other side, with the
model's values used only where the rule parser left a field empty.

Needs: Ollama running (ollama serve), the model pulled (ollama pull qwen3:14b),
and Python with `requests` (pip install requests). For speed, start Ollama with
OLLAMA_NUM_PARALLEL=4 and run with --workers 4.
"""
import argparse, collections, json, re, sys, time, threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
import requests

RULES = """You extract fields from one renewal in the U.S. Catalog of Copyright Entries (renewal sections, 1947-1977). The text is OCR, so expect misread characters.

Layouts:
- to ~1953:  TITLE; credits. © 21Oct19, E162490. R9686, 12Feb47, Claimant Name (A)
- ~1953 on:  TITLE; credits. © 26Sep49; EU180037. Claimant Name (A); 1Nov76; R645089.
- 1973 on, each entry is also headed by its own number on a line ("R645089.").
- © may be OCR'd as O, C, @, ○, &. Dates are dayMonYY ("10ct48" means 1Oct48; "l" or "I" in a number is 1).
- The © date and registration number (EU180037, EP12345, EF1234, B240870, A559135, D62530, L11124, F42699, K223099, or "Label 32038") are the ORIGINAL registration. The date next to the R number is the RENEWAL date.
- Claimant codes in parentheses: A author, W widow(er), C child, E executor, NK next of kin, PWH proprietor of work made for hire, PCW proprietor of composite work, PPW proprietor of posthumous work, P proprietor. Sometimes "(C of John Smith)".
- Periodicals: a heading gives the title and owner ("HOUSE AND GARDEN. © The Conde Nast Publications, Inc. (PCW)"), then one line per issue: "3, Mar49. © 21Feb49; B179623. 26Feb76; R627088." The issue line is the unit; the heading's owner is the claimant.
- Series (film, drama) work the same way: a heading, then numbered items.
- Ranges: "R245888-245893" are six renewals; pair them in order with the list of © dates and registration numbers before them.
- Capitalised author or firm headings ("CAVACCHIOLI, ENRICO.") apply to the titles under them.
- The renewal number in the text may be misread (B645089, E609470, R6450B9 for R645089). Use the unit whose number is closest to the one asked for.

Use only what is printed. If a field isn't there, give "". "second_reading" is another OCR of the same page and is often more complete; "text_before"/"text_after" are the neighbouring text, which may hold the start of an entry split by a column or page break. "already_parsed" holds values already known: keep them unless the text clearly shows they are wrong."""

SCHEMA = {
    "type": "object",
    "properties": {
        "title": {"type": "string"},
        "heading": {"type": "string"},
        "statement": {"type": "string"},
        "copyright_date": {"type": "string"},
        "reg": {"type": "string"},
        "renewal_date": {"type": "string"},
        "claimants": {"type": "array", "items": {"type": "object", "properties": {
            "name": {"type": "string"}, "code": {"type": "string"}, "of": {"type": "string"}},
            "required": ["name", "code", "of"]}},
        "found": {"type": "string", "enum": ["yes", "partial", "no"]},
        "note": {"type": "string"},
    },
    "required": ["title", "heading", "statement", "copyright_date", "reg", "renewal_date", "claimants", "found", "note"],
}

MON = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()


def prompt_for(t):
    parts = [f"Renewal number to extract: {t['id']}", f"Class: {t['class']}   Catalog year: {t['catalog_year']}"]
    for k in ("text_before", "entry_text", "text_after", "second_reading"):
        if t.get(k):
            parts.append(f"--- {k} ---\n{t[k]}")
    if t.get("already_parsed"):
        parts.append("--- already_parsed ---\n" + json.dumps(t["already_parsed"], ensure_ascii=False))
    parts.append("Return the fields for this one renewal as JSON.")
    return "\n\n".join(parts)


def norm_date(d):
    d = re.sub(r"[\s.]", "", d or "")
    d = re.sub(r"^(\d{1,2})0ct(\d\d)$", r"\1Oct\2", d)       # OCR "80ct51" = 8Oct51
    m = re.fullmatch(r"0?(\d{1,2})([A-Za-z]{3})(\d{2})", d)
    if not m or m.group(2).title() not in MON:
        return ""
    return f"{int(m.group(1))}{m.group(2).title()}{m.group(3)}"


def norm_reg(x):
    x = (x or "").strip()
    if x.lower().startswith("label"):
        n = re.sub(r"\D", "", x)
        return f"Label {n}" if n else ""
    x = re.sub(r"[\s\-]", "", x.upper())
    m = re.fullmatch(r"([A-Z]{1,4})0*(\d{1,7})", x)
    return f"{m.group(1)}{int(m.group(2))}" if m else ""


def clean(ans):
    ans["copyright_date"] = norm_date(ans.get("copyright_date"))
    ans["renewal_date"] = norm_date(ans.get("renewal_date"))
    ans["reg"] = norm_reg(ans.get("reg"))
    if ans["reg"].startswith("R") and not ans["reg"].startswith("RE"):
        ans["reg"] = ""                    # a renewal number, not a registration
    if ans["copyright_date"] and ans["copyright_date"] == ans["renewal_date"]:
        ans["copyright_date"] = ""
    ans["claimants"] = [c for c in ans.get("claimants", []) if c.get("name")]
    return ans


def ask(api, model, t, num_ctx, think):
    body = {"model": model, "stream": False, "format": SCHEMA,
            "options": {"temperature": 0, "num_ctx": num_ctx},
            "messages": [{"role": "system", "content": RULES}, {"role": "user", "content": prompt_for(t)}]}
    if not think:
        body["think"] = False
    for attempt in range(3):
        try:
            r = requests.post(api + "/api/chat", json=body, timeout=600)
            if r.status_code == 400 and "think" in r.text and "think" in body:
                body.pop("think")          # model without a thinking switch
                continue
            r.raise_for_status()
            txt = r.json()["message"]["content"]
            txt = re.sub(r"(?s)^.*?</think>", "", txt).strip()
            return clean(json.loads(txt))
        except (requests.RequestException, json.JSONDecodeError, KeyError) as e:
            err = str(e)
            time.sleep(2 + attempt * 3)
    return {"error": err}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--tasks", help="cce_parse_tasks.jsonl")
    g.add_argument("--bench", help="cce_parse_bench.jsonl (tasks with known answers)")
    ap.add_argument("--model", default="qwen3:14b")
    ap.add_argument("--out", default="cce_parse_results.jsonl")
    ap.add_argument("--api", default="http://localhost:11434")
    ap.add_argument("--workers", type=int, default=2, help="requests in flight (match OLLAMA_NUM_PARALLEL)")
    ap.add_argument("--num-ctx", type=int, default=8192)
    ap.add_argument("--think", action="store_true", help="let a reasoning model think first (slower)")
    ap.add_argument("--limit", type=int)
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
    todo = [t for t in tasks if t["id"] not in done][: args.limit]
    print(f"{len(tasks):,} tasks, {len(done):,} already done, {len(todo):,} to do -> {out}", flush=True)
    lock = threading.Lock()
    t0 = time.time()
    n = 0
    with out.open("a", encoding="utf-8") as fo, ThreadPoolExecutor(args.workers) as pool:
        futs = {pool.submit(ask, args.api, args.model, t, args.num_ctx, args.think): t for t in todo}
        for f in as_completed(futs):
            t = futs[f]
            ans = f.result()
            ans["id"] = t["id"]
            with lock:
                fo.write(json.dumps(ans, ensure_ascii=False) + "\n")
                fo.flush()
                n += 1
                if n % 25 == 0 or n == len(todo):
                    rate = (time.time() - t0) / n
                    print(f"  {n:,}/{len(todo):,}  {rate:.1f}s each  ~{(len(todo) - n) * rate / 3600:.1f} h left", flush=True)

    if args.bench:
        got = {}
        for l in out.open(encoding="utf-8"):
            d = json.loads(l)
            got[d["id"]] = d
        def codes(cl):
            out = []
            for c in cl:
                for p in re.split(r"\s*&\s*", c.get("code", "")):
                    p = re.sub(r"'?s$", "", p.split(" of ")[0].strip()) if p.strip() != "NK" else "NK"
                    if p:
                        out.append(p)
            return sorted(set(out))
        def fits(t, a):
            cat = int(t["catalog_year"])
            rd, cd = a.get("renewal_date", ""), a.get("copyright_date", "")
            if rd and abs(1900 + int(rd[-2:]) - cat) > 1:
                a["renewal_date"] = ""
            if cd and not 26 <= cat - (1900 + int(cd[-2:])) <= 30:
                a["copyright_date"] = ""
            return a
        score = collections.Counter()
        miss = []
        scored = [t for t in tasks if t["id"] in got]
        for t in scored:
            a, x = fits(t, dict(got[t["id"]])), t["expected"]
            pairs = {"renewal_date": (a.get("renewal_date", ""), x["renewal_date"]),
                     "copyright_date": (a.get("copyright_date", ""), x["copyright_date"]),
                     "reg": (a.get("reg", "").replace("EP", "EF"), norm_reg(x["reg"]).replace("EP", "EF")),
                     "claimant codes": (codes(a.get("claimants", [])), sorted(set(x["claimant_codes"])))}
            for k, (v, e) in pairs.items():
                res = "right" if v == e else ("wrong" if v else "blank")
                score[(k, res)] += 1
                if res == "wrong" and len(miss) < 15:
                    miss.append((t["id"], k, v, e))
        print(f"\nAgainst the known values ({len(scored)} renewals; dates outside the 28-year pattern are blanked, as in the merge):")
        print(f"  {'field':15} {'right':>6} {'wrong':>6} {'blank':>6}")
        for k in ("renewal_date", "copyright_date", "reg", "claimant codes"):
            print(f"  {k:15} {score[(k, 'right')]:6} {score[(k, 'wrong')]:6} {score[(k, 'blank')]:6}")
        print("A blank costs little (the field stays empty); a wrong value is what matters.")
        print("Some differences (id, field, model, known):")
        for m in miss:
            print("  ", m)


if __name__ == "__main__":
    main()
