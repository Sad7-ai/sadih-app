"""A fake AI and voice vendor for tests (ported from Sad7-ai/kitchen, Ziyad, at 53997d0). Answers in the
OpenAI-compatible shape, the Anthropic shape and OpenAI's /audio/speech, so the plug-and-play path can be proven
with no key and no money. Every reply is marked as test text.

  python tools/fake_llm.py --port 8199                 then, in stage1/.env:
      SADIH_LLM_PROVIDER=openai     SADIH_LLM_BASE_URL=http://127.0.0.1:8199/v1   SADIH_LLM_MODEL=fake-model
      SADIH_LLM_API_KEY=fake-key     (anthropic: SADIH_LLM_BASE_URL=http://127.0.0.1:8199)
      SADIH_TTS_PROVIDER=openai     SADIH_TTS_BASE_URL=http://127.0.0.1:8199/v1   SADIH_TTS_MODEL=fake-voice
      SADIH_TTS_API_KEY=fake-key

  --fail            every answer is HTTP 500
  --sleep 8         wait 8 s before every answer (past the server's time limit)
  --require-key     HTTP 401 when the request carries no key
  --wav-only        the voice answers only response_format "wav" (HTTP 400 for anything else), as Groq's Orpheus does
  --say-len 250     every reply option's sentence is padded to 250 characters (a reply too long for the voice)

  next_reply (does a finished sentence need a reply): true when the sentence has ؟, «ولا» or starts with a question
  word, with the sentence and a ؟ as the question; POST /_mode {"reply_to": {"أسبوع": true, "المختبر": false}}
  decides by words in the sentence instead (the sentence as it is is then the question)

  POST /_mode  {"fail": true, "sleep": 3, "wav_only": true, "say_len": 250}   change the behaviour without a restart
  GET  /_last                               the last request: path, headers, JSON body
  GET  /_count                              how many requests per path
"""
import argparse
import io
import json
import math
import struct
import sys
import threading
import time
import wave
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import utf8  # noqa: F401,E402

MODE = {"fail": False, "sleep": 0.0, "require_key": False, "wav_only": False, "say_len": 0, "reply_to": {}}
LAST: dict = {}
COUNT: dict = {}
LOCK = threading.Lock()

OPTIONS = {"options": [{"label": "رد تجريبي 1", "say": "هذا رد تجريبي 1 من خادم الاختبار."},
                       {"label": "رد تجريبي 2", "say": "هذا رد تجريبي 2 من خادم الاختبار."}]}
SUMMARY = {"summary": "ملخص تجريبي من خادم الاختبار، وليس من ذكاء اصطناعي حقيقي.",
           "said": ["نقطة تجريبية من خادم الاختبار."]}


def options() -> dict:
    """The test replies; with say_len, each sentence padded to that many characters."""
    n = int(MODE.get("say_len") or 0)
    if not n:
        return OPTIONS
    pad = " وهذه جملة طويلة من خادم الاختبار"
    out = []
    for o in OPTIONS["options"]:
        say = o["say"]
        while len(say) < n:
            say += pad
        out.append({"label": o["label"], "say": say[:n]})
    return {"options": out}


def tone_wav(seconds: float = 0.6, hz: float = 440.0, rate: int = 16000) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(b"".join(struct.pack("<h", int(6000 * math.sin(2 * math.pi * hz * i / rate)))
                               for i in range(int(seconds * rate))))
    return buf.getvalue()


Q_WORDS = {"وين", "ليش", "كيف", "هل", "متى", "كم", "ماذا", "وش", "ايش", "إيش", "مين", "تبي", "تبغى"}


def user_of(messages: list) -> dict:
    for m in reversed(messages or []):
        if m.get("role") == "user":
            try:
                out = json.loads(m.get("content") or "{}")
                return out if isinstance(out, dict) else {}
            except (ValueError, AttributeError):
                return {}
    return {}


def task_of(messages: list) -> str:
    return user_of(messages).get("task", "")


def answer(messages: list) -> dict:
    """What the fake model says to one request, by its task."""
    u = user_of(messages)
    if u.get("task") == "reply_options":
        return options()
    if u.get("task") == "next_reply":
        sentence = str(u.get("sentence", "")).strip()
        first = sentence.split()[0] if sentence.split() else ""
        needs = "؟" in sentence or " ولا " in f" {sentence} " or first in Q_WORDS
        question = sentence if sentence.endswith("؟") else sentence + "؟"
        for words, verdict in (MODE.get("reply_to") or {}).items():
            if words in sentence:
                needs, question = bool(verdict), sentence
        return {"needs_reply": needs, "question": question if needs else "", "options": options()["options"] if needs else []}
    return SUMMARY


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):       # quiet
        pass

    def _send(self, status: int, body: bytes, ctype: str = "application/json"):
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _json(self, status: int, data):
        self._send(status, json.dumps(data, ensure_ascii=False).encode("utf-8"))

    def do_GET(self):
        if self.path == "/_last":
            return self._json(200, LAST)
        if self.path == "/_count":
            return self._json(200, COUNT)
        return self._json(404, {"error": "not found"})

    def do_POST(self):
        raw = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        try:
            body = json.loads(raw or b"{}")
        except ValueError:
            body = {}
        if self.path == "/_mode":
            MODE.update({k: body[k] for k in ("fail", "sleep", "require_key", "wav_only", "say_len", "reply_to")
                         if k in body})
            return self._json(200, MODE)
        with LOCK:
            LAST.clear()
            LAST.update(path=self.path, headers={k.lower(): v for k, v in self.headers.items()}, body=body)
            COUNT[self.path] = COUNT.get(self.path, 0) + 1
        if MODE["sleep"]:
            time.sleep(float(MODE["sleep"]))
        if MODE["fail"]:
            return self._json(500, {"error": {"message": "fake server told to fail"}})
        key = self.headers.get("Authorization", "").removeprefix("Bearer ").strip() or self.headers.get("x-api-key", "")
        if MODE["require_key"] and not key:
            return self._json(401, {"error": {"message": "no key"}})

        if self.path.endswith("/chat/completions"):
            out = answer(body.get("messages"))
            return self._json(200, {"id": "chatcmpl-test", "object": "chat.completion", "model": body.get("model"),
                                    "choices": [{"index": 0, "finish_reason": "stop",
                                                 "message": {"role": "assistant",
                                                             "content": json.dumps(out, ensure_ascii=False)}}]})
        if self.path.endswith("/messages"):
            out = answer(body.get("messages"))
            text = "```json\n" + json.dumps(out, ensure_ascii=False) + "\n```"     # models do wrap it like this
            return self._json(200, {"id": "msg_test", "type": "message", "role": "assistant",
                                    "model": body.get("model"), "stop_reason": "end_turn",
                                    "content": [{"type": "text", "text": text}]})
        if self.path.endswith("/audio/speech"):
            if MODE["wav_only"] and body.get("response_format") != "wav":
                return self._json(400, {"error": {"message": "response_format must be wav"}})
            return self._send(200, tone_wav(), "audio/wav")
        return self._json(404, {"error": "not found"})


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8199)
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--fail", action="store_true")
    ap.add_argument("--sleep", type=float, default=0.0)
    ap.add_argument("--require-key", action="store_true")
    ap.add_argument("--wav-only", action="store_true")
    ap.add_argument("--say-len", type=int, default=0)
    a = ap.parse_args()
    MODE.update(fail=a.fail, sleep=a.sleep, require_key=a.require_key, wav_only=a.wav_only, say_len=a.say_len)
    srv = ThreadingHTTPServer((a.host, a.port), Handler)
    print(f"fake AI + voice on http://{a.host}:{a.port}  (test text only)", flush=True)
    srv.serve_forever()


if __name__ == "__main__":
    main()
