"""Drive the /sadih mobile UI in a real headless Edge (390x844, fake mic) against server.py --mock.
Walks: welcome -> account options -> guest -> ready -> start -> live captions -> settings saved mid-session
(the session must survive) -> stop -> stopped shows the last clause -> resume -> system Back -> demo sign-in ->
drawer -> sign out. Fails on any page error. Screenshots land in out/sadih-*.png.

  python tests/sadih_ui_smoke.py
"""
import asyncio
import base64
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import utf8  # noqa: F401,E402

import requests  # noqa: E402
import websockets  # noqa: E402

EDGE = os.environ.get("SADIH_EDGE") or (r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
                                      if os.name == "nt" else "/usr/bin/microsoft-edge")
PORT, CDP = 8016, 9337


def wait_http(url, secs=25):
    t = time.time()
    while time.time() - t < secs:
        try:
            return requests.get(url, timeout=1)
        except requests.RequestException:
            time.sleep(0.2)
    raise SystemExit(f"timeout waiting for {url}")


class Tab:
    def __init__(self, ws):
        self.ws, self.n, self.errors = ws, 0, []

    async def call(self, method, **params):
        self.n += 1
        mid = self.n
        await self.ws.send(json.dumps({"id": mid, "method": method, "params": params}))
        while True:
            m = json.loads(await self.ws.recv())
            if m.get("method") == "Runtime.exceptionThrown":
                self.errors.append(m["params"]["exceptionDetails"].get("exception", {}).get("description", "exception"))
            elif m.get("method") == "Runtime.consoleAPICalled" and m["params"]["type"] == "error":
                self.errors.append(" ".join(str(a.get("value", a.get("description", ""))) for a in m["params"]["args"]))
            if m.get("id") == mid:
                if "error" in m:
                    raise SystemExit(f"{method} -> {m['error']}")
                return m.get("result", {})

    async def js(self, expr):
        r = await self.call("Runtime.evaluate", expression=expr, returnByValue=True, awaitPromise=True)
        if r.get("exceptionDetails"):
            raise SystemExit("JS error: " + json.dumps(r["exceptionDetails"])[:400])
        return r.get("result", {}).get("value")

    async def until(self, expr, secs, what):
        for _ in range(int(secs / 0.25)):
            if await self.js(expr):
                return
            await asyncio.sleep(0.25)
        await self.shot(ROOT / "out" / "sadih-FAILED.png")
        raise SystemExit(f"timeout: {what}  (screen: {await self.js('document.querySelector(\"#app\").dataset.current')})")

    async def click(self, selector):
        ok = await self.js(f"(() => {{ const b = document.querySelector({json.dumps(selector)});"
                           " if (!b || b.closest('[hidden]')) return false; b.click(); return true; })()")
        if not ok:
            raise SystemExit(f"not clickable: {selector}")

    async def on(self, screen, secs=5):
        await self.until(f"document.querySelector('#app').dataset.current === '{screen}'", secs, f"screen {screen}")

    async def shot(self, path):
        r = await self.call("Page.captureScreenshot", format="png")
        Path(path).write_bytes(base64.b64decode(r["data"]))


async def main():
    (ROOT / "out").mkdir(exist_ok=True)
    # no access code and the mock model, whatever the local .env says
    env = {**os.environ, "PYTHONUTF8": "1", "SADIH_ACCESS_CODE": "", "SADIH_MODEL_URL": "mock"}
    server = subprocess.Popen([sys.executable, "server.py", "--mock", "--port", str(PORT)], cwd=ROOT, env=env)
    profile = tempfile.mkdtemp(prefix="sadih-ui-")
    edge = None
    try:
        wait_http(f"http://127.0.0.1:{PORT}/sadih")
        edge = subprocess.Popen([EDGE, "--headless=new", f"--remote-debugging-port={CDP}", f"--user-data-dir={profile}",
                                 "--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream",
                                 "--autoplay-policy=no-user-gesture-required", "--window-size=390,844",
                                 "--disable-gpu", "--no-first-run", "about:blank"],
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        page = next(t for t in wait_http(f"http://127.0.0.1:{CDP}/json").json() if t["type"] == "page")
        async with websockets.connect(page["webSocketDebuggerUrl"], max_size=None) as ws:
            tab = Tab(ws)
            for d in ("Page", "Runtime", "Network"):
                await tab.call(f"{d}.enable")
            await tab.call("Network.setCacheDisabled", cacheDisabled=True)
            await tab.call("Emulation.setDeviceMetricsOverride", width=390, height=844, deviceScaleFactor=2, mobile=True)
            await tab.call("Page.navigate", url=f"http://localhost:{PORT}/sadih")
            await tab.until("window.sadihApp && document.readyState === 'complete'", 20, "page script never ran")

            # onboarding
            await tab.on("welcome")
            rtl = await tab.js("document.documentElement.dir + ':' + document.documentElement.lang")
            manifest_link = await tab.js("document.querySelector('link[rel=manifest]').getAttribute('href')")
            # every script and stylesheet of ours carries ?v=<code hash>, so a phone never runs a stale copy
            loaded = json.loads(await tab.js(
                "JSON.stringify(performance.getEntriesByType('resource').map(e => new URL(e.name))"
                ".filter(u => /^\\/static\\/(sadih\\/(js|css)\\/|client\\.js|avatar\\.js)/.test(u.pathname))"
                ".map(u => u.pathname + u.search))"))
            await tab.shot(ROOT / "out" / "sadih-1-welcome.png")
            await tab.click("[data-screen=welcome] [data-action=continue]")
            await tab.on("account-options")
            await tab.click("[data-screen=account-options] [data-action=start-guest]")
            await tab.on("ready")
            await tab.shot(ROOT / "out" / "sadih-2-ready.png")

            # start: permission explanation (unless already granted), then live
            await tab.click("[data-screen=ready] [data-action=begin]")
            await tab.until("['permission','live'].includes(document.querySelector('#app').dataset.current)", 5, "no permission/live")
            if await tab.js("document.querySelector('#app').dataset.current") == "permission":
                await tab.click("[data-screen=permission] [data-action=allow]")
            await tab.on("live")
            await tab.until("sadihApp.client.state === 'live'", 15, "mic never went live")
            await tab.until("sadihApp.client.units.length >= 1", 25, "no caption unit arrived")
            live = json.loads(await tab.js(
                "JSON.stringify({badge: document.querySelector('[data-state-badge]').textContent,"
                " caption: document.querySelector('[data-caption-log]').innerText.trim(),"
                " units: sadihApp.client.units.map(u => u.text),"
                " replay: !document.querySelector('[data-action=replay]').hidden,"
                " replayShown: getComputedStyle(document.querySelector('[data-action=replay]')).display})"))
            await tab.shot(ROOT / "out" / "sadih-3-live.png")

            # settings mid-session: change the text size, save, land back on the live screen still listening
            await tab.click("[data-action=open-menu]")
            await tab.until("document.querySelector('#navigation-drawer').open", 3, "drawer did not open")
            await asyncio.sleep(0.4)                                    # let the slide-in finish
            drawer_right = await tab.js("Math.round(document.querySelector('#navigation-drawer').getBoundingClientRect().right)")
            await tab.click("#navigation-drawer [data-action=settings]")
            await tab.on("settings")
            await tab.js("(() => { const i = document.querySelector('#captionSize'); i.value = 90;"
                         " i.dispatchEvent(new Event('input', {bubbles: true})); })()")
            await tab.shot(ROOT / "out" / "sadih-4-settings.png")
            await tab.click("[data-screen=settings] [data-action=save]")
            await tab.on("live")
            after_save = json.loads(await tab.js(
                "JSON.stringify({state: sadihApp.client.state, size: getComputedStyle(document.documentElement)"
                ".getPropertyValue('--caption-size').trim(), saved: JSON.parse(localStorage.getItem('sadih.accessibility.v2'))})"))

            # unsaved edits ask before discarding
            await tab.click("[data-action=open-menu]")
            await tab.click("#navigation-drawer [data-action=settings]")
            await tab.on("settings")
            await tab.click("[data-screen=settings] [data-action=speed][data-value=fast]")
            await tab.click("[data-screen=settings] [data-action=back]")
            await tab.until("document.querySelector('#confirm-dialog').open", 3, "no discard confirmation")
            await tab.click("#confirm-dialog [data-confirm=discard]")
            await tab.on("live")

            # stop -> stopped with the last clause -> resume -> stop
            await tab.click("[data-screen=live] [data-action=stop]")
            await tab.on("stopped", 20)
            stopped = await tab.js("document.querySelector('[data-last-caption]').textContent")
            await tab.shot(ROOT / "out" / "sadih-5-stopped.png")
            await tab.click("[data-screen=stopped] [data-action=begin]")
            await tab.on("live")
            await tab.until("sadihApp.client.state === 'live'", 15, "resume did not go live")
            await tab.click("[data-screen=live] [data-action=stop]")
            await tab.on("stopped", 20)

            # system Back from Stopped goes to Ready
            await tab.js("history.back()")
            await tab.on("ready")

            # every back arrow uses the same right-pointing icon, never mirrored
            arrows = json.loads(await tab.js(
                "JSON.stringify([...document.querySelectorAll('[data-action=back] use')].map(u => u.getAttribute('href')"
                " + ':' + getComputedStyle(u.closest('svg')).transform))"))

            # demo sign-in from the drawer, then sign out with confirmation
            await tab.click("[data-action=open-menu]")
            await tab.click("#navigation-drawer [data-action=open-sign-in]")
            await tab.on("sign-in")
            await tab.click("[data-screen=sign-in] [data-action=demo-sign-in]")
            await tab.on("ready")
            await tab.click("[data-action=open-menu]")
            await tab.click("#navigation-drawer [data-action=request-sign-out]")
            await tab.until("document.querySelector('#sign-out-dialog').open", 3, "no sign-out confirmation")
            await tab.click("#sign-out-dialog [data-action=confirm-sign-out]")
            await tab.on("account-options")
            toast = await tab.js("document.querySelector('[data-toast]').innerText")
            await tab.shot(ROOT / "out" / "sadih-6-signed-out.png")
            overflow = await tab.js("document.documentElement.scrollWidth - innerWidth")
            errors = list(tab.errors)
            try:
                await tab.call("Browser.close")
            except Exception:  # noqa: BLE001  the socket dies with the browser
                pass

        print("dir/lang :", rtl)
        print("code     :", len(loaded), "files,", "all versioned" if all("?v=" in u for u in loaded) else loaded)
        print("live     :", json.dumps(live, ensure_ascii=False))
        print("saved    :", json.dumps(after_save, ensure_ascii=False))
        print("stopped  :", stopped)
        print("drawer right edge:", drawer_right, " back arrows:", set(arrows))
        print("toast    :", toast, "  overflow:", overflow)
        print("errors   :", errors or "none")

        assert rtl == "rtl:ar", rtl
        assert len(loaded) >= 8 and all("?v=" in u for u in loaded), f"unversioned code: {loaded}"
        # its own install manifest; /app keeps the site's original one
        assert manifest_link == "/sadih/manifest.webmanifest", manifest_link
        man = requests.get(f"http://127.0.0.1:{PORT}/sadih/manifest.webmanifest", timeout=5).json()
        assert man["start_url"] == "/sadih" and man["scope"] == "/sadih" and man["name"] == "صادِح", man
        assert live["badge"] == "يستمع…", live
        assert live["units"] and live["units"][0] in live["caption"], live
        assert live["replay"] or live["replayShown"] == "none", "Replay is visible with no clip to replay"
        assert after_save["state"] == "live", "saving settings ended the live session"
        assert after_save["saved"]["captionSize"] == 90 and after_save["size"].startswith("1.67"), after_save
        assert stopped and stopped != "لم يُعرض نص في هذه الجلسة.", stopped
        assert drawer_right == 390, f"drawer is not on the right: {drawer_right}"
        assert arrows and all(a == "#i-back:none" for a in arrows), arrows
        assert "تسجيل الخروج" in toast, toast
        assert overflow <= 0, "page scrolls sideways"
        assert not errors, errors
        print("\nSADIH UI SMOKE PASSED")
    finally:
        for p in (edge, server):
            if p and p.poll() is None:
                p.terminate()


if __name__ == "__main__":
    asyncio.run(main())
