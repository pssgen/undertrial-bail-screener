import pytest
from screener.law import parse_sections, lookup, TABLES


@pytest.mark.parametrize("text,want", [
    ("u/s 379/34 IPC", [("IPC", "379"), ("IPC", "34")]),
    ("303(2), 317(2) BNS", [("BNS", "303(2)"), ("BNS", "317(2)")]),
    ("457, 380, 411 IPC and 25(1B)(a) Arms Act", [("IPC", "457"), ("IPC", "380"), ("IPC", "411"), ("ARMS", "25(1B)(a)")]),
    ("Section 25 (1-B)(a) of the Arms Act, 1959", [("ARMS", "25(1B)(a)")]),
    ("20(b)(ii)(B) NDPS Act", [("NDPS", "20(b)(ii)(B)")]),
    ("60 U.P. Excise Act", [("U.P. Excise Act", "60")]),
    ("420/120-B of the Indian Penal Code, 1860", [("IPC", "420"), ("IPC", "120B")]),
    ("379 AND 411 I.P.C.", [("IPC", "379"), ("IPC", "411")]),
    ("Sections 309(4) and 3(5) of the Bharatiya Nyaya Sanhita, 2023", [("BNS", "309(4)"), ("BNS", "3(5)")]),
    ("13 UA(P) Act", [("UAPA", "13")]),
    ("498a IPC", [("IPC", "498A")]),
])
def test_parse(text, want):
    assert parse_sections(text) == (want, [])


def test_section_without_act_is_reported_not_dropped():
    assert parse_sections("379 IPC, 411") == ([("IPC", "379")], ["411 (no Act named)"])
    assert parse_sections("498A")[1]


# Maximum terms worked out from the section text, in months; None = life or death possible on every limb.
@pytest.mark.parametrize("act,sec,want", [
    ("IPC", "379", {36}), ("IPC", "380", {84}), ("IPC", "411", {36}), ("IPC", "420", {84}), ("IPC", "406", {36}),
    ("IPC", "323", {12}), ("IPC", "324", {36}), ("IPC", "325", {84}), ("IPC", "354", {60}), ("IPC", "363", {84}),
    ("IPC", "498A", {36}), ("IPC", "392", {120, 168}), ("IPC", "399", {120}), ("IPC", "304A", {24}), ("IPC", "506", {24, 84}),
    ("BNS", "74", {60}), ("BNS", "85", {36}), ("BNS", "115(2)", {12}), ("BNS", "117(2)", {84}), ("BNS", "118(1)", {36}),
    ("BNS", "303(2)", {36, 60}), ("BNS", "304(2)", {36}), ("BNS", "305", {84}), ("BNS", "309(4)", {120, 168}),
    ("BNS", "317(2)", {36}), ("BNS", "318(4)", {84}), ("BNS", "351(2)", {24}),
])
def test_maximum(act, sec, want):
    o = lookup(act, sec)
    assert {l.max_months for l in o.limbs} == want and not any(l.life_or_death for l in o.limbs)


@pytest.mark.parametrize("act,sec", [("IPC", "302"), ("IPC", "376"), ("IPC", "395"), ("IPC", "304B"), ("IPC", "467"),
                                     ("BNS", "103(1)"), ("BNS", "64(1)"), ("BNS", "310(2)"), ("BNS", "80(2)")])
def test_life_or_death(act, sec):
    assert lookup(act, sec).limbs and all(l.life_or_death for l in lookup(act, sec).limbs)


def test_every_table_row_is_sane():
    for act in ("BNS", "IPC"):
        for sec, rows in TABLES[act].items():
            for r in rows:
                assert r["max_months"] is None or 0 <= r["max_months"] <= 240, (act, sec)
