"""Deterministic screening rules. No AI here: same facts in, same answer out, with the working shown.

Two promises the tests enforce:
  * missing or doubtful facts give "not sure", plus what is needed; never a negative answer;
  * nothing is ever labelled "ineligible". The tool flags; a lawyer and the court decide.
"""
import math, re
from dataclasses import dataclass, field, asdict
from datetime import date, timedelta
from .law import parse_sections, lookup, LIABILITY, SPECIAL_BAIL, LONG_INVESTIGATION, TABLES

STATUSES = {  # in order of urgency
    "overdue": "Past the maximum sentence",
    "likely": "Likely qualifies now",
    "arguable": "May qualify: a point needs a lawyer",
    "not_sure": "Not sure: information missing",
    "upcoming": "Crosses the line within 90 days",
    "not_yet": "Time threshold not reached yet",
    "other_route": "This rule does not apply: look at ordinary bail",
}
RANK = {s: i for i, s in enumerate(STATUSES)}
LAW_479 = "BNSS 2023, s.479"
MULTI = ("s.479(2) says a person with more than one offence or multiple cases pending shall not be released under s.479(1). "
         "Courts differ: the Karnataka High Court applied the bar (K. Ramakrishna v. Assistant Director, ED, Crl.P. 9930/2024, 23 Nov 2024); "
         "the Delhi High Court is reported to have held it is not a complete bar, even for several offences in one FIR "
         "(Leena Paulose v. ED, Bail Appl. 4657/2024, 5 May 2026). Read both judgments before relying on them.")


@dataclass
class Finding:
    route: str
    status: str
    title: str
    rule: str
    steps: list = field(default_factory=list)   # the calculation, line by line
    needs: list = field(default_factory=list)   # what is missing or must be confirmed
    points: list = field(default_factory=list)  # legal points for the lawyer
    threshold_date: str | None = None
    release_on: str = ""                        # "bond" or "bail"
    data: dict = field(default_factory=dict)


# ---------- reading facts ----------
MONTHS = {m: i + 1 for i, m in enumerate("jan feb mar apr may jun jul aug sep oct nov dec".split())}


def parse_date(v):
    """Indian day-first dates, ISO dates, '5th March 2023'. Returns None when it is not a real date."""
    if isinstance(v, date):
        return v
    s = str(v or "").strip()
    if m := re.fullmatch(r"(\d{4})-(\d{1,2})-(\d{1,2})", s):
        y, mo, d = map(int, m.groups())
    elif m := re.fullmatch(r"(\d{1,2})\s?[./-]\s?(\d{1,2})\s?[./-]\s?(\d{4}|\d{2})", s):
        d, mo, y = map(int, m.groups())
    elif m := re.fullmatch(r"(\d{1,2})(?:st|nd|rd|th)?\s*(?:day of\s+)?[\s-]?([A-Za-z]{3,9})\.?,?[\s-]*(\d{4}|\d{2})", s):
        d, mo, y = int(m[1]), MONTHS.get(m[2][:3].lower(), 0), int(m[3])
    else:
        return None
    try:
        return date(y + 2000 if y < 100 else y, mo, d)
    except ValueError:
        return None


def tri(v):
    s = str(v if v is not None else "").strip().lower()
    return True if s in ("yes", "y", "true", "1") else False if s in ("no", "n", "false", "0", "nil", "none") else None


def fmt(d):
    return d.strftime("%d %b %Y")


def span(months):
    y, m = divmod(round(months, 2), 12)
    parts = ([f"{int(y)} year{'s' * (y != 1)}"] if y else []) + ([f"{m:g} month{'s' * (m != 1)}"] if m else [])
    return " ".join(parts) or "no imprisonment"


def add_months(d, months):
    whole = int(months)
    frac = months - whole
    y, m = divmod(d.month - 1 + whole, 12)
    y += d.year
    first_next = date(y + (m == 11), (m + 1) % 12 + 1, 1)
    day = min(d.day, (first_next - timedelta(days=1)).day)
    return date(y, m + 1, day) + timedelta(days=math.ceil(round(frac * 30.4375, 6)))


def custody_periods(case, as_of, problems):
    """-> list of (start, end_exclusive); empty if the start is unknown."""
    raw = case.get("arrest_date") or case.get("remand_date")
    if not raw:
        problems.append("Date of arrest or first remand: not given. Take it from the custody warrant or jail admission register.")
        return []
    start = parse_date(raw)
    if not start:
        problems.append(f"Arrest/remand date '{raw}' cannot be read as a real date. Check the custody warrant.")
        return []
    if start > as_of:
        problems.append(f"Arrest date {fmt(start)} is after the screening date {fmt(as_of)}. One of them is wrong.")
        return []
    remand = parse_date(case.get("remand_date"))
    if remand and not 0 <= (remand - start).days <= 7:
        problems.append(f"First remand ({fmt(remand)}) is {(remand - start).days} days from arrest ({fmt(start)}); it is normally within 24 hours. Check both dates.")
        return []
    periods, cur = [], start
    text = str(case.get("out_of_custody") or "").strip()
    for part in filter(None, (p.strip() for p in re.split(r"[;\n]", text))):
        ends = [parse_date(x) for x in re.split(r"\s+to\s+", part)]
        if len(ends) != 2 or None in ends or not cur <= ends[0] <= ends[1] <= as_of:
            problems.append(f"Period out of custody '{part}' cannot be read. Write it as '01/02/2024 to 15/03/2024', oldest first.")
            return []
        if ends[0] > cur:
            periods.append((cur, ends[0]))
        cur = ends[1]
    periods.append((cur, as_of))
    return periods


def crossing(periods, start, months, extra_days):
    """Date on which net custody reaches `months`, assuming custody continues after the last period."""
    need = (add_months(start, months) - start).days + extra_days
    for i, (a, b) in enumerate(periods):
        if need <= (b - a).days or i == len(periods) - 1:
            return a + timedelta(days=need)
        need -= (b - a).days


# ---------- offences ----------
def lawyer_entries(case):
    """Lawyer-entered maxima: '25 Excise Act = 3y; 307 IPC = life' -> {(act, sec): months | 'life'}"""
    out, bad = {}, []
    for part in filter(None, (p.strip() for p in re.split(r"[;\n]", str(case.get("lawyer_max") or "")))):
        left, _, right = part.partition("=")
        secs, _bad = parse_sections(left)
        m = re.fullmatch(r"\s*(\d+(?:\.\d+)?)\s*(y|m)\w*\s*", right, re.I)
        val = "life" if re.fullmatch(r"\s*(life|death)\s*", right, re.I) else float(m[1]) * (12 if m[2].lower() == "y" else 1) if m else None
        if len(secs) != 1 or val is None:
            bad.append(part)
        else:
            out[secs[0]] = val
    return out, bad


def read_offences(case, first_timer, needs):
    """-> dict(offences, lo, hi, severe_certain, severe_possible, unknown, doubts)"""
    pairs, bad = parse_sections(case.get("sections"))
    manual, bad_manual = lawyer_entries(case)
    unknown, doubts, rows = False, [], []
    if not pairs:
        unknown = True
        needs.append("Sections charged: " + ("none given" if not case.get("sections") else f"'{case['sections']}' could not be read") + ". Take them from the charge sheet or FIR.")
    for b in bad:
        unknown = True
        needs.append(f"Could not read this part of the charges: '{b}'. Give the section and the Act.")
    for b in bad_manual:
        needs.append(f"Lawyer-entered maximum '{b}' cannot be read. Write it as '25 Excise Act = 3y'.")
    lo = hi = 0
    certain = possible = False
    counted = 0
    for act, sec in pairs:
        if (act, sec) in LIABILITY:
            rows.append(dict(label=f"{sec} {act}", role="shared liability, not a separate offence", limbs=[]))
            continue
        o = lookup(act, sec)
        limbs = [l for l in o.limbs if not (l.repeat_only and first_timer)]
        row = dict(label=o.label, act=act, role="", limbs=[dict(offence=l.offence, punishment=l.punishment, max_months=l.max_months,
                   life_or_death=l.life_or_death, source=l.source) for l in limbs], bailable=_bailable(limbs))
        rows.append(row)
        counted += 1
        if (act, sec) in manual:
            v = manual[(act, sec)]
            row["role"] = "maximum entered by lawyer: " + ("life or death" if v == "life" else span(v))
            row["manual"] = True
            if v == "life":
                certain = possible = True
            else:
                lo, hi = max(lo, v), max(hi, v)
            continue
        if limbs and all(l.derived for l in limbs):
            row["role"] = "punishment follows the main offence"
            row["derived"] = True
            continue
        known = [l for l in limbs if l.known]
        if not known or any(not l.known and not l.derived for l in limbs):
            unknown = True
            row["role"] = "maximum punishment not in the table"
            needs.append(f"Maximum punishment for {o.label} is not in the offence table. A lawyer should enter it, for example '{o.label} = 3y'.")
            continue
        sev = [l.life_or_death for l in known]
        certain |= all(sev)
        possible |= any(sev)
        nums = [l.max_months for l in known if not l.life_or_death]
        if nums:
            lo, hi = max(lo, min(nums)), max(hi, max(nums))
        if any(sev) != all(sev) or len(set(nums)) > 1:
            opts = "; ".join(f"{l.offence.rstrip('.')}: " + ("life or death possible" if l.life_or_death else span(l.max_months)) for l in known)
            doubts.append(f"{o.label} has different maximum sentences depending on what is alleged ({opts}). Check which one the charge sheet supports." + (f" Note: {o.note}." if o.note else ""))
        elif o.note:
            doubts.append(f"Check the section: {o.note}.")
    if counted and not unknown and all(r.get("derived") for r in rows if r["limbs"] or r.get("act")):
        unknown = True
        needs.append("Only abetment, attempt or conspiracy is listed. The main offence is needed to know the maximum sentence.")
    return dict(rows=rows, lo=lo, hi=hi, certain=certain, possible=possible, unknown=unknown, doubts=doubts, count=counted,
                acts={a for a, _ in pairs})


def _bailable(limbs):
    vals = {l.bailable for l in limbs}
    return vals.pop() if len(vals) == 1 else None


# ---------- routes ----------
def screen(case, as_of=None):
    """-> dict(status, label, findings[...], offences[...])"""
    as_of = as_of or date.today()
    general = []
    for f, vals in (case.get("conflicts") or {}).items():
        general.append(f"{f.replace('_', ' ')}: the records disagree ({' / '.join(map(str, vals))}). Check the original and correct the entry.")
    for f in case.get("unconfirmed") or []:
        general.append(f"{f.replace('_', ' ')}: read by AI and not yet confirmed. Compare it with the page.")
    off_needs, date_needs = [], []
    convicted, others = tri(case.get("prior_conviction")), tri(case.get("other_cases"))
    off = read_offences(case, convicted is False, off_needs)
    periods = custody_periods(case, as_of, date_needs)
    findings = [f for f in (_bail_granted(case, as_of, periods), _bailable_route(off, off_needs, date_needs, periods, as_of),
                            _default_bail(case, off, off_needs, date_needs, periods, as_of),
                            _s479(case, off, off_needs, date_needs, periods, as_of, convicted, others)) if f]
    critical = set(case.get("conflicts") or {}) | set(case.get("unconfirmed") or [])
    for f in findings:
        f.needs += [g for g in general if g not in f.needs]
        if set(case.get("conflicts") or {}) & {"arrest_date", "remand_date", "sections"}:
            f.status = "not_sure"
        elif critical and f.status in ("likely", "overdue"):
            f.status = "arguable"
        elif critical and f.status in ("upcoming", "not_yet", "other_route"):
            f.status = "not_sure"   # a negative answer must never rest on facts nobody has confirmed
    findings.sort(key=lambda f: RANK[f.status])
    top = findings[0].status
    return dict(status=top, label=STATUSES[top], as_of=as_of.isoformat(), findings=[asdict(f) for f in findings], offences=off["rows"],
                days_in_custody=sum((b - a).days for a, b in periods) if periods else None)


def _s479(case, off, off_needs, date_needs, periods, as_of, convicted, others):
    f = Finding("s479", "not_sure", "Time already served against the maximum sentence", LAW_479, needs=off_needs + date_needs)
    for r in off["rows"]:
        for l in r["limbs"]:
            f.steps.append(f"{r['label']}: {l['offence'].rstrip('.')}. Punishment: {l['punishment'].rstrip('.') or 'not stated'}.")
        if r["role"]:
            f.steps.append(f"{r['label']}: {r['role']}.")
    f.points += off["doubts"]
    for a in sorted(off["acts"] & set(SPECIAL_BAIL)):
        f.points.append(f"{SPECIAL_BAIL[a]} sets extra conditions for bail. Check how the court applies them alongside s.479.")
    if off["acts"] - {"IPC", "BNS"} & set(TABLES):
        f.points.append("The maximum for the special Act was typed in by hand, not taken from an official table. Check it against the Act.")
    if off["certain"]:
        f.status = "other_route"
        f.steps.append("An offence charged can be punished with death or life imprisonment, so s.479(1) does not apply to it.")
        f.points.append("This is not a finding that bail is unavailable. Regular bail (BNSS ss.480 and 483) and long delay in trial (Article 21) remain open.")
        f.needs = []
        return f
    gross = sum((b - a).days for a, b in periods)
    if periods:
        for a, b in periods:
            f.steps.append(f"In custody {fmt(a)} to {fmt(b)}: {(b - a).days} days.")
    delay_raw = str(case.get("accused_delay_days") if case.get("accused_delay_days") is not None else "").strip()
    delay = int(delay_raw) if delay_raw.isdigit() else 0
    if delay:
        f.steps.append(f"Less {delay} days of delay caused by the accused (Explanation to s.479(1)): {gross - delay} days count.")
    elif delay_raw != "0":
        f.points.append(f"Delay caused by the accused is {'unreadable' if delay_raw else 'not recorded'}; counted as 0 days. The court must exclude any such delay, so check the order sheet.")
    if not periods or off["unknown"]:
        if off["unknown"] and periods:
            f.steps.append(f"Total custody so far: {gross} days. The threshold cannot be worked out until every charge is known.")
        return f

    start = periods[0][0]
    lo, hi, possible = off["lo"], off["hi"], off["possible"]
    f.steps.append(f"Longest maximum sentence among the charges: {span(hi)}" + (f" (or {span(lo)}, depending on which version of the offence is alleged)" if lo != hi else "") + ("; one version carries life or death" if possible else "") + ".")

    def day(months, extra=delay):
        return crossing(periods, start, months, extra)
    f.data = dict(start=start.isoformat(), gross_days=gross, delay_days=delay, net_days=gross - delay, max_months=hi, max_months_low=lo)
    full = day(hi)
    if as_of >= full and not possible:
        f.status, f.threshold_date, f.release_on = "overdue", full.isoformat(), "release"
        f.title = "Held for as long as the maximum sentence"
        f.steps.append(f"The full maximum of {span(hi)} was reached on {fmt(full)}, {(as_of - full).days} days ago.")
        f.rule += "(1), third proviso: nobody may be held before or during trial beyond the maximum sentence"
        f.points.append("s.479(2), the bar for people with several cases, is itself subject to this proviso.")
        return f
    if as_of >= day(hi, 0) and not possible:
        f.points.append(f"Without deducting the {delay} days of delay, the full maximum has already passed. Argue the third proviso, which has no exception.")

    half, third = (lo / 2, hi / 2), (lo / 3, hi / 3)
    frac, name = (third, "one-third") if convicted is False else (half, "one-half")
    f.release_on = "bond" if convicted is False else "bail"
    f.rule += "(1), first proviso: one-third of the maximum, for a person never convicted" if convicted is False else "(1): one-half of the maximum"
    if convicted is None:
        f.steps.append("Previous convictions are not known, so both thresholds are shown.")
        f.steps.append(f"One-third ({span(third[1])}), if never convicted: {fmt(day(third[1]))}. One-half ({span(half[1])}), if convicted before: {fmt(day(half[1]))}.")
    lo_day, hi_day = day(frac[0]), day(frac[1])
    f.steps.append(f"{name.capitalize()} of {span(hi)} is {span(frac[1])}. Reached on {fmt(hi_day)}" + (f" ({(as_of - hi_day).days} days ago)." if as_of >= hi_day else f" ({(hi_day - as_of).days} days from now)."))
    if lo != hi:
        f.steps.append(f"On the lower maximum, {name} of {span(lo)} is {span(frac[0])}, reached on {fmt(lo_day)}.")
    f.threshold_date = hi_day.isoformat()

    met_firm, met_low = as_of >= hi_day and not possible, as_of >= lo_day
    if convicted is None and not met_firm:
        need = "Whether the person was ever convicted before (jail record, police antecedent report). "
        if as_of >= day(third[0]):
            f.status = "not_sure"
            f.threshold_date = day(third[1]).isoformat()
            f.needs.append(need + "If never convicted, the one-third mark has already been reached.")
            if as_of >= lo_day:
                f.status = "arguable"
            return f
        f.threshold_date = day(third[1]).isoformat()
        f.needs.append(need + "It decides which date applies.")
        f.status = "upcoming" if (day(third[0]) - as_of).days <= 90 else "not_yet"
        return f
    if not met_low:
        f.status = "upcoming" if (lo_day - as_of).days <= 90 else "not_yet"
        f.threshold_date = lo_day.isoformat()
        return f
    f.status = "likely" if met_firm else "arguable"
    if not met_firm:
        f.points.append("The time threshold is met only on the less serious version of the charge.")
    if others or off["count"] > 1:
        f.status = "arguable"
        why = [f"{off['count']} offences are charged in this case"] * (off["count"] > 1) + ["other cases are pending"] * bool(others)
        f.points.append(f"{' and '.join(why).capitalize()}. {MULTI}")
    if others is None:
        f.status = "arguable"
        f.needs.append("Whether any other case is pending against this person. If none, the s.479(2) bar on multiple cases does not arise.")
    if (off["acts"] & set(SPECIAL_BAIL)) or (off["acts"] - {"IPC", "BNS"}):
        f.status = "arguable"
    f.points.append("The court may, after hearing the Public Prosecutor and giving written reasons, order longer detention (second proviso).")
    return f


def _default_bail(case, off, off_needs, date_needs, periods, as_of):
    filed, filed_on = tri(case.get("chargesheet_filed")), parse_date(case.get("chargesheet_date"))
    raw = case.get("chargesheet_date")
    if raw and not filed_on:
        return Finding("default_bail", "not_sure", "Charge sheet deadline", "BNSS s.187(3) / CrPC s.167(2)",
                       needs=[f"Charge sheet date '{raw}' cannot be read as a real date. Check the court's filing stamp."])
    if not periods:
        if filed is False:
            return Finding("default_bail", "not_sure", "Charge sheet not filed", "BNSS s.187(3) / CrPC s.167(2)", needs=list(date_needs))
        return None
    remand = parse_date(case.get("remand_date"))
    est = remand is None
    start = remand or periods[0][0] + timedelta(days=1)
    held = sum(max(0, (b - max(a, start)).days) for a, b in periods)
    severe, unk = off["certain"], off["unknown"]
    rule = "BNSS s.187(3)" if start >= date(2024, 7, 1) else "CrPC s.167(2) (arrest before 1 July 2024; now BNSS s.187(3))"
    f = Finding("default_bail", "likely", "Charge sheet not filed in time", rule + ": release if no charge sheet within 60 or 90 days of remand", release_on="bail")
    long_acts = off["acts"] & set(LONG_INVESTIGATION)
    short_ok = not unk and not off["possible"] and off["hi"] < 120
    limit = 90 if not short_ok else 60
    if filed_on or filed:
        if not filed_on:
            f.status, f.title = "not_sure", "Was the charge sheet filed in time?"
            f.needs.append("Date the charge sheet was filed. If it was late and bail was asked for before filing, the right to default bail may survive.")
            return f if held >= 60 else None
        took = (filed_on - start).days
        if took < limit or filed_on > as_of:
            return None
        f.status, f.title = "not_sure", "Charge sheet was filed late"
        f.steps.append(f"Remand {fmt(start)}, charge sheet {fmt(filed_on)}: {took} days, against a limit of {limit}.")
        f.needs.append("Whether an application for default bail was made before the charge sheet was filed. If so, the right survives; if not, it is normally lost.")
        return f
    if held < 60:
        return None
    f.steps.append(f"First remand {fmt(start)}" + (" (taken as the day after arrest; the real date is not recorded)" if est else "") + f": {held} days completed, counting the day of remand.")
    f.steps.append("Limit: 90 days for offences punishable with death, life, or ten years or more; 60 days for others.")
    f.steps.append("Highest charge: " + ("not fully known" if unk else "life or death" if severe else span(off["hi"]) + (", or life on one version" if off["possible"] else "")) + ".")
    f.threshold_date = (start + timedelta(days=limit)).isoformat()
    f.data = dict(start=start.isoformat(), held=held, limit=limit)
    if filed is None:
        f.status = "not_sure"
        f.needs.append("Whether a charge sheet has been filed, and on what date. If none has been filed, the deadline may already have passed.")
    else:
        f.needs.append("Confirm with the court today that no charge sheet has been filed. The right is normally lost if the charge sheet is filed before the application.")
        if held < limit:
            if severe:
                f.status = "upcoming"
            else:
                f.status = "not_sure" if unk else "arguable"
                f.needs += off_needs
                f.points.append("Between 60 and 90 days. For a maximum (not minimum) of ten years, Rakesh Kumar Paul v. State of Assam (2017) 15 SCC 67 applied the 60-day limit under the CrPC; High Courts are still settling whether the BNSS wording changes this.")
    if est and f.status == "likely" and held < limit + 3:
        f.status = "arguable"
        f.needs.append("The actual date of first remand, because the deadline passed only a few days ago.")
    if long_acts and f.status == "likely" and held < 180:
        f.status = "arguable"
    for a in sorted(long_acts):
        f.points.append(f"{LONG_INVESTIGATION[a]} can extend the time for investigation. Check whether it applies and whether an extension was ordered.")
    return f


def _bailable_route(off, off_needs, date_needs, periods, as_of):
    real = [r for r in off["rows"] if r.get("act") and not r.get("derived")]
    if off["unknown"] or not real or not all(r["bailable"] for r in real):
        return None
    f = Finding("bailable", "likely", "Every charge is a bailable offence", "BNSS s.478: bail is a right for bailable offences", release_on="bond", needs=list(date_needs))
    f.steps = [f"{r['label']}: bailable in the First Schedule." for r in real]
    if periods:
        held = (as_of - periods[0][0]).days
        f.steps.append(f"Held {held} days since arrest. " + ("After a week without furnishing bail, the court must presume the person is indigent and may release on a personal bond (Explanation to s.478(1))." if held > 7 else "Bail can be asked for at once."))
        f.data = dict(start=periods[0][0].isoformat(), held=held)
    else:
        f.status = "arguable"
    f.points.append("State amendments can change whether an offence is bailable. Check the local position, and whether bail was cancelled for breach.")
    return f


def _bail_granted(case, as_of, periods):
    raw = case.get("bail_granted_date")
    if not raw:
        return None
    rule = "Supreme Court, In Re Policy Strategy for Grant of Bail, SMWP (Crl.) 4/2021, order of 31 January 2023"
    d = parse_date(raw)
    if not d or d > as_of:
        return Finding("bail_granted", "not_sure", "Bail may already be granted", rule, needs=[f"Bail order date '{raw}' cannot be right. Check the bail order."])
    n = (as_of - d).days
    f = Finding("bail_granted", "likely" if n >= 7 else "upcoming", "Bail granted but still in jail", rule, release_on="bond", threshold_date=(d + timedelta(days=7)).isoformat(), data=dict(granted=d.isoformat(), held=n))
    f.steps = [f"Bail granted {fmt(d)}; still held {n} days later.", "After 7 days the jail superintendent must tell the District Legal Services Authority, and the court may be asked to relax the conditions."]
    f.needs = ["Why the person is still held: surety not furnished, another case, or the release order not received."]
    return f
