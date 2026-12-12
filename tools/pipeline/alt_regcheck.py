"""After alt_parse: where a registration number taken from another reading isn't
among the entry's resolved registration numbers, use the resolved number that
differs by at most two digits, or drop it (the row becomes partial)."""
import sys, pickle, collections
sys.path.insert(0, "/home/claude/r4")
import parse_entries as P
b = pickle.load(open("/tmp/best.pkl", "rb"))
st = collections.Counter()
def close(a, c):
    if a[:1] != c[:1]:
        return 99
    da, dc = "".join(x for x in a if x.isdigit()), "".join(x for x in c if x.isdigit())
    if len(da) != len(dc):
        return 99
    return sum(x != y for x, y in zip(da, dc))
for k, r in b.items():
    if not any("another OCR reading" in n for n in r.get("notes", [])) or not r.get("reg"):
        continue
    regs = [P.reg_key(x) for x in r["e"].get("reg_numbers", "").split(";") if x]
    _, tg = P.text_numbers(r["e"].get("text", ""))
    rk = P.reg_key(r["reg"])
    if not regs or rk in regs or rk in tg:
        st["kept"] += 1; continue
    best_c = min(regs, key=lambda c: close(rk, c))
    if close(rk, best_c) <= 2:
        r["reg"] = best_c; st["corrected to resolved"] += 1
        r["notes"].append(f"registration number from the other reading ({rk}) corrected to the OCR's {best_c}")
    else:
        r["reg"] = ""; st["dropped"] += 1
        if r["parse"] == "full":
            r["parse"] = "partial"
        r["notes"].append(f"registration number {rk} from the other reading not used (not printed with this entry)")
print(dict(st))
pickle.dump(b, open("/tmp/best.pkl", "wb"))
