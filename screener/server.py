"""Local web app. Listens on this computer only."""
import csv, io, json, mimetypes, pathlib, re, socket, sys, threading, webbrowser
from datetime import date
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, unquote, urlparse
from . import browse, draft, extract, providers, records, search
from .engine import RANK, STATUSES, parse_date, screen
from .store import FIELDS, LOCK, Store, read_register

HERE = pathlib.Path(__file__).parent
MAX_BODY = 30 * 1024 * 1024


PAGE = 50


def screened(store, cid, as_of):
    """Screening result, kept until the case or the date changes, so a large register is not recalculated on every click."""
    hit = store.screened.get(cid)
    if not hit or hit[0] != as_of:
        r = screen(store.cases[cid], as_of)
        hit = store.screened[cid] = (as_of, r, (RANK[r["status"]], r["findings"][0]["threshold_date"] or "9999"))
    return hit


def summary(store, as_of):
    with LOCK:
        rows = [dict(case=c, result=h[1], sort=h[2]) for i, c in store.cases.items() for h in (screened(store, i, as_of),)]
    rows.sort(key=lambda r: r["sort"])
    return rows


def case_list(store, as_of, status="", page=1):
    """One page of the list, with only what the list shows."""
    rows = summary(store, as_of)
    counts = {s: 0 for s in STATUSES}
    for r in rows:
        counts[r["result"]["status"]] += 1
    rows = [r for r in rows if not status or r["result"]["status"] == status]
    pages = max(1, -(-len(rows) // PAGE))
    page = min(max(1, page), pages)
    slim = [dict(case={k: r["case"].get(k, "") for k in ("id", "name", "sections")}, status=r["result"]["status"], label=r["result"]["label"],
                 days_in_custody=r["result"]["days_in_custody"], threshold_date=r["result"]["findings"][0]["threshold_date"]) for r in rows[(page - 1) * PAGE:page * PAGE]]
    return dict(as_of=as_of.isoformat(), statuses=STATUSES, fields=FIELDS, counts=counts, total=sum(counts.values()), page=page, pages=pages, cases=slim)


def safe_csv(v):
    v = str(v or "")
    return "'" + v if v.startswith(("=", "+", "-", "@", "\t")) else v   # stop spreadsheets running a cell as a formula


def worklist_csv(rows):
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(["status", "name", "prison", "court", "fir_number", "sections", "days_in_custody", "route", "threshold_date", "still_needed"])
    for r in rows:
        c, res, f = r["case"], r["result"], r["result"]["findings"][0]
        w.writerow(map(safe_csv, [res["label"], c.get("name"), c.get("prison"), c.get("court"), c.get("fir_number"), c.get("sections"),
                                  res["days_in_custody"], f["title"], f["threshold_date"], " | ".join(dict.fromkeys(n for x in res["findings"] for n in x["needs"]))]))
    return out.getvalue().encode("utf-8-sig")


def make_handler(store, port, settings):
    hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass   # request lines can hold names

        def send(self, code, body, ctype="application/json", extra=()):
            if not isinstance(body, bytes):
                body = json.dumps(body, ensure_ascii=False).encode()
            self.send_response(code)
            for k, v in (("Content-Type", ctype), ("Content-Length", str(len(body))), ("Cache-Control", "no-store"),
                         ("X-Content-Type-Options", "nosniff"), ("X-Frame-Options", "DENY"),
                         ("Content-Security-Policy", "default-src 'self'; style-src 'self' 'unsafe-inline'; font-src 'self' data:; img-src 'self' data:; frame-ancestors 'none'; base-uri 'none'"), *extra):
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(body)

        def as_of(self, q):
            return parse_date(q.get("as_of", [""])[0]) or date.today()

        def route(self, post):
            if self.headers.get("Host") not in hosts or (post and self.headers.get("X-Screener") != "1"):
                return self.send(403, {"error": "Refused."})
            store.refresh()
            u = urlparse(self.path)
            q, path = parse_qs(u.query), u.path
            try:
                (self.post if post else self.get)(path, q)
            except extract.Choose as e:
                self.send(200, {"choose": e.names})
            except (extract.ReadError, providers.ProviderError, search.SearchError, draft.CannotDraft, ValueError) as e:
                self.send(400, {"error": str(e)})
            except KeyError:
                self.send(404, {"error": "That case is no longer here."})

        def do_GET(self):
            self.route(False)

        def do_POST(self):
            self.route(True)

        def get(self, path, q):
            f = (HERE / "static" / (path.lstrip("/") or "index.html")).resolve()
            if f.is_relative_to(HERE / "static") and f.is_file():
                kind = {".js": "text/javascript", ".css": "text/css", ".html": "text/html; charset=utf-8"}.get(f.suffix) or mimetypes.guess_type(f.name)[0]
                self.send(200, f.read_bytes(), kind or "application/octet-stream")
            elif path == "/api/settings":
                self.send(200, settings.public())
            elif path == "/api/sources":
                self.send(200, dict(courts=search.COURTS, manual=search.MANUAL, first=search.FIRST, places=browse.places()))
            elif path == "/api/search/progress":
                self.send(200, search.progress(q.get("job", [""])[0]))
            elif path == "/api/cases":
                self.send(200, case_list(store, self.as_of(q), q.get("status", [""])[0], int(q.get("page", ["1"])[0])))
            elif m := re.fullmatch(r"/api/cases/(\w+)", path):
                with LOCK:
                    self.send(200, dict(case=store.cases[m[1]], result=screened(store, m[1], self.as_of(q))[1]))
            elif path == "/api/worklist.csv":
                self.send(200, worklist_csv(summary(store, self.as_of(q))), "text/csv", [("Content-Disposition", 'attachment; filename="worklist.csv"')])
            elif m := re.fullmatch(r"/api/cases/(\w+)/draft", path):
                body = draft.build(store.cases[m[1]], q.get("route", [None])[0], self.as_of(q))
                self.send(200, body, "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                          [("Content-Disposition", f'attachment; filename="draft-application-{m[1]}.docx"')])
            else:
                self.send(404, {"error": "Not found."})

        def post(self, path, q):
            n = int(self.headers.get("Content-Length") or 0)
            if n > MAX_BODY:
                self.close_connection = True
                return self.send(413, {"error": "That file is larger than 30 MB."})
            body = self.rfile.read(n)
            if path == "/api/register":
                cases, ignored = read_register(body)
                done = [store.add(c) for c in cases]
                with LOCK:
                    store.save()
                self.send(200, dict(added=sum(not j for _, j in done), joined=sum(j for _, j in done), ignored=ignored))
            elif path == "/api/search":
                d = json.loads(body)
                self.send(200, search.run(d.get("source"), d.get("by"), str(d.get("q", ""))[:200], d.get("court") or "", d.get("years") or 3, str(d.get("job") or "")))
            elif path == "/api/browse":
                d = json.loads(body)
                self.send(200, browse.run(d.get("state"), d.get("from"), d.get("to"), bool(d.get("bail")), d.get("page") or 1, str(d.get("job") or "")))
            elif path == "/api/search/cancel":
                search.cancel(str(json.loads(body).get("job")))
                self.send(200, {})
            elif path == "/api/records":
                d = json.loads(body)
                cid, joined = store.add(search.as_case(d.get("name"), d.get("results") or []), d.get("into") or None)
                with LOCK:
                    store.save()
                self.send(200, dict(ids=[cid], joined=int(joined)))
            elif path == "/api/document":
                one = lambda k: q.get(k, [""])[0]
                src = search.SOURCES.get(one("source"), search.SOURCES["upload"])
                found = extract.read(one("name") or "pasted.txt", body, settings, src, one("pick"))
                into = one("into") or None
                if into and len(found) > 1:
                    same = [c for c in found if extract.squash(c.get("name")) == extract.squash(store.cases[into].get("name"))]
                    if len(same) != 1:
                        raise ValueError("This document names several accused, and none clearly matches this case. Add it from the home page instead.")
                    found = same
                done = [store.add(c, into) for c in found]
                with LOCK:
                    store.save()
                self.send(200, dict(ids=[i for i, _ in done], joined=sum(j for _, j in done)))
            elif path in ("/api/settings", "/api/settings/test", "/api/settings/models", "/api/settings/forget"):
                d = {k: v for k, v in json.loads(body or b"{}").items() if k in ("provider", "model", "base_url", "key")}
                what = path.rsplit("/", 1)[1]
                if what == "test":
                    return self.send(200, dict(message=providers.test(settings.resolve(d))))
                if what == "models":
                    return self.send(200, dict(models=providers.models(settings.resolve(d))))
                settings.forget_key() if what == "forget" else settings.save(d)
                self.send(200, settings.public())
            elif path == "/api/cases":
                cid, _ = store.add({k: v for k, v in json.loads(body).items() if k in FIELDS})
                with LOCK:
                    store.save()
                self.send(200, dict(id=cid))
            elif m := re.fullmatch(r"/api/cases/(\w+)", path):
                store.edit(m[1], json.loads(body))
                with LOCK:
                    store.save()
                self.send(200, dict(id=m[1]))
            elif m := re.fullmatch(r"/api/cases/(\w+)/delete", path):
                with LOCK:
                    store.remove(m[1])
                    store.save()
                self.send(200, {})
            else:
                self.send(404, {"error": "Not found."})

    return H


class Server(ThreadingHTTPServer):
    """Refuse a port that is already in use. Windows would otherwise let two copies share it and split the traffic."""
    allow_reuse_address = False
    daemon_threads = True

    def server_bind(self):
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


def main(argv=None):
    import argparse
    p = argparse.ArgumentParser(prog="python -m screener", description="Find undertrial prisoners who may already qualify for release.")
    p.add_argument("register", nargs="?", help="screen this CSV register, print the worklist and exit")
    p.add_argument("--as-of", default="", help="screening date, day first (default: today)")
    p.add_argument("--data", default=str(HERE.parent / "case-data" / "cases.json"), help="where the app keeps cases")
    p.add_argument("--port", type=int, default=8479)
    p.add_argument("--no-browser", action="store_true")
    a = p.parse_args(argv)
    as_of = parse_date(a.as_of) if a.as_of else date.today()
    if as_of is None:
        p.error(f"cannot read the date '{a.as_of}'")
    if a.register:
        s = _memory()
        cases, ignored = read_register(pathlib.Path(a.register).read_bytes())
        for c in cases:
            s.add(c)
        if ignored:
            print("Columns not understood:", ", ".join(ignored), file=sys.stderr)
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stdout.write(worklist_csv(summary(s, as_of)).decode("utf-8-sig").replace("\r\n", "\n"))
        return
    try:
        srv = Server(("127.0.0.1", a.port), None)
    except OSError:
        p.exit(1, f"Port {a.port} is already in use. The app may be open already: http://127.0.0.1:{a.port}/\nTo run a second copy, add --port {a.port + 1}\n")
    srv.RequestHandlerClass = (make_handler(Store(a.data), a.port, providers.Settings(pathlib.Path(a.data).with_name("settings.json"))))
    url = f"http://127.0.0.1:{a.port}/"
    print(f"Open {url}   (Ctrl+C to stop)\nCases are kept in {a.data}", flush=True)
    threading.Thread(target=_warm_up, daemon=True).start()
    if not a.no_browser:
        webbrowser.open(url)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


def _warm_up():
    """Load the slow libraries now, so the first search, reading and draft do not stall."""
    import docx, duckdb, pypdf  # noqa: F401
    records.warm_up()
    docx.Document()


def _memory():
    s = Store.__new__(Store)
    s.cases, s.index, s.screened = {}, None, {}
    return s
