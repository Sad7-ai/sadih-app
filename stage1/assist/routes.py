"""The four /api routes. All need the access code when SADIH_ACCESS_CODE is set (they can spend money), sent as the
X-Sadih-Code header or ?code=. None of them stores or logs what was said: the sessions live on the phone.
"""
import asyncio
import json
import time

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, Response

from . import config, placeholder, prompts, providers
from .providers import AIError

NO_STORE = {"Cache-Control": "no-store"}
MAX_BODY = 256 * 1024
MAX_TEXT = 500                 # one sentence
MAX_LINES = 400                # one session, about 15 minutes of speech


def _json(data: dict, status: int = 200) -> JSONResponse:
    return JSONResponse(data, status_code=status, headers=NO_STORE)


async def _body(req: Request) -> dict | None:
    raw = await req.body()
    if len(raw) > MAX_BODY:
        return None
    try:
        out = json.loads(raw or b"{}")
    except ValueError:
        return None
    return out if isinstance(out, dict) else None


def _text(v, limit: int = MAX_TEXT) -> str:
    return (v if isinstance(v, str) else "").strip()[:limit]


async def _ask(c: dict, system: str, user: dict, limit: float) -> dict:
    """The model's JSON, or AIError. The hard time limit is here; urllib's own timeout is per read."""
    text = await asyncio.wait_for(
        asyncio.to_thread(providers.chat, c, system, json.dumps(user, ensure_ascii=False), limit + 1), limit)
    return providers.parse_json(text)


def _clean_options(raw) -> list[dict]:
    opts = []
    for o in raw if isinstance(raw, list) else []:
        if not isinstance(o, dict):
            continue
        label, say = _text(o.get("label"), 40), _text(o.get("say"), 200)
        if label and say and all(label != x["label"] for x in opts):
            opts.append({"label": label, "say": say})
    if not 2 <= len(opts) <= 3:
        raise AIError("bad_reply")
    return opts


def _session(b: dict) -> dict:
    """Only the fields the summary needs, each trimmed."""
    def num(v):
        return float(v) if isinstance(v, (int, float)) else 0.0
    heard = [{"text": _text(h.get("text")), "q": bool(h.get("q")), "t": num(h.get("t"))}
             for h in (b.get("heard") or [])[:MAX_LINES] if isinstance(h, dict) and _text(h.get("text"))]
    replies = [{"text": _text(r.get("text")), "t": num(r.get("t"))}
               for r in (b.get("replies") or [])[:MAX_LINES] if isinstance(r, dict) and _text(r.get("text"))]
    decisions = [{"question": _text(d.get("question")), "reply": _text(d.get("say") or d.get("reply"))}
                 for d in (b.get("decisions") or [])[:MAX_LINES] if isinstance(d, dict)]
    return {"heard": heard, "replies": replies, "decisions": decisions,
            "started_at": num(b.get("started_at")), "ended_at": num(b.get("ended_at")),
            "tz_offset_min": int(num(b.get("tz_offset_min")))}


def make_router(code_getter) -> APIRouter:
    r = APIRouter()

    def refused(req: Request):
        want = code_getter()
        got = req.headers.get("x-sadih-code") or req.query_params.get("code", "")
        return _json({"error": "bad_code"}, 403) if want and got != want else None

    @r.post("/api/reply-options")
    async def reply_options(req: Request):
        if (no := refused(req)) is not None:
            return no
        b = await _body(req)
        q = _text((b or {}).get("question"))
        if b is None or not q:
            return _json({"error": "bad_request"}, 400)
        context = [_text(x) for x in (b.get("context") or [])[-6:] if _text(x)]
        out = placeholder.reply_options(q)
        out.update(source="placeholder", model=None, ai_error=False)
        c = config.llm()
        if config.llm_on(c):
            t0 = time.perf_counter()
            try:
                got = await _ask(c, prompts.REPLY_OPTIONS, {"task": "reply_options", "question": q, "context": context},
                                 config.timeouts()["options"])
                out = {"options": _clean_options(got.get("options")), "kind": "ai",
                       "source": c["provider"], "model": c["model"], "ai_error": False}
            except (AIError, asyncio.TimeoutError) as e:
                code = getattr(e, "code", "timeout")
                print(f"assist: reply options from {c['provider']} failed ({code}) after "
                      f"{time.perf_counter() - t0:.1f}s, placeholder used")
                out.update(ai_error=True, error=code)
        return _json(out)

    @r.post("/api/next-reply")
    async def next_reply(req: Request):
        """One finished sentence (Revision 7): does the Deaf person need to answer it, and with what. With a real AI,
        the AI decides, in one call, within SADIH_NEXT_TIMEOUT_S. With no AI, or when it fails or is too slow, the old
        rule decides (is_question, from the recogniser) and the placeholder writes the options."""
        if (no := refused(req)) is not None:
            return no
        b = await _body(req)
        sentence = _text((b or {}).get("sentence"))
        if b is None or not sentence:
            return _json({"error": "bad_request"}, 400)
        context = [_text(x) for x in (b.get("context") or [])[-6:] if _text(x)]
        rule = bool(b.get("is_question"))
        out = {"needs_reply": rule, "question": sentence, "options": [], "kind": "rule", "source": "placeholder",
               "model": None, "ai_error": False}
        c = config.llm()
        if config.llm_on(c):
            t0 = time.perf_counter()
            try:
                got = await _ask(c, prompts.NEXT_REPLY, {"task": "next_reply", "sentence": sentence, "context": context},
                                 config.timeouts()["next"])
                needs = got.get("needs_reply")
                if not isinstance(needs, bool):
                    raise AIError("bad_reply")
                out = {"needs_reply": needs, "question": "", "options": [], "kind": "ai", "source": c["provider"],
                       "model": c["model"], "ai_error": False, "ms": round((time.perf_counter() - t0) * 1000)}
                if needs:
                    out.update(question=_text(got.get("question")) or sentence, options=_clean_options(got.get("options")))
            except (AIError, asyncio.TimeoutError) as e:
                code = getattr(e, "code", "timeout")
                print(f"assist: next reply from {c['provider']} failed ({code}) after "
                      f"{time.perf_counter() - t0:.1f}s, the question rule decides")
                out.update(ai_error=True, error=code)
        if out["kind"] == "rule" and out["needs_reply"]:
            out["options"] = placeholder.reply_options(sentence)["options"]
        return _json(out)

    @r.post("/api/summary")
    async def summary(req: Request):
        if (no := refused(req)) is not None:
            return no
        b = await _body(req)
        if b is None:
            return _json({"error": "bad_request"}, 400)
        s = _session(b)
        out = placeholder.summary(s)
        out.update(source="placeholder", model=None, ai_error=False)
        c = config.llm()
        if config.llm_on(c):
            t0 = time.perf_counter()
            user = {"task": "summary", "duration_s": round(max(0.0, s["ended_at"] - s["started_at"]) / 1000),
                    "heard": [{"t": round(h["t"], 1), "text": placeholder.question_text(h["text"], h["q"])}
                              for h in s["heard"]],
                    "replies": [{"t": round(x["t"], 1), "text": x["text"]} for x in s["replies"]],
                    "decisions": [{"question": placeholder.question_text(d["question"]), "reply": d["reply"]}
                                  for d in s["decisions"] if d["question"]]}
            try:
                got = await _ask(c, prompts.SUMMARY, user, config.timeouts()["summary"])
                text = _text(got.get("summary"), 2000)
                said = [_text(x, 300) for x in (got.get("said") or []) if _text(x)][:8] \
                    if isinstance(got.get("said"), list) else []
                if not text:
                    raise AIError("bad_reply")
                out = {"heading": None, "summary": text, "said": said, "source": c["provider"], "model": c["model"],
                       "ai_error": False}
            except (AIError, asyncio.TimeoutError) as e:
                code = getattr(e, "code", "timeout")
                print(f"assist: summary from {c['provider']} failed ({code}) after "
                      f"{time.perf_counter() - t0:.1f}s, placeholder used")
                out.update(ai_error=True, error=code)
        return _json(out)

    @r.post("/api/speak")
    async def speak(req: Request):
        if (no := refused(req)) is not None:
            return no
        b = await _body(req)
        text = _text((b or {}).get("text"), 300)
        if b is None or not text:
            return _json({"error": "bad_request"}, 400)
        c = config.tts()
        if not config.tts_on(c):
            return _json({"error": "device_voice", "tts": "device"}, 409)
        if c["max_chars"] and len(text) > c["max_chars"]:
            # longer than the voice takes (Groq: 200 characters): the phone's own voice says this one. The log gives
            # the length only, never the words.
            print(f"assist: a reply of {len(text)} characters is longer than the server voice takes "
                  f"({c['max_chars']}), so the phone's voice says it")
            return _json({"error": "too_long", "max_chars": c["max_chars"], "tts": "device"}, 413)
        limit = config.timeouts()["speak"]
        try:
            audio, ctype = await asyncio.wait_for(asyncio.to_thread(providers.speak, c, text, limit + 1), limit)
        except (AIError, asyncio.TimeoutError) as e:
            code = getattr(e, "code", "timeout")
            print(f"assist: voice from {c['provider']} failed ({code}), the phone's voice is used")
            return _json({"error": code, "ai_error": True}, 502)
        return Response(audio, media_type=ctype, headers=NO_STORE)

    return r
