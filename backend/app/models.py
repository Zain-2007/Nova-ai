"""Backend-only providers. Credential and transport failures route to local services."""

import json
import os
import re
from threading import Lock
from time import monotonic

import httpx

GEMINI = "https://generativelanguage.googleapis.com/v1beta"
LOCAL = "http://127.0.0.1:8091/v1"
PRIVATE = re.compile(
    r"[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}|\bAIza[\w-]{20,}\b"
    r"|(?<![\d-])(?:\+\d{1,3}[ -]?)?(?:\(?\d{3,4}\)?[ -])\d{3,4}[ -]?\d{3,5}(?![\d-])"
)


def redact(text):
    return PRIVATE.sub("[redacted]", str(text))


def model_score(item):
    name = item.get("name", "").lower()
    if not re.fullmatch(r"models/gemini-[a-z0-9.-]+", name):
        return None
    if "flash" not in name or any(term in name for term in ("audio", "tts", "image", "live", "robotics")):
        return None
    if "generateContent" not in item.get("supportedGenerationMethods", []):
        return None
    version = re.search(r"gemini-(\d+)(?:\.(\d+))?", name)
    numbers = tuple(int(part or 0) for part in version.groups()) if version else (0, 0)
    return ("lite" not in name, "preview" not in name and "experimental" not in name, numbers, item.get("outputTokenLimit", 0))


class Models:
    def __init__(self, enabled=True):
        self.key = (os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")) if enabled else None
        self.local_enabled = enabled and os.getenv("NOVA_LOCAL_MODEL", "1").lower() not in ("0", "false", "off")
        local_token = os.getenv("NOVA_LOCAL_API_KEY")
        self.local_headers = {"Authorization": f"Bearer {local_token}"} if local_token else {}
        self.client = httpx.Client(timeout=httpx.Timeout(20, connect=4), follow_redirects=False, trust_env=False)
        self.lock = Lock()
        self.cached = []
        self.discover_until = 0
        self.cloud_retry = 0
        self.active_cloud = None
        self.active_local = None
        self.local_checked = 0

    def discover(self):
        if not self.key or monotonic() < self.cloud_retry:
            return []
        with self.lock:
            if monotonic() < self.discover_until:
                return self.cached
            items, token = [], None
            for _ in range(10):
                params = {"pageSize": 100}
                if token:
                    params["pageToken"] = token
                response = self.client.get(f"{GEMINI}/models", headers={"x-goog-api-key": self.key}, params=params)
                response.raise_for_status()
                payload = response.json()
                items.extend(item for item in payload.get("models", []) if model_score(item) is not None)
                token = payload.get("nextPageToken")
                if not token:
                    break
            self.cached = [item["name"] for item in sorted(items, key=model_score, reverse=True)]
            self.discover_until = monotonic() + (3600 if self.cached else 60)
            return self.cached

    def local_name(self):
        if not self.local_enabled:
            return None
        with self.lock:
            if monotonic() < self.local_checked:
                return self.active_local
            self.local_checked = monotonic() + 10
            try:
                response = self.client.get(f"{LOCAL}/models", headers=self.local_headers, timeout=1)
                response.raise_for_status()
                self.active_local = response.json()["data"][0]["id"]
            except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError):
                self.active_local = None
            return self.active_local

    def status(self):
        local = self.local_name()
        return {
            "gemini_configured": bool(self.key),
            "gemini": self.active_cloud,
            "offline": local,
            "active": self.active_cloud or local or "Grounded knowledge",
            "mode": "online" if self.active_cloud else "offline",
            "models": [
                {"name": "Gemini Flash", "available": bool(self.active_cloud), "detail": self.active_cloud or ("Awaiting discovery" if self.key else "API key absent")},
                {"name": "CPU language model", "available": bool(local), "detail": local or "Local runtime unavailable"},
                {"name": "Grounded knowledge", "available": True, "detail": "Retrieval and deterministic tools"},
            ],
        }

    def generate(self, instructions, data, max_tokens=320, *, structured=True):
        # Structured data is explicitly untrusted. Redact likely contact identifiers before cloud requests.
        payload = json.dumps(data, ensure_ascii=False) if structured else str(data["question"])
        if not structured:
            instructions = f"{instructions}\nResponse language: {data['language']}."
        config = {"temperature": 0 if structured else .4, "maxOutputTokens": max_tokens}
        if structured:
            config["responseMimeType"] = "application/json"
        try:
            candidates = self.discover()
        except (httpx.HTTPError, ValueError, KeyError, TypeError):
            self.cloud_retry = monotonic() + 60
            candidates = []
        for name in candidates[:3]:
            try:
                result = self.client.post(
                    f"{GEMINI}/{name}:generateContent",
                    headers={"x-goog-api-key": self.key},
                    json={
                        "systemInstruction": {"parts": [{"text": instructions}]},
                        "contents": [{"role": "user", "parts": [{"text": redact(payload)}]}],
                        "generationConfig": config,
                    },
                )
                result.raise_for_status()
                parts = result.json()["candidates"][0]["content"]["parts"]
                content = "".join(part.get("text", "") for part in parts if not part.get("thought"))
                parsed = parse_json(content) if structured else {"answer": content.strip()}
                self.active_cloud = name.removeprefix("models/")
                return parsed, self.active_cloud
            except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError):
                continue
        if candidates:
            self.active_cloud = None
            self.cloud_retry = monotonic() + 60
        local = self.local_name()
        if local:
            try:
                result = self.client.post(
                    f"{LOCAL}/chat/completions",
                    headers=self.local_headers,
                    json={
                        "model": local,
                        "messages": [{"role": "system", "content": instructions}, {"role": "user", "content": payload}],
                        "temperature": 0 if structured else .4,
                        "max_tokens": max_tokens,
                        **({"response_format": {"type": "json_object"}} if structured else {}),
                    },
                )
                result.raise_for_status()
                content = result.json()["choices"][0]["message"]["content"]
                return (parse_json(content) if structured else {"answer": content.strip()}), local
            except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError):
                self.active_local = None
        return {}, None


def parse_json(text):
    value = text.strip().removeprefix("```json").removeprefix("```").removesuffix("```").strip()
    result = json.loads(value)
    if not isinstance(result, dict):
        raise ValueError("Expected an object")
    return result

