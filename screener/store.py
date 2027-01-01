"""Cases on this computer, in one JSON file. Nothing here leaves the machine."""
import csv, io, json, os, pathlib, re, threading, uuid
from datetime import date

FIELDS = ["name", "father_name", "prisoner_id", "prison", "court", "case_number", "fir_number", "fir_date", "police_station", "district", "state", "sections",
          "arrest_date", "remand_date", "out_of_custody", "chargesheet_filed", "chargesheet_date", "prior_conviction", "other_cases",
          "accused_delay_days", "bail_granted_date", "lawyer_max", "notes"]
KEY = ("sections", "arrest_date", "remand_date", "chargesheet_date", "chargesheet_filed", "prior_conviction", "other_cases", "bail_granted_date")
LOCK = threading.RLock()


def squash(s):
    return re.sub(r"[\W_]+", "", str(s or "")).lower()


def same_value(field, a, b):
    from .engine import parse_date, tri
    from .law import parse_sections
    if field.endswith("_date"):
        x, y = parse_date(a), parse_date(b)
        return x == y if x and y else squash(a) == squash(b)
    if field == "sections":
        return set(parse_sections(a)[0]) == set(parse_sections(b)[0]) and bool(parse_sections(a)[0])
    if field in ("prior_conviction", "other_cases", "chargesheet_filed"):
        return tri(a) == tri(b)
    return squash(a) == squash(b)


class Store:
    def __init__(self, path):
        self.path = pathlib.Path(path)
        self.cases, self.seen = {}, None
        self.index, self.screened = None, {}   # lookups rebuilt when cases change
        self.refresh()

    def _stamp(self):
        return self.path.stat().st_mtime_ns if self.path.exists() else None

    def refresh(self):
        """Pick up changes another copy of the app saved, so neither overwrites the other."""
        with LOCK:
            if self._stamp() != self.seen:
                self.cases = json.loads(self.path.read_text(encoding="utf-8")) if self.path.exists() else {}
                self.seen = self._stamp()
                self.index, self.screened = None, {}

    def save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.cases, indent=1, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, self.path)
        self.seen = self._stamp()

    @staticmethod
    def key(c):
        return (squash(c.get("name")), re.sub(r"\b0+(?=\d)", "", re.sub(r"\s", "", str(c.get("fir_number") or "")).lower()), squash(re.sub(r"(?i)\b(p\.?s\.?|police station)\b", "", str(c.get("police_station") or ""))))

    def match(self, new):
        """Same person in the same case: name, FIR number and police station must all agree."""
        if self.index is None:
            self.index = {}
            for i, c in self.cases.items():
                self.index.setdefault(self.key(c), i)
        want = self.key(new)
        return self.index.get(want) if all(want) else None

    def add(self, new, into=None):
        """Add a record, or join it to the same person's record (or to `into`, when the user says it belongs there).
        Differences are kept and shown, never overwritten."""
        with LOCK:
            if into and into not in self.cases:
                raise KeyError(into)
            cid = into or self.match(new)
            if not cid:
                cid = uuid.uuid4().hex[:8]
                self.cases[cid] = {**dict.fromkeys(FIELDS, ""), **new, "id": cid}
                self._changed(cid, added=True)
                return cid, False
            c = self.cases[cid]
            self._changed(cid)
            unconfirmed = set(c.get("unconfirmed") or [])
            evidence = dict(c.get("evidence") or {})
            for f in FIELDS:
                old, val = c.get(f), new.get(f)
                if not val:
                    continue
                if not old:
                    c[f] = val
                    if f in (new.get("evidence") or {}):
                        evidence[f] = new["evidence"][f]
                    if f in (new.get("unconfirmed") or []):
                        unconfirmed.add(f)
                elif f in KEY and not same_value(f, old, val):
                    c.setdefault("conflicts", {})[f] = sorted({*c.get("conflicts", {}).get(f, []), str(old), str(val)})
                elif f in KEY and f not in (new.get("unconfirmed") or []):
                    unconfirmed.discard(f)   # an independent record agrees
            c["unconfirmed"] = sorted(unconfirmed)
            c["evidence"] = {**(new.get("evidence") or {}), **evidence}   # evidence stays with the value it supports
            seen = {(x.get("cnr") or x.get("title")) for x in c.get("records") or []}
            c["records"] = (c.get("records") or []) + [x for x in new.get("records") or [] if (x.get("cnr") or x.get("title")) not in seen]
            c["reader_notes"] = list(dict.fromkeys((c.get("reader_notes") or []) + (new.get("reader_notes") or [])))
            c["source"] = ", ".join(dict.fromkeys(filter(None, [c.get("source"), new.get("source")])))
            return cid, True

    def _changed(self, cid, added=False):
        self.screened.pop(cid, None)
        if not added:
            self.index = None
        elif self.index is not None:
            self.index.setdefault(self.key(self.cases[cid]), cid)

    def remove(self, cid):
        with LOCK:
            del self.cases[cid]
            self._changed(cid)

    def edit(self, cid, changes):
        with LOCK:
            c = self.cases[cid]
            self._changed(cid)
            for f, v in changes.items():
                if f in FIELDS:
                    v, today = str(v).strip(), date.today().isoformat()
                    old = (c.get("evidence") or {}).get(f)
                    if old and v == c.get(f):
                        old.update(confirmed=today, problem="", rejected="")
                    elif v:
                        c.setdefault("evidence", {})[f] = dict(quote="", page=None, problem="", rejected="", source="Entered by you", url="", date=today)
                    elif old:
                        c["evidence"].pop(f)
                    c[f] = v
                    (c.get("conflicts") or {}).pop(f, None)   # a person has looked at it and chosen
                    c["unconfirmed"] = [u for u in c.get("unconfirmed") or [] if u != f]
            return c


ALIASES = {"prisoner name": "name", "inmate name": "name", "fathers name": "father_name", "father": "father_name", "jail": "prison", "offence": "sections",
           "offences": "sections", "sections of law": "sections", "u/s": "sections", "date of arrest": "arrest_date", "date of first remand": "remand_date",
           "first remand": "remand_date", "ps": "police_station", "fir no": "fir_number", "fir": "fir_number", "date of charge sheet": "chargesheet_date",
           "charge sheet date": "chargesheet_date", "previous conviction": "prior_conviction", "previous convictions": "prior_conviction",
           "other pending cases": "other_cases", "bail date": "bail_granted_date", "utp no": "prisoner_id", "case no": "case_number"}


def read_register(blob):
    """CSV custody register -> (cases, columns that were not understood). Nothing is dropped silently."""
    try:
        text = blob.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = blob.decode("cp1252", errors="replace")
    rows = csv.DictReader(io.StringIO(text))
    cols, ignored = {}, []
    for h in rows.fieldnames or []:
        n = re.sub(r"[.'’]", "", (h or "").strip().lower())
        f = n.replace(" ", "_") if n.replace(" ", "_") in FIELDS else ALIASES.get(n.replace("_", " "))
        if f and f not in cols.values():
            cols[h] = f
        else:
            ignored.append(h)
    if "name" not in cols.values():
        raise ValueError("The register needs a 'name' column. Found: " + ", ".join(rows.fieldnames or ["nothing"]))
    cases = []
    for r in rows:
        c = {f: (r.get(h) or "").strip() for h, f in cols.items()}
        if any(c.values()):
            cases.append({**c, "source": "register"})
    return cases, ignored
