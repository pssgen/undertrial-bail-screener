"""Offence lookup: turn 'u/s 379/34 IPC' into offences with their maximum punishment."""
import json, pathlib, re
from dataclasses import dataclass, field
from functools import lru_cache

DATA = pathlib.Path(__file__).parent / "data"


def _load(name):
    return json.loads((DATA / name).read_text(encoding="utf-8"))


_bns, _ipc, _other, _over = (_load(f) for f in ("offences_bns.json", "offences_ipc.json", "offences_other.json", "overrides.json"))
TABLES = {"BNS": {**_bns["sections"], **_over["bns"]}, "IPC": _ipc["sections"]}
SOURCES = {"BNS": _bns["source"], "IPC": _ipc["source"]}
for _k, _v in _other["sections"].items():
    TABLES.setdefault(_k.split(" ", 1)[0], {})[_k.split(" ", 1)[1]] = _v

# Order matters: the first pattern that matches names the Act.
ACTS = [
    ("BNS", r"B\.?\s?N\.?\s?S\.?(?!\s?S)|(?:Bharatiya\s+)?Nyaya\s+Sanhita(?:,?\s*2023)?"),
    ("IPC", r"I\.?\s?P\.?\s?C\.?|Indian\s+Penal\s+Code(?:,?\s*1860)?"),
    ("NDPS", r"N\.?D\.?P\.?S\.?(?:\s+Act)?(?:,?\s*1985)?"),
    ("ARMS", r"Arms\s+Act(?:,?\s*1959)?"),
    ("POCSO", r"POCSO(?:\s+Act)?(?:,?\s*2012)?"),
    ("PMLA", r"P\.?M\.?L\.?A\.?(?:\s+Act)?(?:,?\s*2002)?"),
    ("UAPA", r"U\.?A\.?\(?P?\)?\.?A?\.?(?:\s+Act)(?:,?\s*1967)?|UAPA"),
    ("IT", r"(?:I\.?T\.?|Information\s+Technology)\s+Act(?:,?\s*2000)?"),
]
ACT_RE = re.compile("|".join(f"(?P<{a}>(?<![A-Za-z]){p})" for a, p in ACTS) + r"|(?P<OTHER>(?<!\S)(?:[A-Za-z][A-Za-z.&()-]*\s+)*(?:Act|Adhiniyam|Rules)\b(?:,?\s*\d{4})?)", re.I)
SEC_RE = re.compile(r"\d{1,3}(?:(?:[A-Za-z]{1,2}|\s?-?\s?[A-Z]{1,2})(?![A-Za-z]))?(?:\s?\(\s?[0-9A-Za-z-]{1,4}\s?\))*")

# Sections that spread liability for someone else's act; they are not separate offences.
LIABILITY = {("IPC", "34"), ("IPC", "149"), ("BNS", "3(5)"), ("BNS", "190")}
# Acts with their own stricter bail conditions.
SPECIAL_BAIL = {"NDPS": "NDPS Act s.37", "PMLA": "PMLA s.45", "UAPA": "UAPA s.43D(5)"}
# Acts under which the investigation period can be longer than 60/90 days.
LONG_INVESTIGATION = {"NDPS": "NDPS Act s.36A(4) (180 days or more for some offences)", "UAPA": "UAPA s.43D(2) (up to 180 days)"}


@dataclass
class Limb:
    offence: str
    punishment: str
    max_months: float | None
    life_or_death: bool = False
    derived: bool = False
    bailable: bool | None = None
    source: str = ""

    @property
    def repeat_only(self):
        return bool(re.search(r"subsequent conviction|previous(ly)? convict|life.convict", f"{self.offence} {self.punishment}", re.I))

    @property
    def known(self):
        return self.life_or_death or self.max_months is not None


@dataclass
class Offence:
    act: str
    section: str
    limbs: list = field(default_factory=list)
    note: str = ""

    @property
    def label(self):
        return f"{self.section} {self.act}"


@lru_cache(maxsize=4096)
def parse_sections(text):
    """-> (list[(act, section)], list[str] of fragments that could not be read)

    Indian usage puts the Act after its sections: '379, 411/34 IPC and 25(1B)(a) Arms Act'.
    """
    out, bad, pos = [], [], 0
    text = re.sub(r"\s+", " ", text or "").strip()
    for m in ACT_RE.finditer(text):
        chunk, act = text[pos:m.start()], m.lastgroup
        pos = m.end()
        if act == "OTHER":
            name = re.sub(r"^(?:(?:of|the|and|under|r/w)\s+)+", "", m.group().strip(), flags=re.I)
            act = next((a for a, p in ACTS if re.search(rf"(?<![A-Za-z])(?:{p})", name, re.I)), name)
        secs = [re.sub(r"[\s-]", "", s.group()) for s in SEC_RE.finditer(re.sub(r"u/s\.?|sections?|sec\.|\bs\.", " ", chunk, flags=re.I))]
        if not secs:
            bad.append((chunk + m.group()).strip(" ,;/"))
        for s in secs:
            s = re.sub(r"^(\d+)([a-z]+)", lambda k: k[1] + k[2].upper(), s)
            if (act, s) not in out:
                out.append((act, s))
    rest = text[pos:].strip(" ,;/.()")
    if re.search(r"\d", rest):
        bad.append(f"{rest} (no Act named)")
    return out, bad


@lru_cache(maxsize=4096)
def lookup(act, section):
    """Find the printed limbs. A bare parent section ('303') gathers every subsection, so it is never guessed."""
    o = Offence(act, section)
    table = TABLES.get(act, {})
    rows = table.get(section)
    if rows is None:
        kids = [k for k in table if k.startswith(section + "(")]
        rows = [r for k in kids for r in table[k]]
        if kids:
            o.note = f"{o.label} was written without its sub-section; the table has {', '.join(kids)}"
        elif "(" in section:
            parent = section
            while "(" in parent and rows == []:
                parent = parent[: parent.rindex("(")]
                rows = table.get(parent, [])
            if rows:
                o.note = f"only {parent} {act} is in the table, not {section}"
    for r in rows:
        src = r.get("source") or SOURCES.get(act) or _other["source"]
        o.limbs.append(Limb(r["offence"], r["punishment"], r["max_months"], r.get("life_or_death", False),
                            r.get("derived", False), r.get("bailable"), src))
    if any(l.known for l in o.limbs):  # drop blank heading rows, but only when a real limb exists
        o.limbs = [l for l in o.limbs if l.known or l.derived or l.punishment]
    return o
