import io, json, pathlib, threading, urllib.error, urllib.request
from datetime import date
from http.server import ThreadingHTTPServer
import docx, pytest
from screener import draft, extract, providers, server
from screener.extract import Accused, ChargeSheet, Fact
from screener.store import Store, read_register

ROOT = pathlib.Path(__file__).resolve().parent.parent
ASOF = date(2027, 1, 1)
F = lambda v=None, q=None: Fact(value=v, quote=q if q else v)
SHEET = (ROOT / "samples/chargesheet.txt").read_bytes()


def sheet(accused=None, **kw):
    a = dict(name=F("Ravi Testwala"), father_name=F("Gopal Testwala"), arrest_date=F("10/08/2025", "Date of arrest: 10/08/2025"),
             remand_date=F("11/08/2025"), bail_granted_date=F(), prior_conviction=F("no", "Previous convictions: Nil"), other_cases=F("no", "Other cases pending: None found"))
    a.update(accused or {})
    d = dict(fir_number=F("412/2025"), fir_date=F("08/08/2025"), police_station=F("Kalpanapur"), district=F("Example Nagar"), court=F(), case_number=F(),
             sections=F("303(2), 317(2) BNS"), chargesheet_date=F("29/09/2025"), accused=[Accused(**a)], unclear=[])
    return ChargeSheet(**{**d, **kw})


def cases(cs):
    pages, bad = extract.document_text("x.txt", SHEET)
    return extract.to_cases(cs, pages, bad, dict(label="A paper or file you hold"))


def text(blob):
    return "\n".join(p.text for p in docx.Document(io.BytesIO(blob)).paragraphs)


# ---- AI reader ----
def test_good_reading_is_kept_but_unconfirmed():
    c = cases(sheet())[0]
    assert c["arrest_date"] == "10/08/2025" and {"arrest_date", "sections", "prior_conviction"} <= set(c["unconfirmed"])
    assert server.screen(c, ASOF)["status"] in ("arguable", "not_sure")


def test_invented_quote_is_dropped():
    c = cases(sheet(dict(arrest_date=F("01/01/2020", "arrested on 01/01/2020"))))[0]
    assert c["arrest_date"] == "" and c["evidence"]["arrest_date"]["rejected"] == "01/01/2020"


def test_value_that_differs_from_its_quote_is_dropped():
    assert cases(sheet(dict(arrest_date=F("10/08/2020", "Date of arrest: 10/08/2025"))))[0]["arrest_date"] == ""


def test_smudged_date_is_dropped():
    assert cases(sheet(dict(arrest_date=F("1?/08/2025"))))[0]["arrest_date"] == ""


def test_fir_sections_mistaken_for_charge_are_pointed_out():
    c = cases(sheet(sections=F("303(2), 331(4) BNS")))[0]
    assert any("317(2) BNS" in n for n in c["reader_notes"]) and "317(2) BNS" in c["evidence"]["sections"]["problem"]


# ---- register and joining records ----
def store(tmp_path):
    return Store(tmp_path / "cases.json")


def test_sample_register(tmp_path):
    s = store(tmp_path)
    found, ignored = read_register((ROOT / "samples/register.csv").read_bytes())
    for c in found:
        s.add(c)
    got = {r["case"]["name"]: r["result"]["status"] for r in server.summary(s, ASOF)}
    assert not ignored and len(got) == 15 and got == {
        "Asha Testwal": "overdue", "Bilal Namuna": "likely", "Chitra Udaharan": "likely", "Esther Sampleson": "likely", "Farid Misaal": "likely",
        "Lata Exampleben": "likely", "Ravi Testwala": "likely", "Deepak Kalpanik": "arguable", "Harish Nakli": "not_sure", "Imran Placeholder": "not_sure",
        "Jaya Testkumari": "not_sure", "Nasreen Specimen": "not_sure", "Kamal Farzi": "upcoming", "Manoj Trialpal": "not_yet", "Gita Dummyrao": "other_route"}


def test_charge_sheet_joins_register_and_disagreement_is_shown(tmp_path):
    s = store(tmp_path)
    for c in read_register((ROOT / "samples/register.csv").read_bytes())[0]:
        s.add(c)
    cid, joined = s.add(cases(sheet())[0])       # register says 303(2) only
    c = s.cases[cid]
    assert joined and set(c["conflicts"]) == {"sections"} and c["sections"] == "303(2) BNS"
    assert server.screen(c, ASOF)["status"] == "not_sure"
    s.edit(cid, {"sections": "303(2), 317(2) BNS"})
    assert not c["conflicts"] and server.screen(c, ASOF)["status"] == "arguable"   # two offences


def test_same_name_different_fir_is_not_joined(tmp_path):
    s = store(tmp_path)
    a = dict(name="A B", fir_number="1/2025", police_station="X")
    assert not s.add(dict(a))[1] and not s.add({**a, "fir_number": "2/2025"})[1] and not s.add({**a, "police_station": ""})[1] and s.add(dict(a))[1]


def test_unknown_columns_are_reported():
    assert read_register(b"Name,Date of arrest,Shoe size\nA,1/1/2025,9\n")[1] == ["Shoe size"]


# ---- drafts ----
def sample(name):
    return next(c for c in read_register((ROOT / "samples/register.csv").read_bytes())[0] if c["name"] == name)


@pytest.mark.parametrize("name,route,must", [
    ("Asha Testwal", "s479", ["third proviso", "forthwith"]),
    ("Bilal Namuna", "s479", ["first-time offender", "one-third of it is 1 year", "on bond"]),
    ("Chitra Udaharan", "s479", ["one-half of it is 3 years 6 months", "45 days of delay", "23 August 2024"]),
    ("Deepak Kalpanik", "s479", ["On section 479(2)", "K. Ramakrishna", "Leena Paulose"]),
    ("Esther Sampleson", "default_bail", ["SECTION 187(3)", "72 days of custody", "[confirm with the court"]),
    ("Farid Misaal", "bailable", ["matter of right", "indigent"]),
    ("Lata Exampleben", "bail_granted", ["18 Nov 2026", "local surety"]),
])
def test_draft(name, route, must):
    t = text(draft.build(sample(name), route, ASOF))
    for m in must + ["Checklist for the lawyer", "PRAYER", name]:
        assert m in t, m


def test_draft_header_says_draft():
    d = docx.Document(io.BytesIO(draft.build(sample("Bilal Namuna"), None, ASOF)))
    assert "DRAFT FOR REVIEW BY A LAWYER" in d.sections[0].header.paragraphs[0].text


def test_second_time_offender_is_never_called_first_time():
    assert "first-time offender" not in text(draft.build(sample("Chitra Udaharan"), None, ASOF)).split("IN THE COURT")[1]


def test_unconfirmed_facts_are_marked_in_draft():
    c = {**sample("Bilal Namuna"), "unconfirmed": ["arrest_date"]}
    assert "[CONFIRM: 10 Oct 2025]" in text(draft.build(c, None, ASOF))


@pytest.mark.parametrize("name", ["Jaya Testkumari", "Gita Dummyrao", "Kamal Farzi"])
def test_no_draft_without_a_flag(name):
    with pytest.raises(draft.CannotDraft):
        draft.build(sample(name), None, ASOF)


# ---- server ----
@pytest.fixture
def url(tmp_path):
    srv = ThreadingHTTPServer(("127.0.0.1", 0), None)
    srv.RequestHandlerClass = server.make_handler(store(tmp_path), srv.server_port, providers.Settings(tmp_path / 'settings.json'))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_port}"
    srv.shutdown()


def call(url, data=None, **h):
    try:
        with urllib.request.urlopen(urllib.request.Request(url, data, h)) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


def test_server_round_trip(url):
    ok = {"X-Screener": "1"}
    assert call(url + "/")[0] == 200
    assert call(url + "/api/register", (ROOT / "samples/register.csv").read_bytes(), **ok)[0] == 200
    d = json.loads(call(url + "/api/cases?as_of=2027-01-01")[1])
    assert len(d["cases"]) == 15 and d["cases"][0]["case"]["name"] == "Asha Testwal"
    cid = d["cases"][0]["case"]["id"]
    assert call(f"{url}/api/cases/{cid}/draft?as_of=2027-01-01")[1][:2] == b"PK"
    assert b"Asha Testwal" in call(url + "/api/worklist.csv")[1]


def test_server_refuses_other_sites_and_paths_outside(url):
    assert call(url + "/api/cases", b"{}")[0] == 403
    assert call(url + "/api/cases", Host="evil.example")[0] == 403
    for p in ("/../server.py", "/..%2fserver.py", "/../../case-data/settings.json"):
        assert call(url + p)[0] == 404


def test_reading_without_a_provider_explains_what_to_do(url):
    code, body = call(url + "/api/document?name=a.txt", b"Some order text that is long enough", **{"X-Screener": "1"})
    assert code == 400 and b"Settings" in body


def test_spreadsheet_formula_is_defused():
    assert server.safe_csv("=HYPERLINK(1)") == "'=HYPERLINK(1)" and server.safe_csv("") == ""


def test_section_scan_stays_fast_on_a_long_document():
    import time
    t = time.perf_counter()
    extract.other_sections("379 IPC", ["1, 2, 3, 4/5/6 and 7 8 9 " * 50 + "\n"] * 200)
    assert time.perf_counter() - t < 2


def test_edit_records_who_said_so(tmp_path):
    s = store(tmp_path)
    cid, _ = s.add(cases(sheet())[0])
    s.edit(cid, {"arrest_date": "10/08/2025", "prior_conviction": "yes"})
    ev = s.cases[cid]["evidence"]
    assert ev["arrest_date"]["confirmed"] and "10/08/2025" in ev["arrest_date"]["quote"]
    assert ev["prior_conviction"]["source"] == "Entered by you" and "arrest_date" not in s.cases[cid]["unconfirmed"]


def test_evidence_stays_with_the_value_it_supports(tmp_path):
    s = store(tmp_path)
    cid, _ = s.add(dict(name="Ravi Testwala", sections="303(2) BNS"))
    s.edit(cid, {"sections": "303(2) BNS"})
    s.add(cases(sheet())[0], cid)
    assert s.cases[cid]["evidence"]["sections"]["source"] == "Entered by you" and s.cases[cid]["conflicts"]["sections"]


def test_two_copies_share_saved_cases_instead_of_overwriting(tmp_path):
    a, b = store(tmp_path), store(tmp_path)
    a.add(dict(name="First"))
    a.save()
    b.refresh()
    b.add(dict(name="Second"))
    b.save()
    a.refresh()
    assert {c["name"] for c in a.cases.values()} == {"First", "Second"}


def test_a_port_in_use_is_refused():
    one = server.Server(("127.0.0.1", 0), None)
    try:
        with pytest.raises(OSError):
            server.Server(("127.0.0.1", one.server_port), None)
    finally:
        one.server_close()


def test_large_register_stays_quick(tmp_path):
    import time
    s = store(tmp_path)
    rows = ["name,fir_number,police_station,sections,arrest_date,prior_conviction"] + [f"Person {i},{i}/2025,Kalpanapur,379 IPC,{1 + i % 28:02d}/03/2025,no" for i in range(5000)]
    t = time.perf_counter()
    for c in read_register("\n".join(rows).encode())[0]:
        s.add(c)
    first = server.case_list(s, ASOF)
    assert time.perf_counter() - t < 12 and first["total"] == 5000 and len(first["cases"]) == server.PAGE
    t = time.perf_counter()
    again = server.case_list(s, ASOF, page=2)
    assert time.perf_counter() - t < .5 and again["cases"][0] != first["cases"][0]
    cid = first["cases"][0]["case"]["id"]
    s.edit(cid, {"sections": "302 IPC"})
    assert "other_route" in [f["status"] for f in server.screened(s, cid, ASOF)[1]["findings"]]   # an edit is never hidden by the cache
