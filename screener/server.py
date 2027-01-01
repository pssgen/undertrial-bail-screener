"""Local web app. Listens on this computer only."""
import csv, io, json, pathlib, re, sys, webbrowser
from datetime import date
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, unquote, urlparse
from . import draft, extract
from .engine import RANK, STATUSES, parse_date, screen
from .store import FIELDS, LOCK, Store, read_register

HERE = pathlib.Path(__file__).parent
MAX_BODY = 30 * 1024 * 1024


def summary(store, as_of):
    rows = []
    with LOCK:
        for c in store.cases.values():
            r = screen(c, as_of)
            f = r["findings"][0]
            rows.append(dict(case=c, result=r, sort=(RANK[r["status"]], f["threshold_date"] or "9999")))
    rows.sort(key=lambda r: r["sort"])
    return rows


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


def make_handler(store, port):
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
                         ("Content-Security-Policy", "default-src 'self'; style-src 'self' 'unsafe-inline'; script-src 'self' 'unsafe-inline'"), *extra):
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(body)

        def as_of(self, q):
            return parse_date(q.get("as_of", [""])[0]) or date.today()

        def route(self, post):
            if self.headers.get("Host") not in hosts or (post and self.headers.get("X-Screener") != "1"):
                return self.send(403, {"error": "Refused."})
            u = urlparse(self.path)
            q, path = parse_qs(u.query), u.path
            try:
                (self.post if post else self.get)(path, q)
            except (extract.ReadError, draft.CannotDraft, ValueError) as e:
                self.send(400, {"error": str(e)})
            except KeyError:
                self.send(404, {"error": "That case is no longer here."})

        def do_GET(self):
            self.route(False)

        def do_POST(self):
            self.route(True)

        def get(self, path, q):
            if path == "/":
                self.send(200, (HERE / "index.html").read_bytes(), "text/html; charset=utf-8")
            elif path == "/api/cases":
                d = self.as_of(q)
                self.send(200, dict(as_of=d.isoformat(), statuses=STATUSES, fields=FIELDS, cases=summary(store, d)))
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
            elif path == "/api/chargesheet":
                engine = q.get("engine", ["local"])[0]
                if engine == "claude" and q.get("consent") != ["yes"]:
                    raise ValueError("Tick the box first: reading with Claude sends the document to Anthropic.")
                found = extract.read(unquote(q.get("name", ["file"])[0]), body, engine)
                done = [store.add(c) for c in found]
                with LOCK:
                    store.save()
                self.send(200, dict(ids=[i for i, _ in done], joined=sum(j for _, j in done)))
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
                    del store.cases[m[1]]
                    store.save()
                self.send(200, {})
            else:
                self.send(404, {"error": "Not found."})

    return H


def main(argv=None):
    import argparse
    p = argparse.ArgumentParser(prog="python -m screener", description="Find undertrial prisoners who may already qualify for release.")
    p.add_argument("register", nargs="?", help="screen this CSV register, print the worklist and exit")
    p.add_argument("--as-of", default="", help="screening date, day first (default: today)")
    p.add_argument("--data", default=str(pathlib.Path.cwd() / "case-data" / "cases.json"), help="where the app keeps cases")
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
    srv = ThreadingHTTPServer(("127.0.0.1", a.port), make_handler(Store(a.data), a.port))
    url = f"http://127.0.0.1:{a.port}/"
    print(f"Open {url}   (Ctrl+C to stop)\nCases are kept in {a.data}", flush=True)
    if not a.no_browser:
        webbrowser.open(url)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


def _memory():
    s = Store.__new__(Store)
    s.cases = {}
    return s
