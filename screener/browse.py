"""List recent criminal cases of one High Court by state and order date. No name needed."""
import re
from datetime import date, timedelta
from . import records, search
from .engine import fmt, parse_date
from .search import COURTS, PROTECTED, SearchError

PAGE = 25
# state or union territory -> (High Court, file-name pattern for its own benches, note when the court covers more than this place)
_PH = "This court covers Punjab, Haryana and Chandigarh together. Its records do not say which one a case comes from."
_BOM = "Records come from this court's benches in Maharashtra, which also hear cases from Dadra and Nagar Haveli and Daman and Diu."
_JK = "This court covers Jammu and Kashmir and Ladakh together. Its records do not say which one a case comes from."
_KL = "This court covers Kerala and Lakshadweep together. Its records do not say which one a case comes from."
_TN = "This court covers Tamil Nadu and Puducherry together. Its records do not say which one a case comes from."
STATES = {
    "Andaman and Nicobar Islands": ("19_16", "port_blair", "Records come from the Port Blair circuit bench only."), "Andhra Pradesh": ("28_2", "", ""),
    "Arunachal Pradesh": ("18_6", "bench=arghccis", ""), "Assam": ("18_6", "bench=asghccis", ""), "Bihar": ("10_8", "", ""), "Chandigarh": ("3_22", "", _PH),
    "Chhattisgarh": ("22_18", "", ""), "Dadra and Nagar Haveli and Daman and Diu": ("27_1", "^(?!.*hcbgoa)", _BOM), "Delhi": ("7_26", "", ""),
    "Goa": ("27_1", "bench=hcbgoa", ""), "Gujarat": ("24_17", "", ""), "Haryana": ("3_22", "", _PH), "Himachal Pradesh": ("2_5", "", ""),
    "Jammu and Kashmir": ("1_12", "", _JK), "Jharkhand": ("20_7", "", ""), "Karnataka": ("29_3", "", ""), "Kerala": ("32_4", "", _KL), "Ladakh": ("1_12", "", _JK),
    "Lakshadweep": ("32_4", "", _KL), "Madhya Pradesh": ("23_23", "", ""), "Maharashtra": ("27_1", "^(?!.*hcbgoa)", _BOM), "Manipur": ("14_25", "", ""),
    "Meghalaya": ("17_21", "", ""), "Mizoram": ("18_6", "bench=azghccis", ""), "Nagaland": ("18_6", "bench=nlghccis", ""), "Odisha": ("21_11", "", ""),
    "Puducherry": ("33_10", "", _TN), "Punjab": ("3_22", "", _PH), "Rajasthan": ("8_9", "", ""), "Sikkim": ("11_24", "", ""), "Tamil Nadu": ("33_10", "", _TN),
    "Telangana": ("36_29", "", ""), "Tripura": ("16_20", "", ""), "Uttar Pradesh": ("9_13", "", ""), "Uttarakhand": ("5_15", "", ""),
    "West Bengal": ("19_16", "^(?!.*port_blair)", ""),
}
# How each court labels its criminal cases, from the case types in its own 2026 records: (bail types, other criminal types).
# No bail pattern means the court files bail under a general criminal heading, so bail cannot be picked out.
_CRL = r"CRI?L?\b|CRL|CRIL|CRM|W\.?P\.? ?\(?CRI?L|HCP|HABC|WPHC|TR\.? ?P\.? ?\(CRI?L|TRCRL|DEATH"
TYPES = {
    "9_13": (r"(NA|A)?BAILC?", r"NA\d|NC413|A48[23]|A378|C372|CRL|CRRAD|CAPL|JAPL|GOVA|HABC|TACR"), "28_2": ("", _CRL), "27_1": (r"A?BA\b|CRMAB", r"APPLN|APEAL|APL|REVN|APPP|APPA|APPR|ALP|ALS|ACB|WPCR|CRI|CRMA"),
    "19_16": (r"CRM ?\((A|M|DB|SB|NDPS)\)", r"CRM|CRR|CRAN?\b|CRA|WPA ?\(H\)"), "22_18": (r"MCRCA?", r"CRA|CRMP|CRR|WPCR|WPHC|ACQA|TPCR"), "7_26": (r"BAIL", _CRL + r"|MISC\. APPEAL ?\(PMLA"),
    "18_6": (r"BAIL|BA\b|AB\b", _CRL + r"|I\.?A\.? ?\(CRL|CRAPL"), "24_17": ("", r"CR\.|SCR\.A"), "2_5": (r"CRMPM|CR\.? ?MP ?\(M\)", r"CRM|CR\.?R|CR\.?A|CR\.|CRWP"),
    "1_12": (r"BAIL", _CRL + r"|CRA|CRR|REF ?\(CRL"), "20_7": (r"(A\. ?)?B\. ?A\.", r"CR\.|W\.P\. ?\(CR|ACQ\.|TR\.PET\.CRL"), "29_3": ("", _CRL), "32_4": (r"BAIL|B\.?A\b", _CRL + r"|OP ?\(CRL"),
    "23_23": ("", r"MCRC|CRA|CRR|WPCR"), "33_10": ("", _CRL + r"|WP CRL|TCR"), "14_25": (r"BAIL|AB\b|MC ?\(BAIL", _CRL + r"|MC ?\(CRI?L"), "17_21": (r"BA\b|AB\b", _CRL),
    "21_11": (r"(AB|B)LAPL", r"CRL|CRA|CRREV|JCRLA|WPCRL|TRPCRL"), "10_8": ("", r"CR\."), "3_22": ("", r"CRM|CRA|CRR|CRWP"), "8_9": (r"CRLMB", r"CRL|SOS[AR]|HC\b|CRW\b"),
    "11_24": (r"BAIL", _CRL), "36_29": ("", _CRL), "16_20": (r"BA\b|AB\b|BAIL", _CRL + r"|WP ?\(C\) ?\(HC"), "5_15": (r"A?BA\d?", r"CRL|CRJ[AR]|CRMC|C528|C482|WPCRL|HABC|GA\b"),
}


def places():
    return [dict(name=n, court=COURTS[c] + " High Court", bail=bool(TYPES[c][0]), note=note) for n, (c, _, note) in STATES.items()]


def run(state, start, end, bail=False, page=1, job=""):
    return search.remember(("browse", state, str(start), str(end), bool(bail), int(page), date.today()), lambda: _run(state, start, end, bail, page, job))


def _run(state, start, end, bail, page, job):
    if state not in STATES:
        raise SearchError("Choose a state or union territory.")
    court, bench, note = STATES[state]
    today = date.today()
    a, b = parse_date(start), parse_date(end)
    if not a or not b:
        raise SearchError("Enter both dates.")
    b = min(b, today)
    if a > b:
        raise SearchError("The first date must come before the last date.")
    if (b - a).days > 366:
        raise SearchError("Choose a period of one year or less.")
    kinds, other = TYPES[court]
    if bail and not kinds:
        raise SearchError("This court files bail under a general criminal heading, so bail cases cannot be picked out.")
    page = max(1, min(int(page), 400))
    pattern = rf"^\s*({kinds if bail else '|'.join(filter(None, (kinds, other)))})"
    j = search.new_job(job, 1, COURTS[court])
    try:
        pick = lambda years: search.files_for(records.HC, years, lambda k: f"/court={court}/" in k and bool(re.search(bench, k)))
        files = pick(range(a.year, b.year + 1))
        # one row per case, newest order first; protected and withheld cases are removed before counting pages
        keep = "not regexp_matches(title, ?, 'i')"
        base = "title is not null and decision_date >= ? and decision_date < ? and regexp_matches(title, ?, 'i')"
        params = [a, b + timedelta(days=1), pattern]
        found = search.query(files, "decision_date >= ? and decision_date < ?", params[:2], "count(distinct coalesce(cnr, title)) as n", j)[0]["n"] if files else 0
        usual = 0
        if found < 300:   # few records: a small court, or missing data? Compare with the same court a year earlier
            last = pick([a.year - 1])
            year = search.query(last, "true", [], "count(distinct coalesce(cnr, title)) as n", j)[0]["n"] if last else 0
            usual = round(year * ((b - a).days + 1) / 365)
        rows, total, hidden = [], 0, 0
        if files:
            n = search.query(files, base, params, f"count(distinct coalesce(cnr, title)) filter ({keep}) as n, count(distinct coalesce(cnr, title)) filter (not {keep}) as hidden", j,
                              first=[PROTECTED.pattern, PROTECTED.pattern])[0]
            total, hidden = n["n"], n["hidden"]
        if total:
            rows = search.query(files, f"{base} and {keep} qualify row_number() over (partition by coalesce(cnr, title) order by decision_date desc) = 1 order by decision_date desc, title",
                                 [*params, PROTECTED.pattern], "title, cnr, decision_date, judge, disposal_nature, date_of_registration", j, limit=PAGE, offset=(page - 1) * PAGE)
        newest = None
        if not total or b >= today - timedelta(days=45):   # some courts' public data stops early; say where
            d = None
            for years in ((b.year,), (b.year - 1,)):   # an older year is fetched only when the newer one is empty
                if not d and (recent := pick(years)):
                    d = search.query(recent, "decision_date <= ?", [today], "max(decision_date) as d", j)[0]["d"]
            newest = d
    except SearchError:
        if j["cancel"]:
            raise SearchError("Stopped.")
        raise
    finally:
        search.JOBS.pop(job, None)
    for r in rows:
        r["court"] = court
    results, _ = search.tidy(rows, "hc", "", "browse")
    results.sort(key=lambda r: r["latest"], reverse=True)
    return dict(results=results, total=total, page=page, pages=-(-total // PAGE), hidden=hidden, found=found, usual=usual if found < usual / 5 else 0, court=COURTS[court] + " High Court", note=note,
                newest=newest.isoformat() if newest else "", searched=f"{COURTS[court]} High Court, {'bail cases' if bail else 'criminal cases'} with an order from {fmt(a)} to {fmt(b)}")
