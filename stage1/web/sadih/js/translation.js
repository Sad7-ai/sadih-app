// Ready → permission → live → stopped, on the real pipeline:
//
//   SadihClient (/static/client.js)   mic → /ws/audio → Munsit → clause units → captions
//                                     each unit → model service → "motion" message
//   SadihAvatar (/static/avatar.js)   plays each motion message on the SMPL-X body (three.js)
//
// The screens only ever show what the client reports: its state drives the status badge, its interim/unit
// events drive the caption, its motion events drive the avatar. Captions keep working when there is no avatar.
import { go, back, onEnter, el, screen } from "./router.js";
import { actions, announce, esc } from "./ui.js";
import { prefs, onChange, SPEED } from "./settings.js";
import * as reply from "./reply.js";

const MIC_ERROR = /المايكروفون/;          // client.js _fail() message when getUserMedia is refused
const STATE = {                           // client.state → status badge on the live screen
  connecting: ["جارٍ الاتصال…", "amber"],
  live: ["يستمع…", "green"],
  finishing: ["يُنهي…", "amber"],
  idle: ["الميكروفون متوقف", ""],
  error: ["الميكروفون متوقف", ""],
};
const NO_AVATAR = "الترجمة بالإشارة غير متاحة الآن — النص فقط";
// server error code → [what happened, what to do]
const ERRORS = {
  busy: ["الخدمة مشغولة الآن.", "يستخدم صادح عدد كبير من الأشخاص في هذه اللحظة. انتظر قليلًا ثم أعد المحاولة."],
  time_cap: ["انتهت مدة الجلسة.", "لكل جلسة حدّ زمني حتى لا يبقى الميكروفون مفتوحًا دون قصد. ابدأ جلسة جديدة للمتابعة."],
  no_key: ["خدمة التعرّف على الكلام غير مهيّأة على الخادم.", "أبلغ فريق صادح: الخادم يحتاج مفتاح منصت."],
  munsit: ["انقطع الاتصال بخدمة التعرّف على الكلام (منصت).", "تحقّق من اتصالك بالإنترنت ثم أعد المحاولة. إذا تكرّر الخطأ فأبلغ فريق صادح."],
  network: ["تعذّر الاتصال بخادم صادح.", "تحقّق من اتصالك بالإنترنت ثم أعد المحاولة."],
};

let cfg = {};                 // GET /config
let avatar = null;            // SadihAvatar, once the body has loaded
let avatarState = "none";     // none | loading | ready | failed
let lastMotion = null;        // for Replay
let errorCode = "";
let wantStart = false;        // Start pressed while the previous session is still finishing
let stopWhenLive = false;     // Stop pressed while still connecting
let returnToReady = false;    // the session was started from Ready, so "Return" can just go Back
let sessionOver = false;      // ended while the user was on another screen (Settings, About…)
let errorWaiting = "";        // an error screen to show when the user comes back to the live screen
let startAfterCode = false;   // Start was blocked by the access-code gate
let needCode = () => {};      // main.js: open the access-code gate

const live = el("live");
const log = live.querySelector("[data-caption-log]");
const badge = live.querySelector("[data-state-badge]");
const avNote = live.querySelector("[data-av-note]");
const replayBtn = live.querySelector('[data-action="replay"]');
const pipBtn = live.querySelector('[data-action="floating"]');
const pipVideo = document.querySelector("[data-pip-video]");

// The shared client, plus two things this UI needs. A subclass, so /static/client.js (shared with /app) stays as it is.
//  - forget the previous session's server error code on every start, so a stale "busy" can never label a new mic
//    failure;
//  - `muted`: while the phone says a reply (reply mode, speech.js), silence goes out instead of the mic, so the
//    recogniser never hears the phone's own voice as the other person. Same frame size, all zeros, so the socket
//    and the recogniser's clock keep running. client.js sets the worklet's port handler just before it reports
//    "live"; this wraps it there. `audio` counts frames, for tests.
class SessionClient extends window.SadihClient {
  constructor(handlers) {
    super(handlers);
    this.muted = false;
    this.audio = { frames: 0, mutedFrames: 0 };
  }
  start() { this.errorCode = ""; this.muted = false; return super.start(); }
  _set(s) {
    const port = this.node?.port;
    if (s === "live" && port && !port.sadihMute) {
      const send = port.onmessage;
      port.onmessage = e => {
        this.audio.frames++;
        if (!this.muted) return send(e);
        this.audio.mutedFrames++;
        send({ data: new ArrayBuffer(e.data.byteLength) });
      };
      port.sadihMute = true;
    }
    super._set(s);
  }
}

export const client = new SessionClient({
  onState: s => {
    const [label, tone] = STATE[s] || STATE.idle;
    badge.textContent = label;
    badge.className = "badge has-dot " + tone;
    if (s === "live" && stopWhenLive) { stopWhenLive = false; client.stop(); }
    if (s === "connecting" || s === "idle" || s === "error") reply.reset();   // a card never outlives its session
    if (s === "idle") {
      if (wantStart) { wantStart = false; client.start(); return; }
      renderStopped();
      if (screen() === "live") go("stopped", { replace: true });    // the session really ended
      else sessionOver = true;
    }
    renderCaptions();
  },
  onInterim: () => renderCaptions(),
  onUnit: u => { renderCaptions(); if (prefs.captions) announce(u.text); reply.onUnit(u); },   // reply mode only
  onStats: () => renderCaptions(),
  onMotion: m => { lastMotion = m; avatar?.enqueue(m); updateControls(); },
  onMotionError: m => console.warn("no sign clip for unit", m.unit_id, m.message),
  onErrorCode: code => { errorCode = code; },
  onError: msg => showError(errorCode, msg),
});
reply.bind(client);

/* ───────── session ───────── */
function askForCode(message) {
  startAfterCode = true;
  needCode(message);
}

async function begin() {
  if (cfg.needs_code && !window.sadihCode.get()) return askForCode();
  // the explanation screen only when the browser has not already been given the mic
  const perm = await navigator.permissions?.query({ name: "microphone" }).catch(() => null);
  if (perm?.state === "granted" || screen() === "stopped") return startSession();
  returnToReady = screen() === "ready";
  go("permission");
}

function startSession() {
  if (cfg.needs_code && !window.sadihCode.get()) return askForCode();
  if (screen() === "ready") returnToReady = true;
  errorCode = "";
  sessionOver = false;
  errorWaiting = "";
  lastMotion = null;
  avatar?.clear();
  // a step the user should not go Back into (permission / stopped / error) is replaced by the live screen
  go("live", { replace: screen() !== "ready" });
  renderCaptions();
  updateControls();
  if (client.state === "finishing") wantStart = true;   // starts as soon as the last one has closed
  else client.start();
}

export function endSession() {
  wantStart = false;
  if (client.state === "connecting") stopWhenLive = true;
  else if (client.state === "live") client.stop();
  exitPiP();
}

function showError(code, msg) {
  const away = !["live", "permission"].includes(screen());     // e.g. in Settings: show it when they come back
  if (MIC_ERROR.test(msg)) return away ? (errorWaiting = "mic-error") : go("mic-error", { replace: true });
  if (code === "bad_code") {
    if (!away) go("ready", { replace: true });
    return askForCode("الرمز غير صحيح، جرّب مرة ثانية.");
  }
  const key = code === "busy" || code === "time_cap" || code === "no_key" ? code
    : code.startsWith("munsit") || msg.startsWith("Munsit") ? "munsit"
    : msg === "ما قدرنا نوصل للخادم." ? "network" : "";
  const [what, help] = ERRORS[key] || [msg.split(" · ")[0], "أعد المحاولة. إذا تكرّر الخطأ فأبلغ فريق صادح."];
  const page = el("session-error");
  page.querySelector("[data-error-message]").textContent = what;
  page.querySelector("[data-error-help]").textContent = help;
  if (away) errorWaiting = "session-error";
  else go("session-error", { replace: true });
}

/* ───────── captions ───────── */
// Follow the newest line, unless the user has scrolled up to read back (same rule as /app).
let follow = true;
log.addEventListener("scroll", () => { follow = log.scrollHeight - log.scrollTop - log.clientHeight < 60; }, { passive: true });

function renderCaptions() {
  const units = client.units;
  const parts = units.map((u, i) => `<span class="${i < units.length - 1 ? "old" : ""}">${esc(u.text)}</span>`);
  if (client.buffer) parts.push(`<span>${esc(client.buffer)}</span>`);
  if (client.pending) parts.push(`<span class="pending">${esc(client.pending)}</span>`);
  const hint = client.state === "live" ? "تكلّم… سيظهر النص هنا." : client.state === "connecting" ? "جارٍ تجهيز الميكروفون…" : "";
  log.innerHTML = parts.length ? parts.join(" ") : `<span class="hint">${hint}</span>`;
  if (follow) log.scrollTop = log.scrollHeight;
  live.querySelector("[data-mock-note]").hidden = !(client.mock || cfg.mock);
}

function renderStopped() {
  const last = client.transcript.at(-1) || client.buffer;
  const p = el("stopped").querySelector("[data-last-caption]");
  p.textContent = last || "لم يُعرض نص في هذه الجلسة.";
  p.classList.toggle("empty", !last);
}

/* ───────── avatar ───────── */
// Framed like the reference shot: head near the top, cut just below the hips, hands at the stomach in the lower
// third. The width floor is low enough that on a phone's stage (aspect ~1.12) the height sets the crop; it only
// takes over in a narrower box.
const FRAMING = { below: 0.05, above: 0.23, width: 0.9 };
async function setupAvatar() {
  if (!cfg.avatar || avatar || avatarState === "loading") return updateModeNotes();
  avatarState = "loading";
  updateModeNotes();
  try {
    const { SadihAvatar } = await import("/static/avatar.js");
    const av = new SadihAvatar(hostFor(screen()) || el("ready").querySelector(".av-host"), { framing: FRAMING });
    const code = window.sadihCode.get();
    await av.load("/avatar.glb" + (code ? "?code=" + encodeURIComponent(code) : ""));
    av.setSpeed(SPEED[prefs.speed]);
    avatar = av;
    avatarState = "ready";
    attachAvatar(screen());
  } catch (e) {
    avatarState = "failed";
    console.warn("avatar did not load:", e);
  }
  updateModeNotes();
  updateControls();
}

const hostFor = name => el(name)?.querySelector("[data-stage] .av-host");

// One canvas, moved to whichever screen is showing (welcome, ready, live, stopped).
function attachAvatar(name) {
  const host = hostFor(name);
  if (!avatar || !host) return;
  avatar.attach(host);
  for (const fig of document.querySelectorAll("[data-stage]")) fig.classList.toggle("has-av", fig.contains(avatar.canvas));
}

function updateModeNotes() {
  const signing = avatarState === "ready" || avatarState === "loading";
  el("ready").querySelector("[data-mode-note]").textContent = signing
    ? "يتحوّل الكلام إلى نص مباشر وإلى لغة الإشارة على الأفاتار." : NO_AVATAR + ".";
  live.querySelector("[data-mode-note]").textContent = signing
    ? "يظهر النص فور نطقه، وتتبعه الإشارة على الأفاتار." : "يظهر النص فور نطقه.";
  avNote.classList.toggle("amber", !signing);
  avNote.textContent = avatarState === "loading" ? "الأفاتار يجهز…" : signing ? "" : NO_AVATAR;
}

function updateControls() {
  replayBtn.hidden = !(avatar && lastMotion);
  pipBtn.hidden = !(avatar && pipSupported());
}

// Say so when the avatar is behind the speaker; the captions are always current. (Same note as /app.)
setInterval(() => {
  if (!avatar || screen() !== "live") return;
  const s = avatar.stats;
  avNote.textContent = s.queued && s.lag_s >= 2 ? `متأخر ${s.lag_s.toFixed(0)} ث` : "";
}, 500);

onChange(p => avatar?.setSpeed(SPEED[p.speed]));

/* ───────── picture-in-picture: the avatar canvas as a video stream ───────── */
const pipSupported = () => document.pictureInPictureEnabled && typeof HTMLCanvasElement.prototype.captureStream === "function";
const pipNote = t => { live.querySelector("[data-pip-feedback]").textContent = t; if (t) announce(t); };

async function togglePiP() {
  if (document.pictureInPictureElement === pipVideo) return exitPiP();
  try {
    if (!pipVideo.srcObject) pipVideo.srcObject = avatar.canvas.captureStream(24);
    await pipVideo.play();
    await pipVideo.requestPictureInPicture();
  } catch (e) {
    pipNote("تعذّر فتح النافذة العائمة على هذا المتصفح.");
  }
}
function exitPiP() {
  if (document.pictureInPictureElement === pipVideo) document.exitPictureInPicture().catch(() => {});
}
pipVideo.addEventListener("enterpictureinpicture", () => {
  pipBtn.setAttribute("aria-pressed", "true");
  pipNote("النافذة العائمة مفتوحة. يمكنك فتح تطبيق آخر وتبقى الإشارة ظاهرة.");
});
pipVideo.addEventListener("leavepictureinpicture", () => { pipBtn.setAttribute("aria-pressed", "false"); pipNote(""); });

/* ───────── screens ───────── */
onEnter((to, from) => {
  attachAvatar(to);
  if (to === "live") {
    renderCaptions();
    // came back (e.g. from Settings) after the session had ended or failed
    if (errorWaiting) { const page = errorWaiting; errorWaiting = ""; go(page, { replace: true }); }
    else if (sessionOver) { sessionOver = false; go("stopped", { replace: true }); }
  }
  // back at the start: the session is over
  if (["ready", "welcome", "account-options"].includes(to)) endSession();
});

Object.assign(actions, {
  begin,
  allow: () => startSession(),
  deny: () => go("mic-error", { replace: true }),
  retry: () => startSession(),
  stop: () => endSession(),
  "to-ready": () => {
    if (returnToReady) { returnToReady = false; back(); }    // the entry under this one is Ready
    else go("ready", { replace: true });
  },
  replay: () => { if (avatar && lastMotion) avatar.enqueue(lastMotion); },
  floating: togglePiP,
});

// main.js calls this once /config has answered
export function configure(config, openGate) {
  cfg = config || {};
  needCode = openGate;
  reply.configure(cfg);
  updateModeNotes();
  if (cfg.needs_code && !window.sadihCode.get()) needCode();   // ask up front, like /app
  else setupAvatar();
}
export function codeEntered() {
  setupAvatar();
  if (startAfterCode) { startAfterCode = false; startSession(); }
}
