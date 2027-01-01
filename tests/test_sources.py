"""Search and eCourts page reading. All names and cases are invented; nothing here uses the network."""
import json, pathlib
from datetime import date
import duckdb, pytest
from screener import extract, search, server

ROOT = pathlib.Path(__file__).resolve().parent.parent
PAGE = (ROOT / "samples/ecourts-page.txt").read_bytes()
SRC = search.SOURCES["ecourts"]
Y = date.today().year


@pytest.fixture
def records(tmp_path, monkeypatch):
    """A tiny local copy of the two open datasets."""
    rows = [
        (f"BA/12/{Y} of RAVI TESTWALA Vs STATE OF EXAMPLE", "EXHC010000122026", "ALLOWED", None),
        (f"BA/12/{Y} of RAVI TESTWALA Vs STATE OF EXAMPLE", "EXHC010000122026", "", None),
        (f"CS(OS)/9/{Y} of RAVI TESTWALA Vs SOMEONE LTD", "EXHC010000092026", "", None),
        (f"CRL.A/3/{Y} of RAVI TESTWALA (JUVENILE) Vs STATE", "EXHC010000032026", "", None),
        (f"CRL.A/4/{Y} of RAVIKANT TESTWALA Vs STATE", "EXHC010000042026", "", None),
        (f"CRL.A/5/{Y} of RAVI TESTWALA Vs STATE", "EXHC010000052026", "", True),
    ]
    hc = tmp_path / "metadata/parquet/year=x/court=7_26/bench=b"
    hc.mkdir(parents=True)
    c = duckdb.connect()
    c.execute("create table t(title text, cnr text, disposal_nature text, withheld boolean)")
    c.executemany("insert into t values (?,?,?,?)", rows)
    f = hc / "metadata.parquet"
    c.execute(f"copy (select *, '7~26' court_code, 'J. EXAMPLE' judge, timestamp '{Y}-01-01' decision_date, '01-01-{Y}' date_of_registration, null case_id from t) to '{f.as_posix()}' (format parquet)")
    monkeypatch.setattr(search, "HC", tmp_path.as_posix() + "/")
    monkeypatch.setattr(search, "SC", tmp_path.as_posix() + "/")
    monkeypatch.setattr(search, "_files", lambda base, y, d: [f.relative_to(tmp_path).as_posix()] if y == Y else [])
    monkeypatch.setattr(search, "_conn", duckdb.connect())


def test_name_search_keeps_criminal_cases_and_protects_children(records):
    r = search.run("hc", "name", "ravi testwala", "7_26")
    assert [x["cnr"] for x in r["results"]] == ["EXHC010000122026"]      # orders grouped; RAVIKANT is a different name
    assert r["left_out"] == dict(not_criminal=1, protected=1)            # the withheld order is not even counted
    x = r["results"][0]
    assert len(x["orders"]) == 2 and x["url"].startswith("https://") and x["retrieved"] == date.today().isoformat()


def test_case_number_and_cnr(records):
    assert search.run("hc", "case", f"BA 12/{Y}")["results"][0]["first_party"] == "RAVI TESTWALA"
    assert search.run("hc", "case", f"2/{Y}")["results"] == []
    assert len(search.run("hc", "cnr", "EXHC01-000012-2026")["results"]) == 1


def test_twelve_months_is_rolling_not_the_calendar_year(monkeypatch):
    class Day(date):
        @classmethod
        def today(cls): return cls(2027, 1, 1)
    monkeypatch.setattr(search, "date", Day)
    years = []
    monkeypatch.setattr(search, "_files", lambda b, y, d: years.append(y) or [])
    assert "01 Jan 2026 to 01 Jan 2027" in search.run("hc", "name", "ravi testwala", "", 1)["searched"] and years == [2026, 2027]


def many(monkeypatch, query):
    monkeypatch.setattr(search, "_files", lambda b, y, d: [f"/court={c}/x.parquet" for c in search.COURTS] if y == Y else [])
    monkeypatch.setattr(search, "_query", query)


def test_one_failed_court_is_named_and_the_rest_kept(monkeypatch):
    def query(files, where, params, cols, job):
        if "/court=27_1/" in files[0]:
            raise search.SearchError("down")
        return [dict(title="BA/1/2026 of RAVI TESTWALA Vs STATE", cnr="C" + files[0])] if "/court=7_26/" in files[0] else []
    many(monkeypatch, query)
    r = search.run("hc", "name", "ravi testwala")
    assert r["failed"] == ["Bombay"] and r["results"][0]["court"] == "Delhi High Court" and "24 of 25" in r["searched"]


def test_progress_and_stop_keep_what_was_found(monkeypatch):
    seen = []

    def query(files, where, params, cols, job):
        seen.append(search.progress("j1"))
        if len(seen) == 3:
            search.cancel("j1")
        return []
    many(monkeypatch, query)
    r = search.run("hc", "name", "ravi testwala", job="j1")
    assert r["stopped"] and len(seen) == 3 and seen[2]["done"] == 2 and seen[2]["total"] == 25 and "3 of 25" in r["searched"] and not search.JOBS


def test_files_without_a_withheld_column_use_the_published_list(tmp_path, monkeypatch):
    monkeypatch.setattr(search, "HC", tmp_path.as_posix() + "/")
    monkeypatch.setattr(search, "_conn", duckdb.connect())
    (tmp_path / "metadata/withheld").mkdir(parents=True)
    c = duckdb.connect()
    c.execute(f"copy (select 'B' cnr) to '{(tmp_path / 'metadata/withheld/withheld.parquet').as_posix()}' (format parquet)")
    f = (tmp_path / "old.parquet").as_posix()
    c.execute(f"copy (select unnest(['A','B']) cnr, 'x' title) to '{f}' (format parquet)")
    assert search._query([f], "{withheld}", [], "cnr", dict(cancel=False)) == [dict(cnr="A")]


@pytest.mark.parametrize("by,q,say", [("name", "a", "three letters"), ("case", "4657", "year"), ("cnr", "123", "16"), ("fir", "1/2025", "official pages")])
def test_bad_queries_are_explained(by, q, say):
    with pytest.raises(search.SearchError, match=say):
        search.terms(by, q)


def test_query_text_cannot_become_sql_or_regex(records):
    assert search.run("hc", "name", "ravi' or 1=1 -- nobody .*")["results"] == []


def test_confirmed_record_becomes_a_case_and_flags_a_grant(records):
    c = search.as_case("Ravi Testwala", search.run("hc", "name", "ravi testwala")["results"])
    assert c["records"][0]["cnr"] and "ALLOWED" in c["reader_notes"][0] and c["evidence"]["name"]["url"]
    assert not c.get("bail_granted_date") and "first_party" not in c["records"][0]
    assert server.screen(c, date(2027, 1, 1))["status"] == "not_sure"


# ---- pages the user copies back ----
def test_ecourts_page_asks_which_accused_then_reads_without_ai():
    with pytest.raises(extract.Choose) as e:
        extract.read("pasted.txt", PAGE, None, SRC)
    assert e.value.names == ["Ravi Testwala", "Sunil Namunewala"]
    c = extract.read("pasted.txt", PAGE, None, SRC, "Ravi Testwala")[0]
    assert (c["fir_number"], c["police_station"], c["case_number"], c["court"]) == ("412/2025", "Kalpanapur", "CC 377/2025", "2-Chief Judicial Magistrate")
    from screener.law import parse_sections
    assert parse_sections(c["sections"]) == ([("BNS", "303(2)"), ("BNS", "317(2)")], [])
    r = c["records"][0]
    assert r["cnr"] == "EXAM010051202025" and r["outcome"] == "Evidence" and r["next_hearing"] == "2027-01-18" and r["registered"] == "2025-09-30"
    assert c["evidence"]["sections"]["url"] == SRC["url"] and c["evidence"]["sections"]["date"] and "sections" in c["unconfirmed"]
    assert "chargesheet_date" not in c and any("29 Sep 2025" in n for n in c["reader_notes"])


def test_saved_html_page_reads_the_same():
    rows = "".join("<tr>" + "".join(f"<td>{x}</td>" for x in line.split("\t")) + "</tr>" for line in PAGE.decode().splitlines())
    c = extract.read("case.html", f"<script>var x='CNR'</script><table>{rows}</table>".encode(), None, SRC, "Ravi Testwala")[0]
    assert c["fir_number"] == "412/2025" and "303(2)" in c["sections"]


def test_bail_application_page_takes_the_petitioner():
    t = "CNR Number\tEXHC010000122026\nFiling Number\t1/2026\nPetitioner and Advocate\n1) Ravi Testwala\nAdvocate - X\nRespondent and Advocate\n1) State of Example\n"
    assert extract.read("a.txt", t.encode(), None, SRC)[0]["name"] == "Ravi Testwala"


def test_juvenile_case_is_refused():
    with pytest.raises(extract.ReadError, match="Juvenile"):
        extract.read("a.txt", b"Principal Magistrate, Juvenile Justice Board\n" + PAGE, None, SRC)
