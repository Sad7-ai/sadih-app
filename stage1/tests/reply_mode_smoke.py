"""Reply mode in /sadih, in a real headless Edge (390x844, fake mic) against server.py --mock. About 2 minutes.
Adapted from Sad7-ai/kitchen's tests/ai_card_smoke.py (Ziyad) for our UI.

  A. with an AI and a server voice (tools/fake_llm.py stands in for Gemini and Groq):
     1. normal mode (the default): captions run and the page makes zero /api calls
     2. «وضع الرد»: the switch is pressed and remembered; «وين المختبر؟» opens the card with the AI's replies
     3. «ردود أخرى» asks /api/reply-options again
     4. a suggested reply: shown large, said by the server voice (/api/speak → fake TTS), the mic muted meanwhile
     5. ✕ dismisses the card
     6. «اكتب ردك»: typed text is said exactly like a chosen reply; a reply longer than the voice takes
        (SADIH_TTS_MAX_CHARS) goes to the phone's own voice; ✕ while speaking stops it
     7. back to «الوضع العادي»: the card goes, and the next question makes no /api call at all
  B. no AI key: the mode is remembered across a reload; the card opens on the question rule with the placeholder's
     replies, marked «ردود جاهزة · تجريبي», and the phone's own voice says the chosen one

  python tests/reply_mode_smoke.py
"""
import asyncio
import json
import os
import socket
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import utf8  # noqa: F401,E402

import requests  # noqa: E402
import websockets  # noqa: E402
from sadih_ui_smoke import EDGE, Tab, wait_http  # noqa: E402

# every AI and voice variable, blank, so a developer's own stage1/.env can never reach these servers
AI_VARS = ["SADIH_LLM_PROVIDER", "SADIH_LLM_API_KEY", "SADIH_LLM_MODEL", "SADIH_LLM_BASE_URL", "SADIH_TTS_PROVIDER",
           "SADIH_TTS_API_KEY", "SADIH_TTS_MODEL", "SADIH_TTS_VOICE", "SADIH_TTS_BASE_URL", "SADIH_TTS_FORMAT",
           "SADIH_TTS_MAX_CHARS", "SADIH_NEXT_TIMEOUT_S", "SADIH_OPTIONS_TIMEOUT_S", "SADIH_SUMMARY_TIMEOUT_S",
           "SADIH_SPEAK_TIMEOUT_S", "SADIH_ACCESS_CODE"]
FAILS: list[str] = []


def check(name, ok, detail=""):
    print(("ok   " if ok else "FAIL ") + name + (f"   {detail}" if not ok and detail != "" else ""))
    if not ok:
        FAILS.append(name)


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def start_server(port, **extra):
    env = {k: v for k, v in os.environ.items() if k not in AI_VARS}
    env.update({k: "" for k in AI_VARS}, PYTHONUTF8="1", SADIH_MODEL_URL="", SADIH_LOG_TRANSCRIPTS="0")
    env.update(extra)
    p = subprocess.Popen([sys.executable, "server.py", "--mock", "--port", str(port)], cwd=ROOT, env=env,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    wait_http(f"http://127.0.0.1:{port}/healthz")
    return p


def stop(p):
    if p and p.poll() is None:
        p.terminate()
        try:
            p.wait(5)
        except subprocess.TimeoutExpired:
            p.kill()


# what the page asked of /api, from its own resource timings
API_CALLS = "performance.getEntriesByType('resource').map(e => new URL(e.name).pathname).filter(p => p.startsWith('/api/'))"
CARD = ("JSON.stringify((() => { const b = document.querySelector('[data-reply-card]');"
        " return { hidden: b.hidden, state: b.dataset.state,"
        " question: b.querySelector('[data-reply-question]')?.textContent || '',"
        " source: b.querySelector('[data-reply-source]')?.dataset.replySource || '',"
        " options: [...b.querySelectorAll('[data-reply=choose] span')].map(s => s.textContent),"
        " write: !!b.querySelector('[data-reply=write]'), warn: !!b.querySelector('[data-reply-warn]'),"
        " said: b.querySelector('.reply-said-text')?.textContent || '',"
        " saidSize: parseFloat(getComputedStyle(b.querySelector('.reply-said-text') || b).fontSize) }; })())")
QUESTIONS = "sadihApp.client.units.filter(u => u.text.includes('المختبر')).length"
# what the page sent to /api/speak, in order (the fake server's /_last is overwritten by the next AI call)
RECORD_SPEAK = ("(() => { if (window.__spoken) return; window.__spoken = []; const f = window.fetch;"
                " window.fetch = (u, o) => { if (String(u).includes('/api/speak')) __spoken.push(JSON.parse(o.body).text);"
                " return f(u, o); }; })()")
UNMUTED = "sadihApp.client.muted === false"


async def card(tab):
    return json.loads(await tab.js(CARD))


async def open_live(tab, port):
    await tab.call("Page.navigate", url=f"http://localhost:{port}/sadih")
    await tab.until("window.sadihApp && document.readyState === 'complete'", 20, "page script never ran")
    if await tab.js("document.querySelector('#app').dataset.current") == "welcome":
        await tab.click("[data-screen=welcome] [data-action=continue]")
        await tab.on("account-options")
        await tab.click("[data-screen=account-options] [data-action=start-guest]")
    await tab.on("ready")
    await tab.click("[data-screen=ready] [data-action=begin]")
    await tab.until("['permission','live'].includes(document.querySelector('#app').dataset.current)", 5, "no permission/live")
    if await tab.js("document.querySelector('#app').dataset.current") == "permission":
        await tab.click("[data-screen=permission] [data-action=allow]")
    await tab.on("live")
    await tab.until("sadihApp.client.state === 'live'", 15, "mic never went live")


async def with_ai(tab, port, fbase):
    counts = lambda: requests.get(fbase + "/_count", timeout=5).json()  # noqa: E731
    await open_live(tab, port)
    shot = lambda n: tab.shot(ROOT / "out" / f"reply-{n}.png")          # noqa: E731

    print("— 1. normal mode")
    stored = await tab.js("localStorage.getItem('sadih.mode')")
    pressed = await tab.js("document.querySelector('[data-action=mode][aria-pressed=true]').dataset.value")
    check("normal is the default", stored is None and pressed == "normal", (stored, pressed))
    await tab.until(f"{QUESTIONS} >= 1 && sadihApp.client.units.length >= 3", 60, "the mock's question never came")
    c = await card(tab)
    check("normal mode: a question opens no card", c["hidden"], c)
    check("normal mode: zero /api calls from the page", await tab.js(API_CALLS) == [], await tab.js(API_CALLS))
    check("normal mode: the AI and the voice were never asked", counts() == {}, counts())
    await shot("1-normal")

    print("— 2. reply mode: the card")
    await tab.click("[data-action=mode][data-value=reply]")
    pressed = await tab.js("document.querySelector('[data-action=mode][aria-pressed=true]').dataset.value")
    check("«وضع الرد» is pressed and remembered", pressed == "reply"
          and await tab.js("localStorage.getItem('sadih.mode')") == "reply")
    await tab.until("!document.querySelector('[data-reply-card]').hidden", 60, "no card in reply mode")
    c = await card(tab)
    check("the card: the question on top, the AI's replies, «اكتب ردك»",
          "المختبر" in c["question"] and c["options"] == ["رد تجريبي 1", "رد تجريبي 2"] and c["write"]
          and c["source"] == "ai" and c["state"] == "shown", c)
    check("the page asked /api/next-reply", "/api/next-reply" in await tab.js(API_CALLS))
    check("the captions and the session carry on under the card",
          await tab.js("sadihApp.client.state === 'live' && !document.querySelector('[data-caption-log]').closest('[hidden]')"))
    await shot("2-card")

    print("— 3. «ردود أخرى»")
    before = counts().get("/v1/chat/completions", 0)
    await tab.click("[data-reply=more]")
    await tab.until("document.querySelector('[data-reply-card]').dataset.state === 'shown'", 10, "retry never came back")
    c = await card(tab)
    check("«ردود أخرى» asked /api/reply-options and shows replies again",
          "/api/reply-options" in await tab.js(API_CALLS) and counts().get("/v1/chat/completions", 0) > before
          and len(c["options"]) >= 2, c)

    print("— 4. a suggested reply")
    await tab.js(RECORD_SPEAK)
    frames0 = await tab.js("sadihApp.client.audio.mutedFrames")
    await tab.click("[data-reply=choose][data-i='0']")
    await tab.until("['speaking','spoken'].includes(document.querySelector('[data-reply-card]').dataset.state)", 3, "no speaking")
    muted_now = await tab.js("sadihApp.client.muted")
    await tab.until("document.querySelector('[data-reply-card]').dataset.state === 'spoken'", 15, "the reply never finished")
    c = await card(tab)
    spoken = await tab.js("window.__spoken")
    voice = (await tab.js("sadihApp.reply.speech.server"), counts().get("/v1/audio/speech"))
    check("the chosen reply is shown large for the speaker",
          c["said"] == "هذا رد تجريبي 1 من خادم الاختبار." and c["saidSize"] >= 26, c)
    check("said by the server voice: /api/speak → the fake TTS, with that sentence",
          voice == (1, 1) and spoken == ["هذا رد تجريبي 1 من خادم الاختبار."], (voice, spoken))
    await tab.until(UNMUTED, 2, "the mic never came back")
    muted_frames = await tab.js("sadihApp.client.audio.mutedFrames") - frames0
    check("the mic was muted while it played (silence sent), and is back now",
          muted_now is True and muted_frames > 0, (muted_now, muted_frames))
    check("the session is still live", await tab.js("sadihApp.client.state") == "live")
    await shot("3-spoken")

    print("— 5. ✕")
    await tab.click("[data-reply=close]")
    check("✕ dismisses the card", (await card(tab))["hidden"])

    print("— 6. «اكتب ردك»")
    await tab.until("!document.querySelector('[data-reply-card]').hidden "
                    "&& document.querySelector('[data-reply-card]').dataset.state === 'shown'", 60, "no second card")
    await tab.click("[data-reply=write]")
    focused = await tab.js("document.activeElement?.id")
    attrs = await tab.js("(() => { const t = document.querySelector('#reply-text');"
                         " return t.dir + ':' + t.lang + ':' + parseFloat(getComputedStyle(t).fontSize); })()")
    typed = "شكرًا، سأذهب إلى المختبر الآن"
    await tab.js(f"(() => {{ const t = document.querySelector('#reply-text'); t.value = {json.dumps(typed)};"
                 " t.dispatchEvent(new Event('input', {bubbles: true})); })()")
    await shot("4-typing")
    await tab.click("[data-reply-form] button[type=submit]")
    await tab.until("document.querySelector('[data-reply-card]').dataset.state === 'spoken'", 15, "typed reply never finished")
    c = await card(tab)
    check("the text field: focused, Arabic, right to left, big", focused == "reply-text"
          and attrs.startswith("rtl:ar:") and float(attrs.split(":")[2]) >= 20, (focused, attrs))
    spoken = await tab.js("window.__spoken")
    check("typed text is said exactly like a chosen reply: shown large, sent to the server voice",
          c["said"] == typed and spoken[-1:] == [typed] and counts().get("/v1/audio/speech") == 2, (c, spoken))
    await shot("5-typed")
    await tab.click("[data-reply=close]")

    await tab.until("!document.querySelector('[data-reply-card]').hidden "
                    "&& document.querySelector('[data-reply-card]').dataset.state === 'shown'", 60, "no third card")
    await tab.click("[data-reply=write]")
    long_text = ("أحتاج أن أعرف مكان المختبر بالضبط ومتى يفتح، " * 8)[:250]
    await tab.js(f"(() => {{ const t = document.querySelector('#reply-text'); t.value = {json.dumps(long_text)};"
                 " t.dispatchEvent(new Event('input', {bubbles: true})); })()")
    dev0 = await tab.js("sadihApp.reply.speech.device")
    await tab.click("[data-reply-form] button[type=submit]")
    await tab.until("document.querySelector('[data-reply-card]').dataset.state === 'speaking'", 3, "long reply not speaking")
    check("a reply longer than the voice takes (250 > 200) goes to the phone's voice, never to /api/speak",
          await tab.js("sadihApp.reply.speech.device") == dev0 + 1 and counts().get("/v1/audio/speech") == 2)
    await tab.click("[data-reply=close]")
    c = await card(tab)               # a question that came while it spoke may open now: never the long reply again
    await tab.until(UNMUTED, 2, "the mic never came back after ✕")
    check("✕ while speaking: the card goes, the phone stops, the mic comes back",
          (c["hidden"] or c["state"] == "shown") and not await tab.js("speechSynthesis.speaking"), c)

    print("— 7. back to normal")
    await tab.click("[data-action=mode][data-value=normal]")
    api_before, ai_before = len(await tab.js(API_CALLS)), counts()
    q_before = await tab.js(QUESTIONS)
    await tab.until(f"{QUESTIONS} > {q_before}", 60, "no further question")
    await asyncio.sleep(1.5)
    c = await card(tab)
    check("normal mode: no card on the next question", c["hidden"], c)
    check("normal mode: zero new /api calls, the AI never asked",
          len(await tab.js(API_CALLS)) == api_before and counts() == ai_before, (await tab.js(API_CALLS))[api_before:])
    check("«الوضع العادي» remembered", await tab.js("localStorage.getItem('sadih.mode')") == "normal")
    await tab.click("[data-screen=live] [data-action=stop]")
    await tab.on("stopped", 20)


async def no_ai(tab, port):
    print("— B. no AI key: the placeholder")
    await tab.call("Page.navigate", url=f"http://localhost:{port}/sadih")      # a new origin (port): its own storage
    await tab.until("window.sadihApp && document.readyState === 'complete'", 20, "page script never ran")
    await tab.js("localStorage.setItem('sadih.mode', 'reply')")
    await open_live(tab, port)                                                  # loads the page again
    pressed = await tab.js("document.querySelector('[data-action=mode][aria-pressed=true]').dataset.value")
    check("reply mode remembered across a reload", pressed == "reply", pressed)
    cf = requests.get(f"http://127.0.0.1:{port}/config", timeout=5).json()
    check("/config: placeholder AI, the phone's voice", cf.get("ai") == "placeholder" and cf.get("tts") == "device", cf)
    await tab.until("!document.querySelector('[data-reply-card]').hidden", 60, "no card with no AI")
    c = await card(tab)
    check("the question rule opens the card with the placeholder's replies, marked as such",
          "المختبر" in c["question"] and c["question"].endswith("؟") and c["options"] == ["أعد لو سمحت", "اكتبها لي"]
          and c["source"] == "placeholder" and c["write"], c)
    await tab.shot(ROOT / "out" / "reply-6-placeholder.png")
    dev0 = await tab.js("sadihApp.reply.speech.device")
    await tab.click("[data-reply=choose][data-i='0']")
    await tab.until("['speaking','spoken'].includes(document.querySelector('[data-reply-card]').dataset.state)", 3, "no speaking")
    c = await card(tab)
    check("the phone's own voice says it (no /api/speak with no server voice)",
          await tab.js("sadihApp.reply.speech.device") == dev0 + 1 and c["said"] == "ممكن تعيد لو سمحت؟"
          and "/api/speak" not in await tab.js(API_CALLS), c)
    await tab.click("[data-reply=close]")


async def main():
    (ROOT / "out").mkdir(exist_ok=True)
    fport, port, port2, cdp = free_port(), free_port(), free_port(), free_port()
    fbase = f"http://127.0.0.1:{fport}"
    fake = subprocess.Popen([sys.executable, str(ROOT / "tools" / "fake_llm.py"), "--port", str(fport)],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    server = edge = None
    profile = tempfile.mkdtemp(prefix="sadih-reply-")
    try:
        wait_http(fbase + "/_count")
        requests.post(fbase + "/_mode", json={"wav_only": True}, timeout=5)       # as Groq's Orpheus
        server = start_server(port, SADIH_LLM_PROVIDER="openai", SADIH_LLM_BASE_URL=fbase + "/v1",
                              SADIH_LLM_API_KEY="fake-key", SADIH_LLM_MODEL="fake-model",
                              SADIH_TTS_PROVIDER="openai", SADIH_TTS_BASE_URL=fbase + "/v1",
                              SADIH_TTS_API_KEY="fake-key", SADIH_TTS_MODEL="canopylabs/orpheus-arabic-saudi",
                              SADIH_TTS_VOICE="fahad", SADIH_TTS_FORMAT="wav", SADIH_TTS_MAX_CHARS="200")
        cf = requests.get(f"http://127.0.0.1:{port}/config", timeout=5).json()
        check("/config: the AI and voice by name, the voice's limit, never a key",
              cf.get("ai") == "openai · fake-model" and cf.get("tts") == "openai" and cf.get("tts_max_chars") == 200
              and cf.get("tts_voice") == "fahad" and "fake-key" not in json.dumps(cf), cf)
        edge = subprocess.Popen([EDGE, "--headless=new", f"--remote-debugging-port={cdp}", f"--user-data-dir={profile}",
                                 "--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream",
                                 "--autoplay-policy=no-user-gesture-required", "--window-size=390,844",
                                 "--disable-gpu", "--no-first-run", "about:blank"],
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        page = next(t for t in wait_http(f"http://127.0.0.1:{cdp}/json").json() if t["type"] == "page")
        async with websockets.connect(page["webSocketDebuggerUrl"], max_size=None) as ws:
            tab = Tab(ws)
            for d in ("Page", "Runtime", "Network"):
                await tab.call(f"{d}.enable")
            await tab.call("Network.setCacheDisabled", cacheDisabled=True)
            await tab.call("Emulation.setDeviceMetricsOverride", width=390, height=844, deviceScaleFactor=2, mobile=True)
            await with_ai(tab, port, fbase)
            overflow = await tab.js("document.documentElement.scrollWidth - innerWidth")
            stop(server)
            server = start_server(port2)
            await no_ai(tab, port2)
            check("no sideways scroll", overflow <= 0, overflow)
            check("no page errors", not tab.errors, tab.errors)
            try:
                await tab.call("Browser.close")
            except Exception:  # noqa: BLE001  the socket dies with the browser
                pass
    finally:
        for p in (edge, server, fake):
            stop(p)
    print()
    if FAILS:
        print("REPLY MODE SMOKE FAILED: " + "; ".join(FAILS))
        raise SystemExit(1)
    print("REPLY MODE SMOKE PASSED")


if __name__ == "__main__":
    asyncio.run(main())
