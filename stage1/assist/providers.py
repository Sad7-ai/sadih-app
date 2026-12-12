"""Talk to the AI and voice vendors. Standard library only, so the hosted server still installs four packages.

Every failure becomes AIError with a short code (timeout, unreachable, http_401, bad_reply). The code is all that
leaves this file: a vendor's error text can echo part of the key, so it is never passed on.
"""
import json
import socket
import urllib.error
import urllib.request

UA = "sadih-app/1.0"        # some proxies (RunPod's, Cloudflare's) refuse urllib's default User-Agent


class AIError(Exception):
    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def _post(url: str, headers: dict, body: dict, timeout: float) -> tuple[bytes, str]:
    req = urllib.request.Request(url, data=json.dumps(body, ensure_ascii=False).encode("utf-8"), method="POST",
                                 headers={"Content-Type": "application/json", "User-Agent": UA, **headers})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.read(), r.headers.get("Content-Type", "")
    except urllib.error.HTTPError as e:
        raise AIError(f"http_{e.code}") from None
    except (socket.timeout, TimeoutError):
        raise AIError("timeout") from None
    except urllib.error.URLError as e:
        raise AIError("timeout" if isinstance(e.reason, (socket.timeout, TimeoutError)) else "unreachable") from None
    except OSError:
        raise AIError("unreachable") from None


def _openai_url(base: str, path: str) -> str:
    return (base or "https://api.openai.com/v1").rstrip("/") + path


def _anthropic_url(base: str) -> str:
    b = (base or "https://api.anthropic.com").rstrip("/")
    return b + ("/messages" if b.endswith("/v1") else "/v1/messages")


def chat(c: dict, system: str, user: str, timeout: float) -> str:
    """One question to the chosen model; returns its text."""
    if c["provider"] == "openai":
        raw, _ = _post(_openai_url(c["base"], "/chat/completions"),
                       {"Authorization": f"Bearer {c['key']}"} if c["key"] else {},
                       {"model": c["model"], "temperature": 0.2,
                        "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]},
                       timeout)
        try:
            return json.loads(raw)["choices"][0]["message"]["content"] or ""
        except (ValueError, KeyError, IndexError, TypeError):
            raise AIError("bad_reply") from None
    if c["provider"] == "anthropic":
        raw, _ = _post(_anthropic_url(c["base"]), {"x-api-key": c["key"], "anthropic-version": "2023-06-01"},
                       {"model": c["model"], "max_tokens": 800, "temperature": 0.2, "system": system,
                        "messages": [{"role": "user", "content": user}]},
                       timeout)
        try:
            return "".join(b.get("text", "") for b in json.loads(raw)["content"] if b.get("type") == "text")
        except (ValueError, KeyError, TypeError):
            raise AIError("bad_reply") from None
    raise AIError("no_provider")


def parse_json(text: str) -> dict:
    """Models wrap JSON in ``` fences or a sentence; take the outermost object."""
    a, b = text.find("{"), text.rfind("}")
    if a < 0 or b <= a:
        raise AIError("bad_reply")
    try:
        out = json.loads(text[a:b + 1])
    except ValueError:
        raise AIError("bad_reply") from None
    if not isinstance(out, dict):
        raise AIError("bad_reply")
    return out


def speak(c: dict, text: str, timeout: float) -> tuple[bytes, str]:
    """OpenAI-compatible /audio/speech (OpenAI, Groq and others). Returns the audio and its type."""
    body = {"model": c["model"], "input": text, "response_format": c.get("format") or "mp3"}
    if c["voice"]:
        body["voice"] = c["voice"]
    audio, ctype = _post(_openai_url(c["base"], "/audio/speech"),
                         {"Authorization": f"Bearer {c['key']}"} if c["key"] else {}, body, timeout)
    if not audio or not ctype.startswith("audio/"):
        raise AIError("bad_reply")
    return audio, ctype
