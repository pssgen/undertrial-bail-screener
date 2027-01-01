"""Search published court records for a person or case.

Only open, machine-readable sources are queried here. Filtering happens on this computer, so the name is not sent anywhere.
Sources behind a CAPTCHA are never automated: the app opens the official page and the user brings the result back.
"""
import re, time
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from . import records
from .engine import fmt, parse_date

PORTAL = "https://judgments.ecourts.gov.in/pdfsearch/index.php"
COURTS = {"9_13": "Allahabad", "28_2": "Andhra Pradesh", "27_1": "Bombay", "19_16": "Calcutta", "22_18": "Chhattisgarh", "7_26": "Delhi",
          "18_6": "Gauhati", "24_17": "Gujarat", "2_5": "Himachal Pradesh", "1_12": "Jammu & Kashmir and Ladakh", "20_7": "Jharkhand",
          "29_3": "Karnataka", "32_4": "Kerala", "23_23": "Madhya Pradesh", "33_10": "Madras", "14_25": "Manipur", "17_21": "Meghalaya",
          "21_11": "Orissa", "10_8": "Patna", "3_22": "Punjab & Haryana", "8_9": "Rajasthan", "11_24": "Sikkim", "36_29": "Telangana",
          "16_20": "Tripura", "5_15": "Uttarakhand"}
# Most useful first for each kind of search; the app folds away the rest.
FIRST = dict(name=["ecourts", "hcservices"], fir=["ecourts", "police"], case=["ecourts", "hcservices"], cnr=["ecourts", "hcservices"])
# Pages a person has to use themselves. `why` is shown in the app.
MANUAL = [
    dict(id="ecourts", label="eCourts: district and trial courts", url="https://services.ecourts.gov.in/ecourtindia_v6/", why="Needs a CAPTCHA", by=["name", "fir", "case", "cnr"],
         how="Open Case Status, search, open the case, then copy the whole page."),
    dict(id="hcservices", label="High Court case status", url="https://hcservices.ecourts.gov.in/", why="Needs a CAPTCHA", by=["name", "fir", "case", "cnr"],
         how="Choose the High Court, search, open the case, then copy the whole page."),
    dict(id="judgments", label="High Court orders (PDF)", url=PORTAL, why="Needs a CAPTCHA", by=["name", "case", "cnr"], how="Search the CNR, then download the order."),
    dict(id="sci", label="Supreme Court case status", url="https://www.sci.gov.in/case-status-party-name/", why="Needs a CAPTCHA", by=["name", "case"], how="Search, then copy the case details."),
    dict(id="police", label="Digital Police: links to every state's FIR service", url="https://digitalpolice.gov.in/", why="Each state has its own form, often with a CAPTCHA or login", by=["name", "fir"],
         how="Open your state's police portal and look for View FIR or Arrested Persons."),
    dict(id="mppolice", label="Madhya Pradesh Police: FIRs", url="https://citizen.mppolice.gov.in/FirView.aspx", why="Has to be searched by hand", by=["name", "fir"], how="Search by district and police station, then download the FIR."),
    dict(id="mahapolice", label="Maharashtra Police: published FIRs", url="https://citizen.mahapolice.gov.in/Citizen/MH/PublishedFIRs.aspx", why="Needs a CAPTCHA", by=["name", "fir"], how="Search by district and date, then download the FIR."),
    dict(id="kanoon", label="Indian Kanoon: judgments, some district orders", url="https://indiankanoon.org/", why="Its automated access needs a paid account", by=["name", "case"], how="Search, then save the order as PDF."),
]
SOURCES = {m["id"]: m for m in MANUAL} | {"upload": dict(id="upload", label="A paper or file you hold", url="")}

CRIMINAL = re.compile(r"bail|\bcrl|\bcrm|\bcri\b|\bcr\b|crim|\bmcrc|\bblapl|\babli?apl|\bbla\b|\baba?\b/|\bba/|\bcrr|\bcra\b|\bcrwp|\bhabeas|\bhcp\b|\ba482|\b482|528 bnss|\bndps|narcotic|enforcement|central bureau of inv|\bcbi\b|\bnia\b|police|s\.?h\.?o\b", re.I)
PROTECTED = re.compile(r"juvenile|\bjcl\b|\bccl\b|conflict with (?:the )?law|\bminor\b|victim|prosecutrix|survivor|\bx{3,}\b|\bx\b|name withheld|identity|guardian", re.I)


class SearchError(Exception):
    pass


_recent = {}   # the last few finished answers, kept in memory for ten minutes


def remember(key, make):
    """Return a recent answer to the same question, or work it out. Stopped or partly failed answers are not kept."""
    hit = _recent.get(key)
    if hit and time.time() - hit[0] < 600:
        return hit[1]
    r = make()
    if not r.get("stopped") and not r.get("failed"):
        _recent[key] = (time.time(), r)
        while len(_recent) > 40:
            _recent.pop(next(iter(_recent)), None)
    return r


DOWN = "The court records service could not be reached. Check your connection and try again."


def new_job(job, total=0, now=""):
    j = dict(done=0, total=total, now=now, cancel=False, cursors=[], parts={}, tidy=None)
    if job:
        JOBS[job] = j
    return j


def files_for(base, years, want=lambda key: True):
    try:
        return [(base, k, e) for y in years for k, e in records.listing(base, y) if want(k)]
    except records.Unreachable:
        raise SearchError(DOWN)


def query(files, where, params, cols, job, first=(), limit=400, offset=0):
    """Read local copies of these files, fetching any that are missing. Withheld orders are always excluded."""
    import duckdb

    def track(cur):
        job["cursors"].append(cur)
        if job["cancel"]:
            raise SearchError("Stopped.")
        return cur
    try:
        with ThreadPoolExecutor(4) as pool:   # benches of one court are separate files
            paths = list(pool.map(lambda f: records.copy(*f, started=track), files))
        cur = track(records.cursor())
        safe = f"withheld is not true and (flagged or cnr is null or cnr not in (select cnr from read_parquet('{records.withheld_list()}')))"
        cur.execute(f"select {cols} from read_parquet(?) where {safe} and {where} limit {int(limit)} offset {int(offset)}", [*first, paths, *params])
        names = [d[0] for d in cur.description]
        return [dict(zip(names, r)) for r in cur.fetchall()]
    except (duckdb.Error, records.Unreachable, OSError) as e:
        raise SearchError(DOWN) from e


def terms(by, q):
    """-> (SQL condition on title/cnr, parameters). User text only ever travels as a parameter."""
    q = re.sub(r"\s+", " ", q or "").strip()
    if by == "name":
        words = [w for w in re.findall(r"[^\W\d_]+", q) if len(w) > 1]
        if not words or max(map(len, words)) < 3:
            raise SearchError("Enter a name of at least three letters.")
        return " and ".join(["regexp_matches(title, ?, 'i')"] * len(words)), [rf"(^|[^A-Za-z]){w}([^A-Za-z]|$)" for w in words]
    if by == "case":
        m = re.search(r"(\d+)\s*(?:/|of|-)\s*((?:19|20)\d{2})", q, re.I)
        if not m:
            raise SearchError("Enter the case number with its year, for example 4657/2024.")
        return "regexp_matches(title, ?)", [rf"(^|[^0-9])0*{int(m[1])}/{m[2]}([^0-9]|$)"]
    if by == "cnr":
        s = re.sub(r"[\s-]", "", q).upper()
        if not re.fullmatch(r"[A-Z]{4}[A-Z0-9]{2}\d{10}", s):
            raise SearchError("A CNR has 16 letters and digits, for example DLHC010000012024.")
        return "cnr = ?", [s]
    raise SearchError("FIR numbers are not in the open court records. Use the official pages below.")


def split_title(t):
    """'BAIL APPLN./4657/2024 of A Vs B' -> (case number, first party, second party)"""
    t = re.sub(r"\s+", " ", t or "").strip()
    m = re.match(r"(.*?\d/\d{4})\s+of\s+(.*)$", t, re.I)
    num, rest = (m[1], m[2]) if m else ("", t)
    p = re.split(r"\s+(?:vs?\.?|versus)\s+", rest, maxsplit=1, flags=re.I)
    return num, p[0].strip(), p[1].strip() if len(p) > 1 else ""


STATE = re.compile(r"\b(state|police|union of india|union territory|u\.?\s?t\.?|cbi|central bureau|enforcement|nia|ncb|narcotics|government|govt|s\.?h\.?o)\b", re.I)


def hide_private(party):
    """'STATE OF X AND A. B. SHARMA' -> 'STATE OF X and another'. A private person beside the State is often the complainant or victim."""
    if not STATE.search(party):
        return party
    m = re.search(r"\s*(?:,|;|\band\b|&)\s*(?!kashmir|k\b|haryana|nicobar|diu|nagar|daman|anr|another|ors|others|\d+\s*(?:ors|others)|customs|intelligence)(?=\S)", party, re.I)
    return party[:m.start()].strip() + " and another" if m and STATE.search(party[:m.start()]) else party


def _day(v):
    if hasattr(v, "date"):
        v = v.date()
    d = parse_date(v)
    return d.isoformat() if d else ""


def tidy(rows, source, q, by):
    """Filter, group by case and rank. -> (results, counts of what was left out)"""
    out, left = {}, dict(not_criminal=0, protected=0)
    for r in rows:
        title = re.sub(r"\s+", " ", r.get("title") or "").strip()
        if not title or r.get("withheld"):
            continue
        if PROTECTED.search(title) or PROTECTED.search(r.get("title") or ""):
            left["protected"] += 1
            continue
        if source == "hc" and by == "name" and not (CRIMINAL.search(title) or re.search(r"\bvs?\.?\s+(the\s+)?(state|union|u\.?t\.?)\b", title, re.I)):
            left["not_criminal"] += 1
            continue
        num, a, b = split_title(title)
        a, b = hide_private(a), hide_private(b)
        title = (f"{num} of " if num else "") + a + (f" Vs {b}" if b else "")
        court = "Supreme Court of India" if source == "sc" else COURTS.get(r.get("court"), "") + " High Court"
        key = r.get("cnr") or title
        decided = _day(r.get("decision_date"))
        x = out.setdefault(key, dict(id=f"{source}:{key}", source=source, title=title, case_number=num or str(r.get("case_id") or ""), first_party=a, second_party=b, accused=b if STATE.search(a) and b else a, court=court,
                                     cnr=r.get("cnr") or "", registered=_day(r.get("date_of_registration")), orders=[], outcome=""))
        o = dict(date=decided, judge=re.sub(r"\s+", " ", r.get("judge") or "").strip(), outcome=(r.get("disposal_nature") or "").strip())
        if o not in x["orders"]:
            x["orders"].append(o)
    for x in out.values():
        x["orders"].sort(key=lambda o: o["date"], reverse=True)
        x["outcome"] = next((o["outcome"] for o in x["orders"] if o["outcome"]), "")
        x["latest"] = x["orders"][0]["date"]
        x["retrieved"] = date.today().isoformat()
        x["url"] = PORTAL if x["source"] == "hc" else "https://www.sci.gov.in/judgements-case-no/"
        x["dataset_url"] = "https://registry.opendata.aws/indian-high-court-judgments/" if x["source"] == "hc" else "https://registry.opendata.aws/indian-supreme-court-judgments/"
    phrase = q.lower().strip()
    return sorted(out.values(), key=lambda x: (phrase not in x["title"].lower(), -int(x["latest"].replace("-", "") or 0), x["id"])), left


JOBS = {}   # search id -> its state, so the page can show progress, early results, and stop it


def progress(job):
    j = JOBS.get(job)
    if not j:
        return dict(done=0, total=0, now="", results=[])
    parts = dict(j["parts"])
    rows = [r for k in sorted(parts) for r in parts[k]]
    return dict(done=j["done"], total=j["total"], now=j["now"], results=j["tidy"](rows)[0][:60] if j["tidy"] and rows else [])


def cancel(job):
    j = JOBS.get(job)
    if j:
        j["cancel"] = True
        for c in list(j["cursors"]):
            c.interrupt()


def years_back(d, n):
    try:
        return d.replace(year=d.year - n)
    except ValueError:
        return d.replace(year=d.year - n, day=28)


def run(source, by, q, court="", years=3, job=""):
    return remember((source, by, " ".join(q.lower().split()), court, int(years), date.today()), lambda: _run(source, by, q, court, years, job))


def _run(source, by, q, court, years, job):
    """-> dict(results, left_out, searched, ...) for one source. Courts are read one at a time, so a search can be stopped
    or lose one court and still return what it found."""
    where, params = terms(by, q)
    if court and court not in COURTS:
        raise SearchError("Choose a High Court from the list.")
    today = date.today()
    start = years_back(today, max(1, min(int(years), 12)))   # rolling: 1 means the last 12 months
    if by in ("case", "cnr"):   # an order cannot be older than the year the case was filed
        filed = int(re.findall(r"(?:19|20)\d{2}(?!\d)", re.sub(r"[\s-]+$", "", q))[-1])
        start = max(date(min(filed, today.year), 1, 1), years_back(today, 12))
    base = records.HC if source == "hc" else records.SC
    where += " and (decision_date is null or decision_date >= ?)"
    params = [*params, start]
    j = new_job(job)
    j["tidy"] = lambda rows: tidy(rows, source, q, by)
    failed, ok = set(), set()
    try:
        # one step per court and year, newest year first, so recent orders appear early
        steps = []
        for y in range(today.year, start.year - 1, -1):
            group = {}
            for f in files_for(base, [y]):
                c = (re.search(r"/court=([^/]+)/", f[1]) or [0, ""])[1] if source == "hc" else ""
                if source == "sc" or (c in COURTS and court in ("", c)):
                    group.setdefault(c, []).append(f)
            steps += [(y, c, f) for c, f in group.items()]
        j["total"] = len(steps)

        def step(n, y, c, files):
            if j["cancel"]:
                return
            j["now"] = f"{COURTS.get(c, 'Supreme Court')}, {y}"
            try:
                got = query(files, where, params, "title, cnr, decision_date, judge, disposal_nature, date_of_registration, case_id", j)
            except SearchError:
                if not j["cancel"]:
                    failed.add(c)
                return
            for r in got:
                r["court"] = c
            j["parts"][n] = got
            ok.add(c)
            j["done"] += 1
        with ThreadPoolExecutor(4) as pool:
            list(pool.map(lambda a: step(a[0], *a[1]), enumerate(steps)))
    finally:
        JOBS.pop(job, None)
    if failed and not ok:
        raise SearchError(DOWN)
    rows = [r for k in sorted(j["parts"]) for r in j["parts"][k]]
    whole = ok - failed
    name = "Supreme Court reported judgments" if source == "sc" else f"{COURTS[court]} High Court" if court else "all 25 High Courts" if len(whole) == len(COURTS) else f"{len(whole)} of {len(COURTS)} High Courts"
    results, left = tidy(rows, source, q, by)
    return dict(results=results[:60], more=max(0, len(results) - 60), capped=any(len(p) >= 400 for p in j["parts"].values()), left_out=left,
                failed=sorted(COURTS[c] for c in failed if c), stopped=j["cancel"], searched=f"{name}, orders from {fmt(start)} to {fmt(today)}")


def as_case(name, results):
    """Turn the matches the user confirmed into a screening case. Only case facts; nothing about the person's life."""
    name = re.sub(r"\s+", " ", name or "").strip()
    if not name or not results:
        raise SearchError("Choose at least one record and confirm the person's name.")
    keep = ("title", "case_number", "court", "cnr", "registered", "orders", "outcome", "latest", "retrieved", "url", "dataset_url", "source")
    recs = [{k: r.get(k, "") for k in keep} for r in results]
    first, notes = recs[0], []
    for r in recs:
        if re.search(r"bail|\bba\b", r["case_number"] or r["title"], re.I) and re.search(r"allow|grant", r["outcome"] or "", re.I):
            notes.append(f"{r['court']} records {r['case_number']} as '{r['outcome']}'" + (f" ({fmt(parse_date(r['latest']))})" if r["latest"] else "") + ". Read the order: if bail was granted, enter the date.")
    return dict(name=name, records=recs, reader_notes=notes, source="court records",
                evidence=dict(name=dict(quote=first["title"], page=None, problem="", rejected="", source=first["court"], url=first["url"], date=first["retrieved"])))
