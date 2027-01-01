"""Local copies of the public court records, so each file is fetched once instead of for every search.

Only the columns the app uses are kept (never the order text). Copies live in the user's cache folder, outside the project,
and the least recently used are removed once the folder passes its size limit. Set SCREENER_CACHE / SCREENER_CACHE_MB to change either.
"""
import hashlib, json, os, pathlib, re, sys, threading, time, urllib.error, urllib.request
from contextlib import contextmanager

HC = "https://indian-high-court-judgments.s3.ap-south-1.amazonaws.com/"
SC = "https://indian-supreme-court-judgments.s3.ap-south-1.amazonaws.com/"
FRESH = 6 * 3600          # the source is updated once a day
SHAPE = "2"               # change when the kept columns change, so old copies are not read
COLUMNS = ("title", "cnr", "decision_date", "judge", "disposal_nature", "date_of_registration", "case_id", "withheld")


def _home():
    if os.environ.get("SCREENER_CACHE"):
        return pathlib.Path(os.environ["SCREENER_CACHE"])
    base = os.environ.get("LOCALAPPDATA") if sys.platform == "win32" else os.environ.get("XDG_CACHE_HOME")
    return pathlib.Path(base or pathlib.Path.home() / ".cache") / "undertrial-bail-screener"


CACHE = _home()
LIMIT = int(os.environ.get("SCREENER_CACHE_MB", 1500)) * 1024 * 1024
_conn, _guard, _locks = None, threading.Lock(), {}


class Unreachable(Exception):
    pass


def cursor():
    """A cursor on one shared connection, so connections and file layouts are reused."""
    global _conn
    with _guard:
        if _conn is None:
            import duckdb
            c = duckdb.connect()
            c.execute("install httpfs; load httpfs; set enable_progress_bar=false; set http_timeout=6; set http_retries=4; set http_retry_wait_ms=200; set threads=4; set memory_limit='1GB'")
            _conn = c
        return _conn.cursor()


@contextmanager
def _one_at_a_time(name):
    with _guard:
        lock = _locks.setdefault(name, threading.Lock())
    with lock:
        yield


def _name(*parts):
    return hashlib.sha256("|".join((SHAPE, *parts)).encode()).hexdigest()[:32]


def listing(base, year):
    """[(key, etag)] of one year's files. Falls back to the last saved list when the source cannot be reached."""
    saved = CACHE / f"list-{_name(base, str(year))}.json"
    with _one_at_a_time(saved.name):
        if saved.exists() and time.time() - saved.stat().st_mtime < FRESH:
            return [tuple(x) for x in json.loads(saved.read_text())]
        try:
            with urllib.request.urlopen(f"{base}?list-type=2&prefix=metadata/parquet/year={year}/&max-keys=1000", timeout=20) as r:
                body = r.read().decode()
        except (urllib.error.URLError, TimeoutError, ConnectionError):
            if saved.exists():
                return [tuple(x) for x in json.loads(saved.read_text())]
            raise Unreachable
        rows = [(k, e.replace("&quot;", "").strip('"')) for k, e in re.findall(r"<Key>([^<]+\.parquet)</Key>.*?<ETag>([^<]+)</ETag>", body, re.S)]
        _put(saved, json.dumps(rows).encode())
        return rows


def _put(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(f".{threading.get_ident()}.tmp")
    tmp.write_bytes(data)
    os.replace(tmp, path)


def copy(base, key, etag, started=lambda cur: None):
    """Path of the local copy of one file, fetching it if this version is not here yet."""
    out = CACHE / f"{_name(base, key, etag)}.parquet"
    with _one_at_a_time(out.name):
        if not out.exists():
            CACHE.mkdir(parents=True, exist_ok=True)
            cur, tmp = cursor(), out.with_suffix(".tmp")
            started(cur)
            has = {d[0]: d[1] for d in cur.execute("describe select * from read_parquet(?)", [base + key]).fetchall()}
            day = "decision_date::date" if "TIMESTAMP" in has.get("decision_date", "") or has.get("decision_date") == "DATE" else "try_strptime(decision_date, '%d-%m-%Y')::date"
            cols = [f"{day} as decision_date" if c == "decision_date" and c in has else f"{c}::{'boolean' if c == 'withheld' else 'varchar'} as {c}" if c in has else f"null::{'boolean' if c == 'withheld' else 'varchar'} as {c}" for c in COLUMNS]
            cur.execute(f"copy (select {', '.join(cols)}, {str('withheld' in has).lower()} as flagged from read_parquet('{base + key}')) to '{tmp.as_posix()}' (format parquet, compression zstd)")
            os.replace(tmp, out)
            _trim(keep=out)
        os.utime(out)
    return out.as_posix()


def _trim(keep):
    files = sorted((f.stat().st_mtime, f.stat().st_size, f) for f in CACHE.glob("*.parquet"))
    extra = sum(s for _, s, _ in files) - LIMIT
    for _, size, f in files:
        if extra <= 0:
            break
        if f != keep and not f.name.startswith("withheld"):
            try:
                f.unlink()
                extra -= size
            except OSError:   # in use by another search
                pass


def withheld_list():
    """Orders the courts do not allow to be published. Some files do not mark them, so the published list is always applied."""
    out = CACHE / "withheld.parquet"
    with _one_at_a_time(out.name):
        if not out.exists() or time.time() - out.stat().st_mtime > FRESH:
            CACHE.mkdir(parents=True, exist_ok=True)
            tmp = out.with_suffix(".tmp")
            try:
                cursor().execute(f"copy (select distinct cnr from read_parquet('{HC}metadata/withheld/withheld.parquet') where cnr is not null) to '{tmp.as_posix()}' (format parquet)")
                os.replace(tmp, out)
            except Exception:
                if not out.exists():
                    raise Unreachable   # never show records without this check
    return out.as_posix()


def warm_up():
    """Open the connection and fetch the file lists before the first search needs them."""
    from datetime import date
    try:
        cursor()
        y = date.today().year
        for base in (HC, SC):
            for n in (y, y - 1):
                listing(base, n)
        withheld_list()
    except Exception:
        pass   # the first search reports the problem
