// Saying the Deaf person's chosen reply out loud, for the hearing speaker (reply mode only).
//
//   server voice   /config tts !== "device" (Groq's Saudi voice, say): POST /api/speak → audio → play
//   phone's voice  speechSynthesis, ar-SA: when there is no server voice, when it fails (409 / 413 / 502 / no
//                  answer), and straight away for a reply longer than the server voice takes (tts_max_chars)
//
// While the phone speaks, the mic is muted (the client sends silence instead), so the recogniser never hears the
// phone's own voice as the other person; it comes back 0.4 s after the voice ends. The session never stops.
// Ported from Sad7-ai/kitchen (Ziyad), the Speech object of stage1/web/sadih/app.js, without the Android bridge.
import { api } from "./ui.js";

const ROUTE_MAX = 300;                 // /api/speak cuts any text at 300 characters; longer goes to the phone
let client = null;                     // the live SadihClient (translation.js), for `muted`
let cfg = {};                          // GET /config
let audio = null, timer = 0, done = null;

// For tests and the console: which voice said the last reply.
export const stats = { server: 0, device: 0, last: "" };

export function bind(c) { client = c; }
export function configure(c) { cfg = c || {}; }

const serverVoice = () => !!cfg.tts && cfg.tts !== "device";
const fits = text => text.length <= ROUTE_MAX && (!cfg.tts_max_chars || text.length <= cfg.tts_max_chars);

function mute(on) {
  if (!client) return;
  if (on) client.muted = true;
  else setTimeout(() => { if (!done) client.muted = false; }, 400);   // the tail of the voice, too
}

// Called straight from the tap, so mobile browsers let the audio play once it arrives.
export function say(text, { onstart, onend } = {}) {
  stop();
  const finish = () => {
    if (done !== finish) return;
    done = null; clearTimeout(timer);
    mute(false);
    onend?.();
  };
  done = finish;
  mute(true);
  timer = setTimeout(finish, Math.min(20000, 2500 + 110 * text.length));   // engines do not always say "end"
  if (!serverVoice() || !fits(text)) return device(text, onstart, finish);

  const a = audio || (audio = new Audio());
  a.onplaying = a.onended = a.onerror = null;
  a.src = SILENT; a.play().catch(() => {});                                 // unlock audio inside the tap
  api("/api/speak", { text }, 12000).then(async r => {
    if (done !== finish) return;
    let url = "";
    try { if (r && r.ok) url = URL.createObjectURL(await r.blob()); } catch { url = ""; }
    if (done !== finish) { if (url) URL.revokeObjectURL(url); return; }
    if (!url) return device(text, onstart, finish);
    stats.server++; stats.last = "server";
    a.onplaying = () => {
      onstart?.();
      clearTimeout(timer);                                                  // the real length is known now
      const left = Number.isFinite(a.duration) ? a.duration - a.currentTime : 15;
      timer = setTimeout(finish, Math.min(30000, left * 1000 + 1500));
    };
    a.onended = a.onerror = () => { URL.revokeObjectURL(url); finish(); };
    a.src = url;
    a.play().catch(() => {                                                  // e.g. autoplay refused
      a.onplaying = a.onended = a.onerror = null;
      URL.revokeObjectURL(url);
      if (done === finish) device(text, onstart, finish);
    });
  });
}

function voice() {
  const vs = window.speechSynthesis?.getVoices?.() || [];
  return vs.find(v => /^ar[-_]SA/i.test(v.lang)) || vs.find(v => /^ar/i.test(v.lang)) || null;
}

function device(text, onstart, finish) {
  stats.device++; stats.last = "device";
  const ss = window.speechSynthesis;
  if (!ss || typeof SpeechSynthesisUtterance === "undefined") return finish();
  const u = new SpeechSynthesisUtterance(text);
  u.lang = "ar-SA"; u.rate = 0.95;
  const v = voice(); if (v) u.voice = v;
  u.onstart = () => onstart?.();
  u.onend = u.onerror = () => finish();
  try { ss.cancel(); } catch {}
  ss.speak(u);
}

export function stop() {
  if (done) { done = null; clearTimeout(timer); mute(false); }
  try { window.speechSynthesis?.cancel(); } catch {}
  if (audio) { try { audio.pause(); } catch {} }
}

export const speaking = () => !!done;

// a few milliseconds of silence, to unlock audio playback inside a tap
const SILENT = (() => {
  const n = 160, b = new ArrayBuffer(44 + n * 2), v = new DataView(b);
  const w = (o, s) => [...s].forEach((c, i) => v.setUint8(o + i, c.charCodeAt(0)));
  w(0, "RIFF"); v.setUint32(4, 36 + n * 2, true); w(8, "WAVEfmt "); v.setUint32(16, 16, true); v.setUint16(20, 1, true);
  v.setUint16(22, 1, true); v.setUint32(24, 16000, true); v.setUint32(28, 32000, true); v.setUint16(32, 2, true);
  v.setUint16(34, 16, true); w(36, "data"); v.setUint32(40, n * 2, true);
  return URL.createObjectURL(new Blob([b], { type: "audio/wav" }));
})();
