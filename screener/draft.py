"""Draft application (.docx) from fixed wording plus the checked facts. No AI writes any of this.

Page 1 is a checklist for the lawyer and is not for filing. Gaps are left as highlighted [brackets].
"""
import io, re
from datetime import date
from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_COLOR_INDEX
from docx.shared import Pt, Cm
from .engine import parse_date, fmt, span, screen, tri

DRAFTABLE = ("overdue", "likely", "arguable")


class CannotDraft(Exception):
    pass


def val(case, field, blank):
    v = str(case.get(field) or "").strip()
    if not v:
        return f"[{blank}]"
    if field.endswith("_date") and parse_date(v):
        v = fmt(parse_date(v))
    return f"[CONFIRM: {v}]" if field in (case.get("unconfirmed") or []) else v


def build(case, route=None, as_of=None):
    as_of = as_of or date.today()
    res = screen(case, as_of)
    f = next((x for x in res["findings"] if x["status"] in DRAFTABLE and (route is None or x["route"] == route)), None)
    if not f:
        raise CannotDraft("There is nothing to draft yet. Fill in what is missing first.")
    d = Document()
    st = d.styles["Normal"]
    st.font.name, st.font.size = "Times New Roman", Pt(12)
    st.paragraph_format.space_after = Pt(8)
    s = d.sections[0]
    s.left_margin = s.right_margin = Cm(3)
    s.header.paragraphs[0].text = "DRAFT FOR REVIEW BY A LAWYER. NOT FILED. NOT LEGAL ADVICE."
    s.header.paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.CENTER

    def para(text, style=None, align=None, bold=False):
        p = d.add_paragraph(style=style)
        for bit in re.split(r"(\[[^\]]+\])", text):
            if bit:
                r = p.add_run(bit)
                r.bold = bold
                if bit.startswith("["):
                    r.font.highlight_color = WD_COLOR_INDEX.YELLOW
        if align:
            p.alignment = align
        return p

    C = WD_ALIGN_PARAGRAPH.CENTER
    # ---- page 1: checklist ----
    d.add_heading("Checklist for the lawyer (remove before filing)", 1)
    para(f"{val(case, 'name', 'name of accused')}: {res['label'] if f is res['findings'][0] else f['title']}. Calculated as on {fmt(as_of)}.")
    para("Rule: " + f["rule"])
    for title, items in (("How this was calculated", f["steps"]), ("Still needed", f["needs"]), ("Legal points to decide", f["points"])):
        if items:
            d.add_heading(title, 2)
            for i in items:
                para(i, "List Bullet")
    srcs = sorted({l["source"] for r in res["offences"] for l in r["limbs"] if l["source"]})
    d.add_heading("Check before filing", 2)
    for i in ["Compare every date with the custody warrant and the court's order sheet.",
              "Read the current text of each section and every judgment cited here. Citations came from published reports, not certified copies.",
              *(f"Punishments taken from: {x}." for x in srcs),
              "Highlighted brackets are gaps. Fill or delete each one."]:
        para(i, "List Bullet")
    d.add_page_break()

    # ---- the application ----
    start = parse_date(case.get("arrest_date")) or parse_date(case.get("remand_date"))
    name, court = val(case, "name", "name of accused"), val(case, "court", "name of court")
    para(f"IN THE COURT OF {court.upper() if '[' not in court else court}", align=C, bold=True)
    para(f"Case No. {val(case, 'case_number', 'case number')}", align=C)
    para(f"FIR No. {val(case, 'fir_number', 'FIR number')}, Police Station {val(case, 'police_station', 'police station')}, District {val(case, 'district', 'district')}", align=C)
    para(f"Under sections {val(case, 'sections', 'sections')}", align=C)
    para("State of " + val(case, "state", "State"), align=C)
    para("versus", align=C)
    para(f"{name}, son/daughter/wife of {val(case, 'father_name', 'parent or spouse')}\nAt present in {val(case, 'prison', 'name of jail')}", align=C)
    pre = bool(start and start < date(2024, 7, 1))
    heads = {"s479": "APPLICATION UNDER SECTION 479 OF THE BHARATIYA NAGARIK SURAKSHA SANHITA, 2023 FOR RELEASE OF AN UNDERTRIAL PRISONER",
             "default_bail": "APPLICATION FOR DEFAULT BAIL UNDER " + ("SECTION 167(2) OF THE CODE OF CRIMINAL PROCEDURE, 1973" if pre else "SECTION 187(3) OF THE BHARATIYA NAGARIK SURAKSHA SANHITA, 2023"),
             "bailable": "APPLICATION FOR BAIL UNDER SECTION 478 OF THE BHARATIYA NAGARIK SURAKSHA SANHITA, 2023",
             "bail_granted": "APPLICATION TO RELAX BAIL CONDITIONS SO THAT THE APPLICANT CAN BE RELEASED"}
    para(heads[f["route"]], align=C, bold=True)
    para("Most respectfully submitted:")
    n = 0

    def num(text):
        nonlocal n
        n += 1
        para(f"{n}.  {text}")

    num(f"The applicant was arrested on {val(case, 'arrest_date', 'date of arrest')} and first remanded to custody on {val(case, 'remand_date', 'date of first remand')} in the above case.")
    dt = f["data"]
    if f["route"] == "s479":
        over = f["status"] == "overdue" or "maximum sentence" in f["title"] and f["release_on"] == "release"
        first = f["release_on"] == "bond"
        num("The offences alleged and the punishments for them are:")
        for r in res["offences"]:
            for l in r["limbs"]:
                para(f"{r['label']}: {l['offence'].rstrip('.')}. {l['punishment'].rstrip('.')}.", "List Bullet")
            if r.get("manual"):
                para(f"{r['label']}: [counsel to state the punishment, {r['role']}]", "List Bullet")
        if case.get("out_of_custody"):
            num(f"The applicant was out of custody for these periods, which are not counted: {case['out_of_custody']}.")
        num(f"As on {fmt(as_of)} the applicant has been in custody for {dt['gross_days']} days." + (f" After excluding {dt['delay_days']} days of delay attributed to the applicant, {dt['net_days']} days count." if dt["delay_days"] else ""))
        if over:
            num(f"The longest maximum sentence among these offences is {span(dt['max_months'])}. That period was completed on {fmt(date.fromisoformat(f['threshold_date']))}.")
            num("The third proviso to section 479(1) says that no such person shall in any case be detained during the period of investigation, inquiry or trial for more than the maximum period of imprisonment provided for the offence. Section 479(2) is expressly subject to this proviso. Continued detention has no authority in law.")
        else:
            part = "one-third" if first else "one-half"
            lowver = date.fromisoformat(f["threshold_date"]) > as_of or any("less serious version" in p for p in f["points"])
            mm = dt["max_months_low"] if lowver else dt["max_months"]
            num(f"The maximum sentence relied on is {span(mm)}" + (" [counsel to confirm which version of the offence the charge sheet supports]" if lowver else "") + f", and {part} of it is {span(mm / (3 if first else 2))}. The applicant has completed this period.")
            if first:
                num("The applicant is a first-time offender who has never been convicted of any offence. Under the first proviso to section 479(1) the applicant is to be released on bond on completing one-third of the maximum period.")
            else:
                num("Under section 479(1) a person who has undergone detention for one-half of the maximum period shall be released by the Court on bail.")
            if pre:
                num("Section 479 applies although this case began before 1 July 2024: Supreme Court, In Re: Inhuman Conditions in 1382 Prisons, W.P.(C) No. 406/2013, order dated 23 August 2024.")
            if any("479(2)" in p for p in f["points"]):
                num("On section 479(2): [counsel to settle]. It is submitted that the sub-section does not take away the Court's discretion once the period in sub-section (1) is complete. Reliance is placed on Leena Paulose v. Directorate of Enforcement, Bail Appl. No. 4657/2024 (Delhi High Court, 5 May 2026) [verify text]. In fairness, a contrary view was taken in K. Ramakrishna v. Assistant Director, Directorate of Enforcement, Crl.P. No. 9930/2024 (Karnataka High Court, 23 November 2024) [verify text].")
            if tri(case.get("other_cases")) is not False:
                num("Other cases pending against the applicant: [list each case and its status, or state that there are none].")
        num("The delay in the trial is not attributable to the applicant" + (" beyond the period already excluded above." if dt["delay_days"] else ".") + " [confirm from the order sheet]")
        prayer = ("release the applicant forthwith, having been detained for the maximum period of imprisonment" if over else f"release the applicant on {'bond' if first else 'bail'} under section 479 of the Bharatiya Nagarik Suraksha Sanhita, 2023")
    elif f["route"] == "default_bail":
        num(f"{dt['held']} days of custody were complete on {fmt(as_of)}, counting the day of remand. The time allowed for filing the charge sheet was {dt['limit']} days" + (" [counsel to confirm: 60 or 90 days]." if f["status"] == "arguable" else "."))
        num("To the applicant's knowledge no charge sheet has been filed. [confirm with the court on the day of filing]")
        num("On expiry of that period the applicant has an indefeasible right to be released on bail. The day of remand is included in the count: Enforcement Directorate v. Kapil Wadhawan, Supreme Court, 27 March 2023.")
        num("The applicant is prepared to and will furnish bail.")
        prayer = "release the applicant on default bail on such reasonable terms as the applicant can meet"
    elif f["route"] == "bailable":
        num(f"Every offence alleged ({val(case, 'sections', 'sections')}) is bailable under the First Schedule. Bail is a matter of right.")
        if dt.get("held", 0) > 7:
            num("The applicant has been unable to furnish bail within a week of arrest. By the Explanation to section 478(1) this is sufficient ground to presume that the applicant is indigent and to release the applicant on a personal bond without surety.")
        prayer = "release the applicant on a personal bond without surety"
    else:
        num(f"Bail was granted on {val(case, 'bail_granted_date', 'date of bail order')}. The applicant is still in custody {dt['held']} days later because [reason, for example unable to arrange a surety].")
        num("The Supreme Court, in In Re Policy Strategy for Grant of Bail, SMWP (Crl.) No. 4/2021, order dated 31 January 2023, directed that such cases be brought to notice after seven days and that courts consider whether the conditions need relaxation, including the requirement of a local surety.")
        prayer = "relax the conditions of bail and release the applicant on a personal bond"
    num("The applicant will attend every hearing and will abide by any condition the Court imposes.")
    para("PRAYER", align=C, bold=True)
    para(f"It is therefore prayed that this Court may be pleased to {prayer}, and pass any other order it considers just.")
    para("Place: [place]\nDate: [date]")
    para("Applicant, through counsel\n[name, enrolment number and signature of advocate]", align=WD_ALIGN_PARAGRAPH.RIGHT)
    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()
