"""Ported from Sad7-ai/kitchen (Ziyad), stage1/tests/test_assist.py at 53997d0; only the list of pages checked for
the key changed (our /sadih files).

The AI routes (assist/): placeholders with no key, both AI shapes and the server voice against tools/fake_llm.py,
failures and time limits falling back to the placeholder, the access code on all three routes, and a key that never
leaves the server. About 25 s (one AI answer is made to sleep past the 6 s limit).

  python tests/test_assist.py
"""
import json
import os
import re
import socket
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import utf8  # noqa: F401,E402

import requests  # noqa: E402

from assist import config, placeholder, prompts  # noqa: E402

KEY = "qa-dummy-key-123"   # not a real key; the test checks it never leaves the server
CODE = "qa-code-7"
FAILS: list[str] = []
# every AI and voice variable, so a developer's own stage1/.env can never leak into these servers
AI_VARS = ["SADIH_LLM_PROVIDER", "SADIH_LLM_API_KEY", "SADIH_LLM_MODEL", "SADIH_LLM_BASE_URL", "SADIH_TTS_PROVIDER",
           "SADIH_TTS_API_KEY", "SADIH_TTS_MODEL", "SADIH_TTS_VOICE", "SADIH_TTS_BASE_URL", "SADIH_TTS_FORMAT",
           "SADIH_TTS_MAX_CHARS", "SADIH_NEXT_TIMEOUT_S", "SADIH_OPTIONS_TIMEOUT_S",
           "SADIH_SUMMARY_TIMEOUT_S", "SADIH_SPEAK_TIMEOUT_S", "SADIH_ACCESS_CODE"]


def check(name, ok, detail=""):
    print(("ok   " if ok else "FAIL ") + name + (f"   {detail}" if detail != "" and not ok else ""))
    if not ok:
        FAILS.append(name)


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def wait(url, secs=25):
    t = time.time()
    while time.time() - t < secs:
        try:
            return requests.get(url, timeout=1)
        except requests.RequestException:
            time.sleep(0.2)
    raise SystemExit(f"timeout waiting for {url}")


class Server:
    def __init__(self, **env):
        self.port = free_port()
        full = {k: v for k, v in os.environ.items() if k not in AI_VARS}
        full.update({k: "" for k in AI_VARS}, PYTHONUTF8="1", PYTHONUNBUFFERED="1", SADIH_LOG_TRANSCRIPTS="0",
                    SADIH_MODEL_URL="")
        full.update(env)
        self.p = subprocess.Popen([sys.executable, "server.py", "--mock", "--port", str(self.port)], cwd=ROOT, env=full,
                                  stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8")
        self.base = f"http://127.0.0.1:{self.port}"

    def __enter__(self):
        wait(self.base + "/healthz")
        return self

    def __exit__(self, *a):
        self.p.terminate()
        try:
            self.log = self.p.communicate(timeout=5)[0]
        except subprocess.TimeoutExpired:
            self.p.kill()
            self.log = ""

    def post(self, path, body, code=None, timeout=20):
        h = {"X-Sadih-Code": code} if code else {}
        return requests.post(self.base + path, json=body, headers=h, timeout=timeout)

    def config(self):
        return requests.get(self.base + "/config", timeout=5).json()


SESSION = {"started_at": 1795000000000, "ended_at": 1795000192000, "tz_offset_min": -180,
           "heard": [{"text": "أمس رحت للمستشفى", "q": False, "t": 3.1}, {"text": "وين المختبر", "q": True, "t": 9.0},
                     {"text": "ماذا تريد ان تشرب", "q": False, "t": 17.2}, {"text": "شاي ولا قهوة", "q": True, "t": 19.4}],
           "replies": [{"text": "شاي، لو سمحت.", "t": 22.0}],
           "decisions": [{"question": "شاي ولا قهوة؟", "chosen": "شاي", "say": "شاي، لو سمحت.", "t": 22.0}]}


def unit_tests():
    print("— placeholder rules")
    cases = {
        "تشرب شاي ولا قهوة؟": ("choice", [("شاي", "شاي، لو سمحت."), ("قهوة", "قهوة، لو سمحت.")]),
        "شاي ولا قهوة؟": ("choice", [("شاي", "شاي، لو سمحت."), ("قهوة", "قهوة، لو سمحت.")]),
        "تبي عصير برتقال ولا عصير تفاح ولا ماء؟": ("choice", [("عصير برتقال", "عصير برتقال، لو سمحت."),
                                                             ("عصير تفاح", "عصير تفاح، لو سمحت."), ("ماء", "ماء، لو سمحت.")]),
        "هل تريد شاي أم قهوة؟": ("choice", [("شاي", "شاي، لو سمحت."), ("قهوة", "قهوة، لو سمحت.")]),
        "تبغى ماء؟": ("yesno", [("نعم", "نعم."), ("لا", "لا، شكرًا.")]),
        "هل عندك موعد؟": ("yesno", [("نعم", "نعم."), ("لا", "لا، شكرًا.")]),
        "تبي شاي ولا لا؟": ("yesno", [("نعم", "نعم."), ("لا", "لا، شكرًا.")]),
        "وين المختبر؟": ("help", [("أعد لو سمحت", "ممكن تعيد لو سمحت؟"), ("اكتبها لي", "ممكن تكتبها لي؟")]),
        "ماذا تريد ان تشرب": ("help", [("أعد لو سمحت", "ممكن تعيد لو سمحت؟"), ("اكتبها لي", "ممكن تكتبها لي؟")]),
        "كم عمرك؟": ("help", [("أعد لو سمحت", "ممكن تعيد لو سمحت؟"), ("اكتبها لي", "ممكن تكتبها لي؟")]),
    }
    for q, (kind, want) in cases.items():
        got = placeholder.reply_options(q)
        check(f"«{q}» -> {kind}: {', '.join(w[0] for w in want)}",
              got["kind"] == kind and [(o["label"], o["say"]) for o in got["options"]] == want, got)
    for q in cases:     # a label is always the question's own words, or one of the fixed replies
        words = set(placeholder.norm(w) for w in q.split())
        for o in placeholder.reply_options(q)["options"]:
            fixed = o["label"] in ("نعم", "لا", "أعد لو سمحت", "اكتبها لي")
            check(f"«{o['label']}» comes from «{q}» or is a fixed reply",
                  fixed or all(placeholder.norm(w) in words for w in o["label"].split()))

    print("— placeholder summary: facts only")
    s = placeholder.summary(SESSION)
    text = "\n".join([s["heading"], s["summary"], *s["said"]])
    check("headed «ملخص تجريبي: الذكاء الاصطناعي غير مربوط»", s["heading"] == "ملخص تجريبي: الذكاء الاصطناعي غير مربوط")
    check("the date, on the phone's own clock (Riyadh)", "التاريخ: الأربعاء 18 نوفمبر 2026" in s["summary"], s["summary"])
    check("the start time", "البداية: 2:06 م" in s["summary"], s["summary"])
    check("the length", "المدة: 3 دقائق و12 ثانية" in s["summary"], s["summary"])
    check("how many sentences were heard", "الجمل المسموعة: 4" in s["summary"], s["summary"])
    said_text = " ".join(placeholder.question_text(h["text"], h["q"]) for h in SESSION["heard"]) \
        + " " + " ".join(r["text"] for r in SESSION["replies"])
    quotes = [q.split("«", 1)[1].rstrip("»") for q in s["said"] if "«" in q]
    check("quotes the two questions and the reply, in order",
          quotes == ["وين المختبر؟", "شاي ولا قهوة؟", "شاي، لو سمحت."], quotes)
    check("every quoted sentence is in the session's own text", all(q in said_text for q in quotes), quotes)
    many = dict(SESSION, heard=[{"text": f"سؤال رقم {i}", "q": True, "t": i} for i in range(8)], replies=[])
    check("at most five questions", sum("سُئلت" in x for x in placeholder.summary(many)["said"]) == 5)
    check("no questions is said plainly",
          placeholder.summary(dict(SESSION, heard=SESSION["heard"][:1], replies=[]))["said"] == ["لم تُسمع أسئلة."])
    check("durations in Arabic", [placeholder.duration(x) for x in (0, 1, 2, 5, 45, 60, 121, 900)] ==
          ["أقل من ثانية", "ثانية واحدة", "ثانيتان", "5 ثوانٍ", "45 ثانية", "دقيقة واحدة", "دقيقتان وثانية واحدة",
           "15 دقيقة"])
    check("no em dash anywhere in the placeholder text", "—" not in text)

    print("— the reply prompts (Revisions 6 and 7)")
    both = prompts.REPLY_OPTIONS + prompts.NEXT_REPLY
    check("«say» is the Deaf person's own answer, in the first person, never the question again",
          all("بصيغة المتكلم" in x and "لا تكرر السؤال" in x for x in (prompts.REPLY_OPTIONS, prompts.NEXT_REPLY)))
    words = set(re.findall(r"[\u0600-\u06FF]+", both))
    check("no example sentence in either prompt: no quoted Arabic, no drinks or places", "«" not in both
          and not words & {"شاي", "قهوة", "ماء", "عصير", "المختبر", "الدكتور", "تشرب"}, words & {"شاي", "قهوة", "ماء"})
    check("the next-reply prompt asks for needs_reply, question and options, and says when it is false",
          all(k in prompts.NEXT_REPLY for k in ('"needs_reply"', '"question"', '"options"', "false", "شخصًا آخر")))

    print("— settings")
    saved = {k: os.environ.pop(k, None) for k in AI_VARS}
    try:
        check("default: placeholder AI, the phone's voice", config.ai_label() == "placeholder" and config.tts_label() == "device")
        check("default time limits 6 / 30 / 10 s, and 1.6 s for next-reply",
              config.timeouts() == {"options": 6, "summary": 30, "speak": 10, "next": 1.6})
        os.environ.update(SADIH_LLM_PROVIDER="openai", SADIH_LLM_API_KEY=KEY)
        check("a provider without a model stays on the placeholder, and names what is missing",
              config.ai_label() == "placeholder" and config.ai_missing() == ["SADIH_LLM_MODEL"], config.ai_missing())
        os.environ.update(SADIH_LLM_MODEL="m1")
        check("key + model: the provider and model, never the key", config.ai_label() == "openai · m1")
        os.environ.update(SADIH_LLM_PROVIDER="anthropic", SADIH_LLM_API_KEY="")
        check("anthropic with no key: placeholder", config.ai_label() == "placeholder"
              and config.ai_missing() == ["SADIH_LLM_API_KEY"])
        os.environ.update(SADIH_LLM_PROVIDER="openai", SADIH_LLM_BASE_URL="http://127.0.0.1:9/v1")
        check("openai on a local server needs no key", config.ai_label() == "openai · m1")
        t = config.tts()
        check("voice defaults: mp3, no length limit of its own, no names shown",
              t["format"] == "mp3" and t["max_chars"] == 0 and config.tts_names() == {"tts_model": "", "tts_voice": ""}, t)
        os.environ.update(SADIH_TTS_PROVIDER="openai", SADIH_TTS_API_KEY=KEY, SADIH_TTS_MODEL="canopylabs/orpheus-arabic-saudi",
                          SADIH_TTS_VOICE="fahad", SADIH_TTS_FORMAT=" WAV ", SADIH_TTS_MAX_CHARS="200")
        t = config.tts()
        check("SADIH_TTS_FORMAT=wav and SADIH_TTS_MAX_CHARS=200 (Groq's Orpheus)", t["format"] == "wav" and t["max_chars"] == 200, t)
        check("settings get the voice's model and name, never the key",
              config.tts_names() == {"tts_model": "canopylabs/orpheus-arabic-saudi", "tts_voice": "fahad"})
        os.environ.update(SADIH_TTS_FORMAT="wav; rm -rf", SADIH_TTS_MAX_CHARS="lots")
        t = config.tts()
        check("a format that is not a plain word falls back to mp3; a limit that is not a number means none",
              t["format"] == "mp3" and t["max_chars"] == 0, t)
    finally:
        for k in AI_VARS:
            os.environ.pop(k, None)
            if saved[k] is not None:
                os.environ[k] = saved[k]


def main():
    unit_tests()
    out = ROOT / "out"
    before = set(out.rglob("*")) if out.exists() else set()

    fport = free_port()
    fake = subprocess.Popen([sys.executable, str(ROOT / "tools" / "fake_llm.py"), "--port", str(fport)],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    fbase = f"http://127.0.0.1:{fport}"
    try:
        wait(fbase + "/_count")
        mode = lambda **m: requests.post(fbase + "/_mode", json=m, timeout=5)  # noqa: E731
        last = lambda: requests.get(fbase + "/_last", timeout=5).json()        # noqa: E731

        print("— no key: placeholders, and the access code on every route")
        with Server(SADIH_ACCESS_CODE=CODE) as s:
            cf = s.config()
            check("/config: ai placeholder, voice device", cf.get("ai") == "placeholder" and cf.get("tts") == "device", cf)
            for path, body in (("/api/reply-options", {"question": "تشرب شاي ولا قهوة؟"}),
                               ("/api/summary", SESSION), ("/api/speak", {"text": "شاي، لو سمحت."})):
                no, wrong = s.post(path, body), s.post(path, body, code="nope")
                check(f"{path} refuses no code and a wrong code",
                      no.status_code == 403 and wrong.status_code == 403 and no.json() == {"error": "bad_code"},
                      (no.status_code, wrong.status_code))
            r = s.post("/api/reply-options", {"question": "تشرب شاي ولا قهوة؟"}, code=CODE).json()
            check("options: شاي, قهوة from the placeholder", [o["label"] for o in r["options"]] == ["شاي", "قهوة"]
                  and r["source"] == "placeholder" and r["ai_error"] is False, r)
            check("?code= works too", requests.post(s.base + "/api/reply-options?code=" + CODE,
                                                    json={"question": "تبغى ماء؟"}, timeout=5).status_code == 200)
            r = s.post("/api/summary", SESSION, code=CODE).json()
            check("summary: the placeholder, marked as such", r["source"] == "placeholder"
                  and r["heading"] == placeholder.HEADING and r["said"], r)
            r = s.post("/api/speak", {"text": "شاي، لو سمحت."}, code=CODE)
            check("speak with no server voice: 409 device_voice", r.status_code == 409 and r.json()["error"] == "device_voice")
            r = s.post("/api/reply-options", {"question": ""}, code=CODE)
            check("an empty question is a 400", r.status_code == 400)
            r = requests.post(s.base + "/api/summary", data=b"x" * 300_000, headers={"X-Sadih-Code": CODE}, timeout=5)
            check("a huge body is refused", r.status_code == 400)

        print("— openai shape, at the fake server")
        ai_env = dict(SADIH_LLM_PROVIDER="openai", SADIH_LLM_BASE_URL=fbase + "/v1", SADIH_LLM_API_KEY=KEY,
                      SADIH_LLM_MODEL="fake-model", SADIH_TTS_PROVIDER="openai", SADIH_TTS_BASE_URL=fbase + "/v1",
                      SADIH_TTS_API_KEY=KEY, SADIH_TTS_MODEL="fake-voice", SADIH_TTS_VOICE="v1",
                      SADIH_SUMMARY_TIMEOUT_S="3")
        with Server(**ai_env) as s:
            cf = s.config()
            check("/config names provider and model", cf.get("ai") == "openai · fake-model" and cf.get("tts") == "openai", cf)
            replies = []
            r = s.post("/api/reply-options", {"question": "تشرب شاي ولا قهوة؟", "context": ["ماذا تريد ان تشرب"]})
            replies.append(r.text)
            j = r.json()
            check("options come from the AI, marked with its model", j["source"] == "openai" and j["model"] == "fake-model"
                  and j["options"][0]["label"] == "رد تجريبي 1" and j["ai_error"] is False, j)
            L = last()
            user = json.loads(L["body"]["messages"][1]["content"])
            check("the request: model, bearer key, the Arabic prompt, the question and context",
                  L["path"] == "/v1/chat/completions" and L["body"]["model"] == "fake-model"
                  and L["headers"].get("authorization") == f"Bearer {KEY}"
                  and "صادِح" in L["body"]["messages"][0]["content"] and user["question"] == "تشرب شاي ولا قهوة؟"
                  and user["context"] == ["ماذا تريد ان تشرب"], L)
            r = s.post("/api/summary", SESSION)
            replies.append(r.text)
            j = r.json()
            check("the summary comes from the AI", j["source"] == "openai" and "خادم الاختبار" in j["summary"]
                  and j["said"] and not j.get("heading"), j)
            check("the AI got the session as JSON", json.loads(last()["body"]["messages"][1]["content"])["task"] == "summary")
            r = s.post("/api/speak", {"text": "شاي، لو سمحت."})
            check("the server voice: audio from /audio/speech", r.status_code == 200
                  and r.headers["content-type"].startswith("audio/") and r.content[:4] == b"RIFF")
            L = last()
            check("the voice request: model, voice, text, key", L["path"] == "/v1/audio/speech"
                  and L["body"] == {"model": "fake-voice", "input": "شاي، لو سمحت.", "response_format": "mp3", "voice": "v1"}
                  and L["headers"].get("authorization") == f"Bearer {KEY}", L)

            mode(fail=True)
            t0 = time.time()
            r = s.post("/api/reply-options", {"question": "تشرب شاي ولا قهوة؟"})
            replies.append(r.text)
            j = r.json()
            check("AI error: the placeholder, with ai_error", j["ai_error"] is True and j["source"] == "placeholder"
                  and [o["label"] for o in j["options"]] == ["شاي", "قهوة"] and j.get("error") == "http_500", j)
            r = s.post("/api/summary", SESSION)
            replies.append(r.text)
            j = r.json()
            check("AI error on the summary: the placeholder, with ai_error",
                  j["ai_error"] is True and j["heading"] == placeholder.HEADING, j)
            r = s.post("/api/speak", {"text": "شاي"})
            check("voice error: 502, so the phone speaks instead", r.status_code == 502 and r.json()["ai_error"] is True)
            replies.append(r.text)

            mode(fail=False, sleep=8)
            t0 = time.time()
            r = s.post("/api/reply-options", {"question": "تبغى ماء؟"})
            took = time.time() - t0
            replies.append(r.text)
            j = r.json()
            check("AI too slow: the placeholder after the 6 s limit", j["ai_error"] is True and j.get("error") == "timeout"
                  and [o["label"] for o in j["options"]] == ["نعم", "لا"] and 5.5 < took < 7.5, (round(took, 1), j))
            t0 = time.time()
            r = s.post("/api/summary", SESSION)
            took = time.time() - t0
            replies.append(r.text)
            check("summary too slow: the placeholder after its limit", r.json()["ai_error"] is True and took < 4.5,
                  round(took, 1))
            mode(sleep=0)

            print("— the key stays on the server")
            pages = {p: requests.get(s.base + p, timeout=5).text for p in
                     ("/config", "/app", "/", "/sadih", "/static/client.js", "/static/sadih/js/reply.js",
                      "/static/sadih/js/speech.js", "/static/sadih/js/mode.js", "/static/sadih/css/app.css",
                      "/sw.js", "/manifest.webmanifest", "/healthz")}
            leaks = [p for p, t in pages.items() if KEY in t] + [f"api reply {i}" for i, t in enumerate(replies) if KEY in t]
            check(f"«{KEY}» is in no page, script or /api reply", not leaks, leaks)
        check("startup log names the AI without the key", "openai · fake-model" in s.log and KEY not in s.log, s.log[-400:])

        print("— next reply: the AI decides whether a finished sentence needs an answer (Revision 7)")
        with Server(**ai_env) as s:
            mode(reply_to={"أسبوع": True, "المختبر": False})
            j = s.post("/api/next-reply", {"sentence": "بس لازم أرجع بعد أسبوع", "context": ["أمس رحت للمستشفى"],
                                           "is_question": False}).json()
            L = last()
            user = json.loads(L["body"]["messages"][1]["content"])
            check("needs_reply true with no ؟ and no question word: the AI's question and its options",
                  j["needs_reply"] is True and j["kind"] == "ai" and j["question"] == "بس لازم أرجع بعد أسبوع"
                  and [o["label"] for o in j["options"]] == ["رد تجريبي 1", "رد تجريبي 2"] and j["ai_error"] is False, j)
            check("one call: the next-reply prompt, the sentence and its context",
                  user == {"task": "next_reply", "sentence": "بس لازم أرجع بعد أسبوع", "context": ["أمس رحت للمستشفى"]}
                  and "needs_reply" in L["body"]["messages"][0]["content"], user)
            j = s.post("/api/next-reply", {"sentence": "وين المختبر؟", "is_question": True}).json()
            check("needs_reply false: nothing to answer, even where the rule saw a question",
                  j["needs_reply"] is False and j["options"] == [] and j["kind"] == "ai", j)
            mode(reply_to={})
            mode(fail=True)
            j = s.post("/api/next-reply", {"sentence": "شاي ولا قهوة؟", "is_question": True}).json()
            check("AI fails: the rule decides (a question), with the placeholder's options",
                  j["needs_reply"] is True and j["kind"] == "rule" and j["ai_error"] is True
                  and [o["label"] for o in j["options"]] == ["شاي", "قهوة"], j)
            j = s.post("/api/next-reply", {"sentence": "اليوم الجو حار", "is_question": False}).json()
            check("AI fails on a statement: the rule says no card", j["needs_reply"] is False and j["kind"] == "rule", j)
            mode(fail=False, sleep=3)
            t0 = time.time()
            j = s.post("/api/next-reply", {"sentence": "وين المختبر؟", "is_question": True}).json()
            took = time.time() - t0
            check("AI too slow: the rule decides after the 1.6 s limit, so the card is still up within 2 s",
                  j["needs_reply"] is True and j.get("error") == "timeout" and 1.4 < took < 2.0, (round(took, 2), j))
            mode(sleep=0)
        with Server() as s:
            j = s.post("/api/next-reply", {"sentence": "وين المختبر؟", "is_question": True}, code=CODE).json()
            check("no AI: the rule and the placeholder, as before", j["needs_reply"] is True and j["kind"] == "rule"
                  and j["ai_error"] is False and [o["label"] for o in j["options"]] == ["أعد لو سمحت", "اكتبها لي"], j)
            r = s.post("/api/next-reply", {"sentence": ""}, code=CODE)
            check("an empty sentence is a 400", r.status_code == 400)
        with Server(SADIH_ACCESS_CODE=CODE) as s:
            check("next-reply needs the access code", s.post("/api/next-reply", {"sentence": "تبي شي؟"}).status_code == 403
                  and s.post("/api/next-reply", {"sentence": "تبي شي؟"}, code=CODE).status_code == 200)

        print("— a voice that gives only WAV and takes at most 200 characters (Groq's Orpheus), at the fake server")
        mode(wav_only=True)
        groq = dict(SADIH_TTS_PROVIDER="openai", SADIH_TTS_BASE_URL=fbase + "/v1", SADIH_TTS_API_KEY=KEY,
                    SADIH_TTS_MODEL="canopylabs/orpheus-arabic-saudi", SADIH_TTS_VOICE="fahad")
        with Server(**groq) as s:
            r = s.post("/api/speak", {"text": "شاي، لو سمحت."})
            check("without SADIH_TTS_FORMAT the request asks for mp3, which this voice refuses: 502, the phone speaks",
                  r.status_code == 502 and last()["body"]["response_format"] == "mp3", (r.status_code, last()["body"]))
        long_text = ("شاي، لو سمحت. " * 20)[:250]
        with Server(**groq, SADIH_TTS_FORMAT="wav", SADIH_TTS_MAX_CHARS="200") as s:
            cf = s.config()
            check("/config names the voice's model and voice, never the key",
                  cf.get("tts") == "openai" and cf.get("tts_model") == "canopylabs/orpheus-arabic-saudi"
                  and cf.get("tts_voice") == "fahad" and KEY not in json.dumps(cf), cf)
            r = s.post("/api/speak", {"text": "شاي، لو سمحت."})
            L = last()
            check("SADIH_TTS_FORMAT=wav: the request asks for wav, and the audio comes back as audio/wav",
                  r.status_code == 200 and r.headers["content-type"].startswith("audio/wav") and r.content[:4] == b"RIFF"
                  and L["body"] == {"model": "canopylabs/orpheus-arabic-saudi", "input": "شاي، لو سمحت.",
                                    "response_format": "wav", "voice": "fahad"}, (r.status_code, L.get("body")))
            n = requests.get(fbase + "/_count", timeout=5).json().get("/v1/audio/speech", 0)
            r = s.post("/api/speak", {"text": long_text})
            n2 = requests.get(fbase + "/_count", timeout=5).json().get("/v1/audio/speech", 0)
            check("a 250-character reply never reaches the voice: 413 too_long, so the phone's voice says it",
                  r.status_code == 413 and r.json().get("error") == "too_long" and r.json().get("max_chars") == 200
                  and n2 == n, (r.status_code, r.text[:120], n, n2))
            r = s.post("/api/speak", {"text": "قهوة، لو سمحت."})
            check("a 14-character reply still goes to the server voice", r.status_code == 200
                  and requests.get(fbase + "/_count", timeout=5).json().get("/v1/audio/speech", 0) == n2 + 1)
        check("the log says why the long reply went to the phone, with its length and never its words",
              "a reply of 250 characters is longer than the server voice takes (200)" in s.log
              and long_text[:20] not in s.log and "canopylabs/orpheus-arabic-saudi, fahad, wav, at most 200 characters" in s.log
              and KEY not in s.log, s.log[-600:])
        mode(wav_only=False)

        print("— anthropic shape, at the fake server")
        with Server(SADIH_LLM_PROVIDER="anthropic", SADIH_LLM_BASE_URL=fbase, SADIH_LLM_API_KEY=KEY,
                    SADIH_LLM_MODEL="claude-fake") as s:
            j = s.post("/api/reply-options", {"question": "تشرب شاي ولا قهوة؟"}).json()
            L = last()
            check("options parsed from a fenced JSON answer", j["source"] == "anthropic" and j["model"] == "claude-fake"
                  and [o["label"] for o in j["options"]] == ["رد تجريبي 1", "رد تجريبي 2"], j)
            check("the request: /v1/messages, x-api-key, version, model, system prompt, the question",
                  L["path"] == "/v1/messages" and L["headers"].get("x-api-key") == KEY
                  and L["headers"].get("anthropic-version") == "2023-06-01" and L["body"]["model"] == "claude-fake"
                  and "صادِح" in L["body"]["system"]
                  and json.loads(L["body"]["messages"][0]["content"])["question"] == "تشرب شاي ولا قهوة؟", L)
            j = s.post("/api/summary", SESSION).json()
            check("summary parsed from the Anthropic shape", j["source"] == "anthropic" and "خادم الاختبار" in j["summary"], j)
    finally:
        fake.terminate()

    after = set(out.rglob("*")) if out.exists() else set()
    check("nothing was written to out/ (no /api route stores anything)", after == before, sorted(map(str, after - before)))
    print()
    if FAILS:
        print("ASSIST TESTS FAILED: " + "; ".join(FAILS))
        raise SystemExit(1)
    print("ASSIST TESTS PASSED")


if __name__ == "__main__":
    main()
