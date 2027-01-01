"""Providers, tested against a fake server on this computer. Keys here are invented."""
import json, pathlib, threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import pytest
from screener import extract, providers, search
from screener.providers import ProviderError, Settings

ROOT = pathlib.Path(__file__).resolve().parent.parent
KEY = "made-up-key-123456"
N = dict(value=None, quote=None)
F = lambda v: dict(value=v, quote=v)
ANSWER = dict(fir_number=F("412/2025"), fir_date=N, police_station=F("Kalpanapur"), district=N, court=N, case_number=N, sections=F("303(2), 317(2) BNS"), chargesheet_date=F("29/09/2025"), unclear=[],
              accused=[dict(name=F("Ravi Testwala"), father_name=N, arrest_date=F("10/08/2025"), remand_date=F("11/08/2025"), bail_granted_date=N, prior_conviction=N, other_cases=N)])


@pytest.fixture
def fake():
    """A server whose behaviour each test sets: fake.reply(path, body) -> (status, json or headers)"""
    class H(BaseHTTPRequestHandler):
        def log_message(self, *a): pass

        def do_POST(self):
            n = int(self.headers.get("Content-Length") or 0)
            body = json.loads(self.rfile.read(n)) if n else None
            srv.seen.append((self.path, body, dict(self.headers)))
            code, d = srv.reply(self.path, body)
            out = b"" if code == 302 else json.dumps(d).encode()
            self.send_response(code)
            if code == 302:
                self.send_header("Location", d)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(out)))
            self.end_headers()
            self.wfile.write(out)
        do_GET = do_POST
    srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
    srv.seen, srv.url = [], f"http://127.0.0.1:{srv.server_port}"
    threading.Thread(target=srv.serve_forever, kwargs=dict(poll_interval=.02), daemon=True).start()
    yield srv
    srv.shutdown()


chat = lambda d, why="stop": dict(choices=[dict(finish_reason=why, message=dict(content=d if isinstance(d, str) else json.dumps(d)))])


def use(tmp_path, fake, provider="custom", path="/v1"):
    s = Settings(tmp_path / "settings.json")
    s.save(dict(provider=provider, base_url=fake.url + path, model="m1", key=KEY))
    return s


def read(s, file="chargesheet.pdf"):
    return extract.read(file, (ROOT / "samples" / file).read_bytes(), s, search.SOURCES["upload"])


def test_openai_format(tmp_path, fake):
    fake.reply = lambda p, b: (200, chat(ANSWER))
    c = read(use(tmp_path, fake))[0]
    path, body, h = fake.seen[0]
    assert c["arrest_date"] == "10/08/2025" and path == "/v1/chat/completions" and h["Authorization"] == "Bearer " + KEY
    assert body["response_format"]["type"] == "json_schema" and "$ref" not in json.dumps(body["response_format"])


def test_falls_back_when_json_schema_is_not_supported(tmp_path, fake):
    fake.reply = lambda p, b: (400, dict(error=dict(message="no response_format"))) if b.get("response_format") else (200, chat("```json\n" + json.dumps(ANSWER) + "\n```"))
    assert read(use(tmp_path, fake))[0]["name"] == "Ravi Testwala" and len(fake.seen) == 3


def test_anthropic_format(tmp_path, fake, monkeypatch):
    monkeypatch.setitem(providers.PROVIDERS["anthropic"], "url", fake.url)
    fake.reply = lambda p, b: (200, dict(id="m", type="message", role="assistant", model="m1", stop_reason="end_turn", stop_sequence=None, usage=dict(input_tokens=1, output_tokens=1), content=[dict(type="text", text=json.dumps(ANSWER))]))
    s = Settings(tmp_path / "s.json")
    s.save(dict(provider="anthropic", model="claude-opus-5-6", key=KEY))
    assert read(s)[0]["name"] == "Ravi Testwala"
    path, body, h = fake.seen[0]
    assert path.startswith("/v1/messages") and {k.lower(): v for k, v in h.items()}["x-api-key"] == KEY and body["output_config"]["format"]["type"] == "json_schema"


def test_ollama_format_and_length_limit(tmp_path, fake):
    fake.reply = lambda p, b: (200, dict(message=dict(content=json.dumps(ANSWER))))
    s = use(tmp_path, fake, "ollama", "")
    assert read(s)[0]["name"] == "Ravi Testwala" and fake.seen[0][1]["options"]["num_ctx"] == providers.LOCAL_CTX
    with pytest.raises(ProviderError, match="too long"):
        extract.read("a.txt", b"word " * 20000, s, search.SOURCES["upload"])
    assert len(fake.seen) == 1   # nothing was sent


def scan():
    from PIL import Image
    import io
    b = io.BytesIO()
    Image.new("RGB", (200, 200), "white").save(b, "PDF")
    return b.getvalue()


def test_scanned_page_is_sent_as_an_image_and_marked_uncheckable(tmp_path, fake):
    fake.reply = lambda p, b: (200, chat(ANSWER))
    c = extract.read("scan.pdf", scan(), use(tmp_path, fake), search.SOURCES["upload"])[0]
    assert fake.seen[0][1]["messages"][1]["content"][0]["image_url"]["url"].startswith("data:image/jpeg;base64,")
    assert "scan" in c["evidence"]["arrest_date"]["problem"] and "arrest_date" in c["unconfirmed"]


def test_local_model_that_cannot_see_refuses_a_scan(tmp_path, fake):
    fake.reply = lambda p, b: (200, dict(capabilities=["completion"]))
    with pytest.raises(ProviderError, match="cannot see images"):
        extract.read("scan.pdf", scan(), use(tmp_path, fake, "ollama", ""), search.SOURCES["upload"])


@pytest.mark.parametrize("code,say", [(401, "rejected the key"), (404, "could not find the model"), (429, "limiting"), (500, "having trouble"), (302, "redirected")])
def test_errors_are_plain_and_never_show_the_key(tmp_path, fake, code, say):
    fake.reply = lambda p, b: (code, "https://elsewhere.example/" if code == 302 else dict(error=dict(message=f"bad key {KEY}")))
    with pytest.raises(ProviderError, match=say) as e:
        providers.test(use(tmp_path, fake).resolve())
    assert KEY not in str(e.value) and len(fake.seen) == 1


def test_key_is_hidden_in_a_400_message(tmp_path, fake):
    fake.reply = lambda p, b: (400, dict(error=dict(message=f"bad {KEY}")))
    with pytest.raises(ProviderError) as e:
        providers.test(use(tmp_path, fake).resolve())
    assert KEY not in str(e.value)


def test_cut_off_or_broken_answers_save_nothing(tmp_path, fake):
    s = use(tmp_path, fake)
    for d in (chat(ANSWER, "length"), chat('{"accused": ['), chat(dict(accused=[]))):
        fake.reply = lambda p, b: (200, d)
        with pytest.raises(ProviderError):
            read(s)


def test_key_is_never_returned_and_never_follows_a_new_address(tmp_path, fake):
    s = use(tmp_path, fake)
    assert KEY not in json.dumps(s.public()) and s.public()["has_key"]
    assert s.resolve(dict(base_url="https://other.example/v1"))["key"] == ""
    assert s.resolve(dict(provider="openai"))["key"] == ""
    assert Settings(tmp_path / "settings.json").resolve()["key"] == KEY
    s.forget_key()
    assert KEY not in (tmp_path / "settings.json").read_text()


@pytest.mark.parametrize("bad", ["", "example.com", "http://example.com/v1", "https://u:p@example.com", "file:///etc/passwd"])
def test_unsafe_addresses_are_refused(bad):
    with pytest.raises(ProviderError):
        providers.check_url(bad)


def test_destination_line():
    s = Settings("nowhere.json")
    assert providers.destination(s.resolve(dict(provider="openai"))) == "Documents will be sent to OpenAI."
    assert "stay on this computer" in providers.destination(s.resolve(dict(provider="ollama")))
    assert "llm.example" in providers.destination(s.resolve(dict(provider="custom", base_url="https://llm.example/v1")))


def test_list_models(tmp_path, fake):
    fake.reply = lambda p, b: (200, dict(data=[dict(id="models/b"), dict(id="a")]))
    assert providers.models(use(tmp_path, fake).resolve()) == ["a", "b"]
