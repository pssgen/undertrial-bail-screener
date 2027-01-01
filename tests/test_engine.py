"""Every expected date here was worked out by hand from the statute, not copied from the program's output."""
from datetime import date, timedelta
import itertools, pytest
from screener.engine import screen, parse_date, add_months, STATUSES

ASOF = date(2027, 1, 1)
BASE = dict(name="Test Person", sections="379 IPC", arrest_date="01/01/2026", remand_date="02/01/2026", chargesheet_filed="yes",
            chargesheet_date="20/02/2026", prior_conviction="no", other_cases="no", accused_delay_days="0")


def run(**kw):
    return screen({**BASE, **kw}, ASOF)


def f479(r):
    return next(f for f in r["findings"] if f["route"] == "s479")


def test_one_third_first_offender():
    # theft 3y -> 12 months -> reached exactly on the screening date
    r = run()
    assert r["status"] == "likely" and f479(r)["threshold_date"] == "2027-01-01" and f479(r)["release_on"] == "bond"


def test_one_day_short_is_upcoming():
    r = run(arrest_date="02/01/2026", remand_date="02/01/2026")
    assert r["status"] == "upcoming" and f479(r)["threshold_date"] == "2027-01-02"


def test_previous_convict_needs_half():
    r = run(prior_conviction="yes")           # 18 months -> 1 Jul 2027
    assert r["status"] == "not_yet" and f479(r)["threshold_date"] == "2027-07-01" and f479(r)["release_on"] == "bail"
    assert run(prior_conviction="yes", arrest_date="01/07/2025", remand_date="01/07/2025", chargesheet_date="01/08/2025")["status"] == "likely"


def test_conviction_unknown_between_third_and_half_says_what_is_needed():
    r = run(prior_conviction="", arrest_date="01/10/2025", remand_date="01/10/2025", chargesheet_date="01/11/2025")
    assert r["status"] == "not_sure" and any("ever convicted" in n for n in f479(r)["needs"])


def test_conviction_unknown_past_half_is_still_likely():
    assert run(prior_conviction="", arrest_date="01/06/2025", remand_date="01/06/2025", chargesheet_date="01/07/2025")["status"] == "likely"


def test_maximum_reached_beats_multiple_case_bar():
    r = run(arrest_date="01/01/2024", remand_date="01/01/2024", chargesheet_date="01/02/2024", other_cases="yes", sections="379, 411 IPC")
    assert r["status"] == "overdue" and "2027-01-01" == f479(r)["threshold_date"]


def test_several_offences_or_cases_go_to_a_lawyer_not_rejected():
    for kw in (dict(other_cases="yes"), dict(sections="379, 411 IPC")):
        r = run(**kw)
        assert r["status"] == "arguable" and any("479(2)" in p for p in f479(r)["points"])


def test_shared_liability_is_not_a_second_offence():
    assert run(sections="379/34 IPC")["status"] == "likely"


def test_life_offence_is_other_route_never_ineligible():
    r = run(sections="302 IPC")
    assert r["status"] == "other_route" and "Regular bail" in " ".join(f479(r)["points"])


def test_attempt_to_murder_depends_on_hurt():
    r = run(sections="307 IPC", arrest_date="01/01/2023", remand_date="01/01/2023", chargesheet_date="01/02/2023")  # 1/3 of 10y = 40 months
    assert r["status"] == "arguable" and any("different maximum" in p for p in f479(r)["points"])


def test_delay_and_time_out_of_custody_are_excluded():
    assert f479(run(accused_delay_days="30"))["threshold_date"] == "2027-01-31"
    r = run(out_of_custody="01/03/2026 to 31/03/2026")   # 30 days out
    assert f479(r)["threshold_date"] == "2027-01-31" and r["days_in_custody"] == 335


def test_governing_sentence_is_the_highest():
    r = run(sections="379, 380 IPC")                     # 7y / 3 = 28 months
    assert f479(r)["threshold_date"] == "2028-05-01"


def test_repeat_theft_tier_ignored_for_first_offender():
    kw = dict(sections="303(2) BNS")
    assert run(**kw)["status"] == "likely"               # 3y, not the 5y repeat-conviction tier
    assert run(**kw, prior_conviction="yes")["status"] != "likely"


def test_default_bail():
    kw = dict(arrest_date="01/11/2026", remand_date="02/11/2026", chargesheet_filed="no", chargesheet_date="")
    r = screen({**BASE, **kw}, date(2027, 1, 1))         # day 61 counting 2 Nov as day 1
    assert r["status"] == "likely" and r["findings"][0]["route"] == "default_bail"
    assert all(f["route"] != "default_bail" for f in screen({**BASE, **kw}, date(2026, 12, 31))["findings"])
    r = screen({**BASE, **kw, "sections": "302 IPC"}, date(2027, 1, 31))
    assert r["status"] == "likely"                       # 90 days done
    assert screen({**BASE, **kw, "sections": "302 IPC"}, date(2027, 1, 30))["status"] == "upcoming"


def test_ten_year_maximum_between_60_and_90_days_is_arguable():
    kw = dict(sections="399 IPC", arrest_date="01/11/2026", remand_date="02/11/2026", chargesheet_filed="no", chargesheet_date="")
    r = run(**kw)
    assert r["status"] == "arguable" and "Rakesh Kumar Paul" in " ".join(r["findings"][0]["points"])


def test_bailable_only():
    r = run(sections="323, 341 IPC", arrest_date="10/12/2026", remand_date="10/12/2026", chargesheet_date="")
    assert r["status"] == "likely" and r["findings"][0]["route"] == "bailable"


def test_bail_granted_but_held():
    assert run(bail_granted_date="01/12/2026", sections="302 IPC")["findings"][0]["route"] == "bail_granted"


def test_unknown_act_is_not_sure_until_lawyer_enters_maximum():
    r = run(sections="60 U.P. Excise Act")
    assert r["status"] == "not_sure" and any("not in the offence table" in n for n in f479(r)["needs"])
    r = run(sections="60 U.P. Excise Act", lawyer_max="60 U.P. Excise Act = 3y")
    assert r["status"] == "arguable" and f479(r)["threshold_date"] == "2027-01-01"


def test_conflicting_records_block_a_likely_flag():
    r = run(conflicts={"arrest_date": ["01/01/2026", "01/06/2026"]})
    assert r["status"] == "not_sure" and any("disagree" in n for n in r["findings"][0]["needs"])


def test_unconfirmed_ai_reading_is_never_likely():
    assert run(unconfirmed=["arrest_date"])["status"] == "arguable"


@pytest.mark.parametrize("kw", [dict(sections="302 IPC"), dict(sections="420 IPC"), dict(arrest_date="01/02/2026", remand_date="")])
def test_unconfirmed_ai_reading_is_never_a_negative_answer(kw):
    assert run(**kw)["status"] in ("other_route", "not_yet", "upcoming")
    r = run(**kw, unconfirmed=["sections"])
    assert r["status"] == "not_sure" and any("not yet confirmed" in n for n in r["findings"][0]["needs"])


@pytest.mark.parametrize("bad", ["31/02/2026", "??/01/2026", "2026", "05/2026", "01/01/2030"])
def test_unreadable_dates_are_not_sure(bad):
    r = run(arrest_date=bad, remand_date="")
    assert r["status"] == "not_sure" and r["findings"][0]["needs"]


def test_missing_data_never_gives_a_negative_answer():
    """Blank out every combination of fields: the answer must say what is needed, or already be a positive flag."""
    fields = ["sections", "arrest_date", "remand_date", "chargesheet_filed", "chargesheet_date", "prior_conviction", "other_cases", "accused_delay_days"]
    full = {**BASE, "arrest_date": "01/10/2025", "remand_date": "01/10/2025", "chargesheet_date": "01/11/2025"}
    for n in range(1, len(fields) + 1):
        for blank in itertools.combinations(fields, n):
            r = screen({**full, **dict.fromkeys(blank, "")}, ASOF)
            assert r["status"] in ("likely", "arguable", "not_sure"), blank
            if r["status"] == "not_sure":
                assert any(f["needs"] for f in r["findings"]), blank


def test_word_ineligible_never_appears():
    for s in ("302 IPC", "379 IPC", "", "99 Foo Act"):
        assert "ineligible" not in str(run(sections=s)).lower() and "not eligible" not in str(run(sections=s)).lower()


def test_calculation_is_always_shown():
    for s in ("379 IPC", "420 IPC", "302 IPC"):
        f = f479(run(sections=s))
        assert f["rule"] and len(f["steps"]) >= 2


def test_dates():
    assert parse_date("5th March 2024") == parse_date("05.03.24") == parse_date("2024-03-05") == date(2024, 3, 5)
    assert parse_date("03/04/2024") == date(2024, 4, 3)   # day first
    assert add_months(date(2024, 1, 31), 1) == date(2024, 2, 29)
    assert add_months(date(2024, 12, 31), 2) == date(2025, 2, 28)
