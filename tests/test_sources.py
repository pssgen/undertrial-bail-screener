"""Search and eCourts page reading. All names and cases are invented; nothing here uses the network."""
import json, pathlib, re
from datetime import date
import duckdb, pytest
from screener import browse, extract, records as rec, search, server

ROOT = pathlib.Path(__file__).resolve().parent.parent
PAGE = (ROOT / "samples/ecourts-page.txt").read_bytes()
SRC = search.SOURCES["ecourts"]
Y = date.today().year


@pytest.fixture(autouse=True)
def own_cache(tmp_path, monkeypatch):
    """Every test gets an empty cache folder and its own list of withheld orders; no network."""
    monkeypatch.setattr(rec, "CACHE", tmp_path / "cache")
    (tmp_path / "metadata/withheld").mkdir(parents=True)
    duckdb.connect().execute(f"copy (select 'B' cnr) to '{(tmp_path / 'metadata/withheld/withheld.parquet').as_posix()}' (format parquet)")
    monkeypatch.setattr(rec, "HC", tmp_path.as_posix() + "/")
    monkeypatch.setattr(rec, "SC", tmp_path.as_posix() + "/")
    monkeypatch.setattr(rec, "_conn", duckdb.connect())
    search._recent.clear()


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
    monkeypatch.setattr(rec, "listing", lambda base, y: [(f.relative_to(tmp_path).as_posix(), "v1")] if y == Y else [])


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
    monkeypatch.setattr(rec, "listing", lambda b, y: years.append(y) or [])
    assert "01 Jan 2026 to 01 Jan 2027" in search.run("hc", "name", "ravi testwala", "", 1)["searched"] and years == [2027, 2026]   # newest first


def many(monkeypatch, query):
    monkeypatch.setattr(rec, "listing", lambda b, y: [(f"/court={c}/x.parquet", "v1") for c in search.COURTS] if y == Y else [])
    monkeypatch.setattr(search, "query", query)


def test_one_failed_court_is_named_and_the_rest_kept(monkeypatch):
    def query(files, where, params, cols, job):
        if "/court=27_1/" in files[0][1]:
            raise search.SearchError("down")
        return [dict(title="BA/1/2026 of RAVI TESTWALA Vs STATE", cnr="C1")] if "/court=7_26/" in files[0][1] else []
    many(monkeypatch, query)
    r = search.run("hc", "name", "ravi testwala")
    assert r["failed"] == ["Bombay"] and r["results"][0]["court"] == "Delhi High Court" and "24 of 25" in r["searched"]


def test_progress_and_stop_keep_what_was_found(monkeypatch):
    seen = []

    def query(files, where, params, cols, job):
        seen.append(search.progress("j1"))
        if len(seen) == 3:
            search.cancel("j1")
        return [dict(title="BA/1/2026 of RAVI TESTWALA Vs STATE", cnr="C1")]
    many(monkeypatch, query)
    r = search.run("hc", "name", "ravi testwala", job="j1")
    assert r["stopped"] and 3 <= len(seen) <= 6 and seen[0]["total"] == 25 and "of 25" in r["searched"] and not search.JOBS   # at most the calls already under way finish
    assert r["results"] and any(x["results"] for x in seen + [dict(results=r["results"])])


def old_file(tmp_path, name="old.parquet", rows="select unnest(['A','B']) cnr, 'x' title"):
    duckdb.connect().execute(f"copy ({rows}) to '{(tmp_path / name).as_posix()}' (format parquet)")
    return (rec.HC, name)


def test_files_without_a_withheld_column_use_the_published_list(tmp_path):
    f = old_file(tmp_path)
    assert search.query([(*f, "v1")], "true", [], "cnr", search.new_job("")) == [dict(cnr="A")]


def test_nothing_is_shown_when_the_withheld_list_cannot_be_checked(tmp_path):
    f = old_file(tmp_path)
    (tmp_path / "metadata/withheld/withheld.parquet").unlink()
    with pytest.raises(search.SearchError):
        search.query([(*f, "v1")], "true", [], "cnr", search.new_job(""))


def test_cache_reuses_a_file_until_it_changes_and_stays_within_its_limit(tmp_path, monkeypatch):
    base, name = old_file(tmp_path)
    one = rec.copy(base, name, "v1")
    (tmp_path / name).unlink()
    assert rec.copy(base, name, "v1") == one                      # read from this computer
    old_file(tmp_path)
    monkeypatch.setattr(rec, "LIMIT", 1)
    two = rec.copy(base, name, "v2")
    assert two != one and not pathlib.Path(one).exists() and pathlib.Path(two).exists()


def test_cache_never_keeps_the_order_text(tmp_path):
    f = old_file(tmp_path, "big.parquet", "select 'A' cnr, 'x' title, 'home address' raw_html, 'text' description")
    cols = [d[0] for d in duckdb.connect().execute(f"describe select * from '{rec.copy(*f, 'v1')}'").fetchall()]
    assert set(cols) == {*rec.COLUMNS, "flagged"}


# ---- browse by state ----
def test_browse_lists_criminal_cases_newest_first_and_pages(tmp_path, monkeypatch):
    import datetime as dt
    rows = [f"('BAIL APPLN./{i}/2026 of PERSON {chr(65 + i % 26)}{chr(65 + i // 26)}A Vs STATE', 'C{i}', timestamp '2026-12-{1 + i % 28:02d}')" for i in range(60)]
    rows += ["('W.P.(C)/1/2026 of SOMEONE Vs STATE', 'W1', timestamp '2026-12-05')", "('CRL.A./2/2026 of Y Vs STATE AND PROSECUTRIX', 'P1', timestamp '2026-12-05')",
             "('CRL.A./3/2026 of OLD CASE Vs STATE', 'O1', timestamp '2026-10-05')", "('CRL.A./4/2026 of NEW CASE Vs STATE AND SEEMA KALPANIK', 'N1', timestamp '2026-12-31')"]
    (tmp_path / "court=7_26").mkdir()
    duckdb.connect().execute(f"copy (select * from (values {','.join(rows)}) t(title, cnr, decision_date)) to '{(tmp_path / 'court=7_26/a.parquet').as_posix()}' (format parquet)")
    monkeypatch.setattr(rec, "listing", lambda b, y: [("x/court=7_26/a.parquet".replace("x/", ""), "v1")] if y == 2026 else [])
    monkeypatch.setattr(browse, "STATES", {"Delhi": ("7_26", "", "")})
    monkeypatch.setattr(rec, "listing", lambda b, y: [("./court=7_26/a.parquet", "v1")] if y == 2026 else [])
    r = browse.run("Delhi", "2026-12-01", "2026-12-31")
    assert (r["total"], r["pages"], r["hidden"]) == (61, 3, 1) and r["results"][0]["cnr"] == "N1"
    assert r["results"][0]["second_party"] == "STATE and another" and "SEEMA" not in json.dumps(r)
    seen = [x["cnr"] for p in (1, 2, 3) for x in browse.run("Delhi", "2026-12-01", "2026-12-31", page=p)["results"]]
    assert len(seen) == len(set(seen)) == 61
    assert browse.run("Delhi", "2026-12-01", "2026-12-31", True)["total"] == 60


# Case types that really occur in each court's 2026 records: (court, type, is it criminal, is it bail)
@pytest.mark.parametrize("court,kind,criminal,bail", [
    ("9_13", "ABAIL", 1, 1), ("9_13", "BAIL", 1, 1), ("9_13", "NABAIL", 1, 1), ("9_13", "JAPL", 1, 0), ("9_13", "WRIC", 0, 0), ("9_13", "A227", 0, 0), ("9_13", "A482", 1, 0),
    ("32_4", "Bail Appl.", 1, 1), ("32_4", "Crl.MC", 1, 0), ("32_4", "OP(Crl.)", 1, 0), ("32_4", "WP(Crl.)", 1, 0), ("32_4", "WP(C)", 0, 0), ("32_4", "CRP", 0, 0),
    ("27_1", "BA", 1, 1), ("27_1", "ABA", 1, 1), ("27_1", "CRMAB", 1, 1), ("27_1", "CRA", 0, 0), ("19_16", "CRM (NDPS)", 1, 1), ("19_16", "WPA(H)", 1, 0), ("19_16", "WPA", 0, 0),
    ("21_11", "ABLAPL", 1, 1), ("21_11", "JCRLA", 1, 0), ("5_15", "CRJA", 1, 0), ("3_22", "CR", 0, 0), ("3_22", "CRM-M", 1, 0), ("7_26", "W.P.(CRL)", 1, 0), ("18_6", "AB", 1, 1),
])
def test_case_types(court, kind, criminal, bail):
    b, other = browse.TYPES[court]
    hit = lambda *p: any(x and re.match(rf"\s*({x})", f"{kind}/1/2026 of A Vs B", re.I) for x in p)
    assert hit(b, other) == bool(criminal) and hit(b) == bool(bail)


@pytest.mark.parametrize("before,now,missing", [(3650, 2, True), (100, 8, False), (0, 0, False)])
def test_thin_data_is_told_apart_from_a_small_court(tmp_path, monkeypatch, before, now, missing):
    (tmp_path / "court=7_26").mkdir()
    for y, n in ((2025, before), (2026, now)):
        duckdb.connect().execute(f"copy (select 'W.P.(C)/' || i || '/2026 of A Vs B' title, 'K' || i cnr, timestamp '{y}-12-10' decision_date from range({n}) t(i)) to '{(tmp_path / f'court=7_26/{y}.parquet').as_posix()}' (format parquet)")
    monkeypatch.setattr(rec, "listing", lambda b, y: [(f"./court=7_26/{y}.parquet", "v1")] if y in (2025, 2026) else [])
    r = browse.run("Delhi", "2026-12-01", "2026-12-30")
    assert r["total"] == 0 and r["found"] == now and (r["usual"] > 0) == missing


def test_browse_explains_what_it_cannot_do():
    for args, say in ((("Atlantis", "2026-12-01", "2026-12-31"), "Choose a state"), (("Delhi", "", ""), "both dates"), (("Delhi", "2026-12-31", "2026-12-01"), "before"),
                      (("Delhi", "2024-01-01", "2026-12-01"), "one year"), (("Bihar", "2026-12-01", "2026-12-31", True), "cannot be picked out")):
        with pytest.raises(search.SearchError, match=say):
            browse.run(*args)


def test_every_state_has_a_court_with_case_types():
    assert len(browse.STATES) == 36 and {c for c, _, _ in browse.STATES.values()} == set(search.COURTS) == set(browse.TYPES)


@pytest.mark.parametrize("party,want", [("STATE OF KERALA AND SEEMA K", "STATE OF KERALA and another"), ("STATE NCT OF DELHI & ANR.", "STATE NCT OF DELHI & ANR."),
                                        ("UNION TERRITORY OF JAMMU AND KASHMIR", "UNION TERRITORY OF JAMMU AND KASHMIR"), ("RAVI AND SUNIL", "RAVI AND SUNIL")])
def test_private_party_beside_the_state_is_hidden(party, want):
    assert search.hide_private(party) == want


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
