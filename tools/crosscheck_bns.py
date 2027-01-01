"""Compare the schedule-derived BNS maxima with the operative text of the BNS itself.

usage: python tools/crosscheck_bns.py BNS_ACT.txt
The Schedule is only an "indication"; the section text is the law. Prints every disagreement.
"""
import json, pathlib, re, sys

W = {w: i for i, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen".split())}
W["twenty"] = 20
D = pathlib.Path(__file__).resolve().parent.parent / "screener/data"


def sections(path):
    t = open(path, encoding="utf-8").read()
    t = re.sub(r"@@\d+\n", "", t)
    t = re.sub(r"\n_{5,}[^\n]*", "", t)
    marks, want, pos = {}, 1, t.index("BE it enacted") if "BE it enacted" in t else 0
    while want <= 358:
        m = re.compile(rf"^\s*{want}\. ", re.M).search(t, pos)
        if m:
            marks[want] = m.start(); pos = m.end()
        want += 1
    ks = sorted(marks)
    return {k: t[marks[k]:marks[ks[i + 1]] if i + 1 < len(ks) else None] for i, k in enumerate(ks)}


def maxima(t):
    t = re.sub(r"Illustrations?\.?.*", "", re.sub(r"\s+", " ", t.lower()))
    yrs = [W[n] * (12 if u == "year" else 1) for n, u in re.findall(r"\b(" + "|".join(W) + r")\s(year|month)s?", t) if n in W]
    return set(yrs), bool(re.search(r"with death|imprisonment for life", t))


if __name__ == "__main__":
    tab = json.load(open(D / "offences_bns.json", encoding="utf-8"))["sections"]
    secs = sections(sys.argv[1]); n = 0
    print(len(secs), "sections split")
    for key, limbs in tab.items():
        s = int(re.match(r"\d+", key)[0]); body = secs.get(s, "")
        sub = re.search(r"\((\d+)\)", key)
        if sub:
            m = re.search(rf"\({sub[1]}\)(.*?)(?=\n\s*\({int(sub[1]) + 1}\)|\Z)", body, re.S)
            body = m[1] if m else body
        yrs, severe = maxima(body)
        have = {l["max_months"] for l in limbs if l["max_months"]}
        sev = any(l["life_or_death"] for l in limbs)
        top = max(yrs, default=None)
        if any(l["derived"] for l in limbs):
            continue
        n += 1
        if not have <= yrs or (top and top not in have) or sev != severe:
            print(f"{key:9} table={sorted(have)} life={sev} | text={sorted(yrs)} life={severe}")
    print(n, "keys compared")
