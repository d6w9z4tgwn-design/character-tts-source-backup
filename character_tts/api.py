"""HTTP helpers using only the Python standard library."""
import json
from urllib.request import Request, urlopen
from urllib.error import HTTPError, URLError


def request(url, payload=None, headers=None, timeout=60):
    data = None if payload is None else json.dumps(payload, ensure_ascii=False).encode('utf-8')
    req = Request(url, data=data, headers={
        "Content-Type": "application/json",
        "User-Agent": "character-tts/1.0",
        **(headers or {}),
    })
    try:
        with urlopen(req, timeout=timeout) as response:
            return response.read()
    except HTTPError as exc:
        detail = exc.read().decode('utf-8', errors='replace')[:500]
        raise RuntimeError(f"HTTP {exc.code} ({url}): {detail}") from exc
    except URLError as exc:
        raise RuntimeError(f"接続失敗: {url} ({exc.reason})") from exc


def get_json(url, payload=None, **kwargs):
    return json.loads(request(url, payload, **kwargs))
