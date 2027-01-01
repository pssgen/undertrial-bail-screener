"""AI provider settings and calls. Keys stay in the local data folder and are never sent back to the browser."""
import base64, io, ipaddress, json, os, pathlib, re, threading, urllib.error, urllib.request
from urllib.parse import urlparse

PROVIDERS = {
    "openai": dict(label="OpenAI", kind="openai", url="https://api.openai.com/v1"),
    "anthropic": dict(label="Anthropic", kind="anthropic", url="https://api.anthropic.com"),
    "google": dict(label="Google Gemini", kind="openai", url="https://generativelanguage.googleapis.com/v1beta/openai"),
    "mistral": dict(label="Mistral", kind="openai", url="https://api.mistral.ai/v1"),
    "groq": dict(label="Groq", kind="openai", url="https://api.groq.com/openai/v1"),
    "deepseek": dict(label="DeepSeek", kind="openai", url="https://api.deepseek.com/v1"),
    "xai": dict(label="xAI", kind="openai", url="https://api.x.ai/v1"),
    "openrouter": dict(label="OpenRouter", kind="openai", url="https://openrouter.ai/api/v1"),
    "ollama": dict(label="Ollama", kind="ollama", url="http://127.0.0.1:11434"),
    "lmstudio": dict(label="LM Studio", kind="openai", url="http://127.0.0.1:1234/v1"),
    "custom": dict(label="Custom endpoint", kind="openai", url=""),
}
LOCAL_CTX = 16384
MAX_IMAGE_PAGES = 20


class ProviderError(Exception):
    """Message is shown to the user as is, so it must never hold a key."""


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):   # a redirect would carry the key to another host
        return None


_open = urllib.request.build_opener(_NoRedirect).open


def is_this_computer(url):
    host = urlparse(url).hostname or ""
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return host == "localhost" or host.endswith(".localhost")


def check_url(url):
    url = (url or "").strip().rstrip("/")
    u = urlparse(url)
    if u.scheme not in ("http", "https") or not u.hostname or u.username or u.query or u.fragment:
        raise ProviderError("Enter the base URL in full, for example https://example.com/v1.")
    if u.scheme == "http" and not is_this_computer(url):
        raise ProviderError("Use https for an address outside this computer, so the key and document are encrypted.")
    return url


class Settings:
    def __init__(self, path):
        self.path, self.lock = pathlib.Path(path), threading.Lock()
        self.d = json.loads(self.path.read_text(encoding="utf-8")) if self.path.exists() else {}

    def resolve(self, change=None):
        """The saved settings with unsaved changes on top: -> dict(provider, kind, label, url, model, key)"""
        c = {**{k: self.d.get(k, "") for k in ("provider", "model", "base_url")}, **{k: str(v or "").strip() for k, v in (change or {}).items()}}
        p = PROVIDERS.get(c["provider"])
        if not p:
            raise ProviderError("Choose an AI provider in Settings first.")
        url = check_url(c["base_url"] if c["provider"] in ("custom", "ollama", "lmstudio") and c["base_url"] else p["url"])
        # a saved key belongs to one provider at one address; it is never offered to another
        key = c.get("key") or self.d.get("keys", {}).get(f"{c['provider']} {url}", "")
        label = p["label"] if c["provider"] != "custom" else urlparse(url).hostname
        return dict(provider=c["provider"], kind=p["kind"], label=label, url=url, model=c["model"], key=key)

    def save(self, change):
        with self.lock:
            r = self.resolve(change)
            if not r["model"]:
                raise ProviderError("Choose a model.")
            keys = self.d.get("keys", {})
            if change.get("key"):
                keys[f"{r['provider']} {r['url']}"] = r["key"]
            self.d = dict(provider=r["provider"], model=r["model"], base_url=r["url"], keys=keys)
            self._write()

    def forget_key(self):
        with self.lock:
            r = self.resolve()
            self.d.get("keys", {}).pop(f"{r['provider']} {r['url']}", None)
            self._write()

    def _write(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.touch(mode=0o600)
        tmp.write_text(json.dumps(self.d, indent=1), encoding="utf-8")
        os.replace(tmp, self.path)

    def public(self):
        out = dict(providers=[dict(id=k, label=v["label"], url=v["url"], custom_url=k in ("custom", "ollama", "lmstudio")) for k, v in PROVIDERS.items()],
                   provider=self.d.get("provider", ""), model=self.d.get("model", ""), base_url=self.d.get("base_url", ""), has_key=False, ready=False, destination="")
        try:
            r = self.resolve()
            out.update(has_key=bool(r["key"]), ready=bool(r["model"]), destination=destination(r))
        except ProviderError:
            pass
        return out


def destination(r):
    return f"Documents stay on this computer ({r['label']})." if is_this_computer(r["url"]) else f"Documents will be sent to {r['label']}."


def _explain(r, code, detail=""):
    if code in (401, 403):
        return f"{r['label']} rejected the key. Check it in Settings."
    if code == 404:
        return f"{r['label']} could not find the model '{r['model']}' at this address."
    if code == 402:
        return f"{r['label']} says the account has no credit."
    if code == 429:
        return f"{r['label']} is limiting requests or the account is out of quota. Try again later."
    if code >= 500:
        return f"{r['label']} is having trouble ({code}). Try again later."
    if 300 <= code < 400:
        return f"{r['label']} redirected the request elsewhere, so nothing was sent on. Check the base URL."
    if r["key"]:
        detail = detail.replace(r["key"], "[key]")
    return f"{r['label']} refused the request ({code}). {detail[:200]}".strip()


def _http(r, path, body=None, timeout=60, beta=""):
    h = {"Content-Type": "application/json", "User-Agent": "undertrial-screener"}
    if r["kind"] == "anthropic":
        h.update({"x-api-key": r["key"], "anthropic-version": "2023-06-01"}, **({"anthropic-beta": beta} if beta else {}))
    elif r["key"]:
        h["Authorization"] = "Bearer " + r["key"]
    req = urllib.request.Request(r["url"] + path, json.dumps(body).encode() if body is not None else None, h)
    try:
        with _open(req, timeout=timeout) as x:
            return json.load(x)
    except urllib.error.HTTPError as e:
        try:
            d = json.loads(e.read())
            d = d[0] if isinstance(d, list) else d
            d = d.get("error", d)
            detail = d.get("message", "") if isinstance(d, dict) else str(d)
        except Exception:
            detail = ""
        err = ProviderError(_explain(r, e.code, str(detail)))
        err.code = e.code
        raise err from None
    except (urllib.error.URLError, TimeoutError, ConnectionError):
        raise ProviderError(f"Could not reach {r['label']}. " + ("Is it running?" if is_this_computer(r["url"]) else "Check the address and your connection.")) from None
    except ValueError:
        raise ProviderError(f"{r['label']} sent a reply this app cannot read. Check the base URL.") from None


def models(r):
    """Model names the provider offers, for the picker."""
    if r["kind"] == "anthropic":
        return [m["id"] for m in _http(r, "/v1/models?limit=100", timeout=20).get("data", [])]
    if r["kind"] == "ollama":
        return [m["name"] for m in _http(r, "/api/tags", timeout=10).get("models", [])]
    d = _http(r, "/models", timeout=20)
    rows = d.get("data", []) if isinstance(d, dict) else d
    return sorted({re.sub(r"^models/", "", str(m.get("id") or "")) for m in rows if isinstance(m, dict)} - {""})


def test(r):
    """A tiny real request with no case data in it."""
    if not r["model"]:
        raise ProviderError("Choose a model first.")
    ask = "Reply with the word OK."
    if r["kind"] == "anthropic":
        _http(r, "/v1/messages", dict(model=r["model"], max_tokens=1000, messages=[dict(role="user", content=ask)]), timeout=90)
    elif r["kind"] == "ollama":
        _http(r, "/api/chat", dict(model=r["model"], stream=False, messages=[dict(role="user", content=ask)], options=dict(num_predict=5)), timeout=180)
    else:
        d = _http(r, "/chat/completions", dict(model=r["model"], messages=[dict(role="user", content=ask)]), timeout=90)
        if not isinstance(d, dict) or not d.get("choices"):
            raise ProviderError(f"{r['label']} answered, but not in the expected format. Check the base URL.")
    return f"Connected to {r['label']}. {destination(r)}"


def _inline(s, defs=None):
    """Resolve $ref so that stricter providers accept the schema."""
    defs = defs or s.get("$defs", {})
    if isinstance(s, list):
        return [_inline(x, defs) for x in s]
    if not isinstance(s, dict):
        return s
    if "$ref" in s:
        return {**_inline(defs[s["$ref"].split("/")[-1]], defs), **{k: v for k, v in s.items() if k != "$ref"}}
    out = {k: _inline(v, defs) for k, v in s.items() if k not in ("$defs", "title") or (k == "title" and isinstance(v, dict))}
    if out.get("type") == "object":
        out["additionalProperties"] = False
    return out


def page_images(blob, numbers):
    import pypdfium2
    if len(numbers) > MAX_IMAGE_PAGES:
        raise ProviderError(f"This document has {len(numbers)} scanned pages; the limit is {MAX_IMAGE_PAGES}. Nothing was sent. Upload only the pages you need.")
    pdf, out = pypdfium2.PdfDocument(blob), []
    for n in numbers:
        buf = io.BytesIO()
        pdf[n - 1].render(scale=2).to_pil().convert("RGB").save(buf, "JPEG", quality=85)
        out.append(base64.b64encode(buf.getvalue()).decode())
    return out


def read_json(r, system, pages, schema_model, blob=None, scanned=()):
    """Ask for facts in the shape of schema_model. Never cuts a document short: it refuses instead."""
    if not r["model"]:
        raise ProviderError("Choose a model in Settings first.")
    text = "\n".join(f"[page {i + 1}]\n{p}" for i, p in enumerate(pages))
    prompt = f"<document>\n{text}\n</document>\n\nCopy out the facts from this document."
    images = page_images(blob, scanned) if scanned and blob else []
    schema = _inline(schema_model.model_json_schema())
    label = r["label"]

    def parsed(raw):
        raw = re.sub(r"^\s*```(?:json)?|```\s*$", "", re.sub(r"(?s)^.*</think>", "", raw or "")).strip()
        try:
            return schema_model.model_validate_json(raw)
        except ValueError:
            raise ProviderError(f"{label} gave an incomplete answer. Nothing was saved. Try again or choose another model.") from None

    if r["kind"] == "anthropic":
        content = [dict(type="image", source=dict(type="base64", media_type="image/jpeg", data=i)) for i in images] + [dict(type="text", text=prompt)]
        kw = dict(model=r["model"], max_tokens=16000, system=system, messages=[dict(role="user", content=content)],
                  output_config=dict(format=dict(type="json_schema", schema=schema)))
        beta = ""
        if re.match(r"claude-(opus-5|fable-5|sonnet-5-[56])", r["model"]):   # lets another model answer if this one declines
            beta, kw["fallbacks"] = "server-side-fallback-2026-07-01", "default"
        m = _http(r, "/v1/messages", kw, timeout=600, beta=beta)
        if m.get("stop_reason") != "end_turn":
            raise ProviderError(f"{label} did not finish reading ({m.get('stop_reason')}). Nothing was saved.")
        return parsed("".join(b.get("text", "") for b in m.get("content", []) if b.get("type") == "text"))

    if r["kind"] == "ollama":
        if images and "vision" not in _http(r, "/api/show", dict(model=r["model"]), 20).get("capabilities", []):
            raise ProviderError(f"Some pages are scans, and {r['model']} cannot see images. Choose a model that can, or use a copy with text.")
        if len(text) / 3 > LOCAL_CTX - 5000:
            raise ProviderError(f"This document is too long for a local model here ({len(text):,} characters). Nothing was cut or saved. Upload only the pages you need.")
        msg = dict(role="user", content=prompt, **(dict(images=images) if images else {}))
        d = _http(r, "/api/chat", dict(model=r["model"], stream=False, format=schema, options=dict(temperature=0, num_ctx=LOCAL_CTX),
                                       messages=[dict(role="system", content=system), msg]), timeout=1800)
        return parsed(d.get("message", {}).get("content"))

    user = [dict(type="image_url", image_url=dict(url="data:image/jpeg;base64," + i)) for i in images]
    shape = "\n\nAnswer with one JSON object that follows this JSON Schema, and nothing else:\n" + json.dumps(schema)
    last = None
    for fmt in (dict(type="json_schema", json_schema=dict(name="case_facts", strict=True, schema=schema)), dict(type="json_object"), None):
        t = prompt + ("" if fmt and fmt["type"] == "json_schema" else shape)
        body = dict(model=r["model"], messages=[dict(role="system", content=system), dict(role="user", content=user + [dict(type="text", text=t)] if user else t)])
        if fmt:
            body["response_format"] = fmt
        try:
            d = _http(r, "/chat/completions", body, timeout=1800 if is_this_computer(r["url"]) else 300)
        except ProviderError as e:
            if getattr(e, "code", 0) in (400, 422):   # many compatible servers lack one of these formats
                last = e
                continue
            raise
        ch = (d.get("choices") or [{}])[0] if isinstance(d, dict) else {}
        if ch.get("finish_reason") in ("length", "content_filter"):
            raise ProviderError(f"{label} did not finish reading ({ch['finish_reason']}). Nothing was saved.")
        return parsed((ch.get("message") or {}).get("content"))
    raise last
