"""Rebuild screener/data/offences_{bns,ipc}.json from the statutes' First Schedules.

usage: python tools/build_tables.py BNSS_ACT.pdf CRPC_SCHEDULE.html      (needs pdfplumber)

BNS: First Schedule to the BNSS 2023 (Act 46 of 2023), gazette PDF, parsed by column position.
IPC: First Schedule to the CrPC 1973 as amended, an HTML table on Indian Kanoon.
Every row keeps the printed punishment text so a reader can check the parsed maximum.
"""
import html.parser, json, pathlib, re, sys

OUT = pathlib.Path(__file__).resolve().parent.parent / "screener" / "data"
SEC = r"\d{1,3}[A-Z]{0,2}(?:\(\d+\))?(?:\s?\([a-z]+\))?(?:\s?\([ivx]+\))?"


def norm(s):
    return re.sub(r"\s+", " ", re.sub(r"(\w)-\s(?=[a-z])", r"\1", s)).strip()


def columns(words):
    """Left edge of each column on this page, from words that only ever open a cell in that column."""
    def left(pattern, lo, hi):
        xs = [w["x0"] for w in words if lo <= w["x0"] < hi and re.match(pattern, w["text"])]
        return max(set(map(round, xs)), key=list(map(round, xs)).count) if xs else None
    cog = left(r"(Cognizable|Non-cognizable|According)", 260, 340)
    if cog is None:
        return None
    pun = left(r"(Imprisonment|Rigorous|Simple|Fine|Death|Same)", cog - 125, cog - 60)
    bail = left(r"(Bailable|Non-bailable|According)", cog + 50, cog + 120)
    court = left(r"(Court|Magistrate|Any)", bail + 40, bail + 120)
    sec = min(w["x0"] for w in words if re.match(r"\d{2,3}", w["text"]) and w["x0"] < 100)
    off = left(r"[A-Z]", sec + 20, pun - 50)
    return [off - 3, pun - 3, cog - 3, bail - 3, court - 3]


def bns(path):
    import pdfplumber
    rows, started = [], False
    with pdfplumber.open(path) as pdf:
        for page in pdf.pages:
            words = page.extract_words(x_tolerance=1.5)
            text = " ".join(w["text"] for w in words)
            if "FIRST SCHEDULE" in text and "CLASSIFICATION OF OFFENCES" in text and "EXPLANATORY" in text:
                started = True
            if not started:
                continue
            lines = {}
            for w in words:
                lines.setdefault(round(w["top"] / 3), []).append(w)
            # merge neighbouring buckets that are really one printed line
            merged, last = [], None
            for k in sorted(lines):
                if last is not None and k - last == 1:
                    merged[-1] += lines[k]
                else:
                    merged.append(list(lines[k]))
                last = k
            body = False
            edges = columns(words)
            if edges is None:
                continue
            for ln in merged:
                ln.sort(key=lambda w: w["x0"])
                t = [w["text"] for w in ln]
                if "II.—CLASSIFICATION" in " ".join(t):
                    return rows
                if t[:6] == list("123456"):
                    body = True
                    continue
                if not body or t[0].startswith("___") or "GAZETTE" in t or t[0] in ("Sec.", "[Part") or (len(t) == 1 and t[0].isdigit() and ln[0]["x0"] > 200):
                    continue
                cells = [""] * 6
                for w in ln:
                    cells[sum(w["x0"] >= e for e in edges)] += w["text"] + " "
                rows.append([c.strip() for c in cells])
    return rows


def group_bns(lines):
    """Join printed lines into rows: a new row starts where the cognizable column starts a new value."""
    out = []
    for c in lines:
        starts = re.match(r"(Cognizable|Non-cognizable|According)", c[3])
        if c[0] or starts or not out:
            out.append(list(c))
        else:
            for i in range(6):
                out[-1][i] += " " + c[i]
    res, sec = [], None
    for r in out:
        r = [norm(x) for x in r]
        if r[0]:
            sec = r[0].replace(" ", "")
        res.append([sec] + r[1:])
    return res


class Table(html.parser.HTMLParser):
    def __init__(self):
        super().__init__()
        self.rows, self.r, self.c = [], None, None

    def handle_starttag(self, t, a):
        if t == "tr":
            self.r = []
        elif t in ("td", "th") and self.r is not None:
            self.c = []

    def handle_endtag(self, t):
        if t in ("td", "th") and self.c is not None:
            self.r.append(norm(" ".join(self.c)))
            self.c = None
        elif t == "tr" and self.r:
            self.rows.append(self.r)
            self.r = None

    def handle_data(self, d):
        if self.c is not None:
            self.c.append(d)


def ipc(path):
    p = Table()
    p.feed(open(path, encoding="utf-8", errors="replace").read())
    res, sec, prev = [], None, [""] * 6
    for r in p.rows:
        # only well-formed rows are trusted; a skipped row breaks the "Ditto" chain
        if len(r) != 6:
            prev = [None] * 6
            m = re.match(r"(\d{1,3})\s?-?\s?([A-Z]{0,2})\b", r[0])
            if m:
                sec = m.group(1) + m.group(2)
                res.append([sec, r[1] if len(r) > 1 else "", "", "", "", ""])
            continue
        cells = []
        for i, c in enumerate(r):
            c = re.sub(r"\[?\s*(Substituted|Inserted|Ins\.|Subs\.) by.*?\]", "", c).strip(" []")
            if i >= 2 and re.match(r"Ditto", c):
                c = prev[i] if prev[i] else ""
            cells.append(c)
        m = re.match(r"(\d{1,3})\s?-?\s?([A-Z]{0,2})\b", cells[0])
        if m:
            sec = m.group(1) + m.group(2)
        prev = cells
        res.append([sec] + cells[1:])
    return res


NUM = {w: i for i, w in enumerate("zero one two three four five six seven eight nine ten".split())}


def parse_punishment(t):
    """-> (max_months | None, life_or_death, derived)"""
    s = t.lower()
    if re.search(r"same as|punishment (for|of)|one-(half|fourth|eighth)|one half|longest term", s):
        return None, False, True
    severe = bool(re.search(r"\bdeath\b|for life|natural life|life imprisonment", s))
    months = []
    for n, u in re.findall(r"(\d+|" + "|".join(NUM) + r")\s*(year|month)", s):
        n = int(n) if n.isdigit() else NUM[n]
        months.append(n * (12 if u == "year" else 1))
    if not months and re.search(r"(\d+) days|hours", s):
        m = re.search(r"(\d+) days", s)
        months = [int(m.group(1)) / 30] if m else []
    if not months and not severe and re.match(r"fine|community", s):
        months = [0]
    if re.search(r"not less than \S+ (year|month)", s) and not re.search(r"extend|exceed|or for life|or imprisonment for \d", s) and not severe:
        return None, False, False  # only a minimum is printed: the maximum is not stated here
    return (max(months) if months else None), severe, False


def emit(rows, act, source):
    table = {}
    for sec, off, pun, cog, bail, court in rows:
        if not sec or sec == "1" or not re.fullmatch(SEC, sec) or not off.strip(" ."):
            continue
        mx, severe, derived = parse_punishment(pun)
        b = bail.lower()
        bailable = None if not b or "accord" in b else not b.startswith(("non", "[non"))
        table.setdefault(sec, []).append(dict(offence=off, punishment=pun, max_months=mx, life_or_death=severe,
                                              derived=derived, bailable=bailable, court=court))
    (OUT / f"offences_{act}.json").write_text(json.dumps(dict(source=source, sections=table), indent=1, ensure_ascii=False), encoding="utf-8")
    limbs = [l for v in table.values() for l in v]
    bad = [(k, l["punishment"]) for k, v in table.items() for l in v if l["max_months"] is None and not l["life_or_death"] and not l["derived"]]
    print(act, len(table), "sections", len(limbs), "limbs;", len(bad), "unparsed")
    return bad


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    print(emit(group_bns(bns(sys.argv[1])), "bns", "First Schedule, Bharatiya Nagarik Suraksha Sanhita 2023 (Act 46 of 2023), gazette text"))
    print(emit(ipc(sys.argv[2]), "ipc", "First Schedule, Code of Criminal Procedure 1973 as amended (Indian Kanoon copy, not an official source)"))
