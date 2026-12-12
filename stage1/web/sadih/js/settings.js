// Accessibility settings: avatar size, text size, captions on/off, signing speed.
// Saved in localStorage (same key as the prototype). Edits are a draft until Save; Save returns to the screen the
// user came from WITHOUT ending a live session; leaving with unsaved edits asks first.
import { go, back, guard, onEnter, el } from "./router.js";
import { actions, announce, toast, confirmDiscard } from "./ui.js";

const KEY = "sadih.accessibility.v2";
export const DEFAULTS = Object.freeze({ speed: "normal", avatarSize: 50, captionSize: 50, captions: true });
export const SPEED = { slow: 0.5, normal: 1, fast: 1.5 };              // multiplier for SadihAvatar.setSpeed
const SPEED_NAMES = { slow: "بطيئة", normal: "عادية", fast: "سريعة" };
const avatarScale = v => (56 + v * .44) + "%";
const captionScale = v => (1 + v * .0075) + "rem";
const percent = v => Number.isInteger(v) && v >= 0 && v <= 100;

function read() {
  try {
    const s = JSON.parse(localStorage.getItem(KEY));
    if (!s) return { ...DEFAULTS };
    return {
      speed: Object.hasOwn(SPEED, s.speed) ? s.speed : DEFAULTS.speed,
      avatarSize: percent(s.avatarSize) ? s.avatarSize : DEFAULTS.avatarSize,
      captionSize: percent(s.captionSize) ? s.captionSize : DEFAULTS.captionSize,
      captions: typeof s.captions === "boolean" ? s.captions : DEFAULTS.captions,
    };
  } catch { return { ...DEFAULTS }; }
}
function persist(p) { try { localStorage.setItem(KEY, JSON.stringify(p)); } catch {} }

export let prefs = read();
let draft = { ...prefs };
const listeners = [];
export const onChange = fn => listeners.push(fn);
const same = (a, b) => Object.keys(DEFAULTS).every(k => a[k] === b[k]);

// Apply saved preferences everywhere: CSS variables for sizes, a body class for captions, listeners for speed.
export function apply() {
  const root = document.documentElement.style;
  root.setProperty("--avatar-scale", avatarScale(prefs.avatarSize));
  root.setProperty("--caption-size", captionScale(prefs.captionSize));
  document.body.classList.toggle("captions-off", !prefs.captions);
  for (const b of document.querySelectorAll("[data-speed-badge]")) b.textContent = "السرعة: " + SPEED_NAMES[prefs.speed];
  for (const fn of listeners) fn(prefs);
}

export function reset() { prefs = { ...DEFAULTS }; persist(prefs); apply(); }

/* ───────── the settings screen ───────── */
const screen = el("settings");
const video = screen.querySelector(".settings-video");
const still = screen.querySelector("[data-preview-avatar] .review-neutral");

function fillControls() {
  for (const input of screen.querySelectorAll("input[data-setting]")) {
    if (input.type === "checkbox") input.checked = draft[input.dataset.setting];
    else input.value = draft[input.dataset.setting];
  }
  preview();
}

function preview() {
  screen.querySelector("[data-preview-avatar]").style.setProperty("--avatar-scale", avatarScale(draft.avatarSize));
  const example = screen.querySelector("[data-preview-caption]");
  example.style.setProperty("--caption-size", captionScale(draft.captionSize));
  example.hidden = !draft.captions;
  screen.querySelector("[data-preview-caption-off]").hidden = draft.captions;
  screen.querySelector("[data-preview-speed]").textContent = SPEED_NAMES[draft.speed];
  for (const b of screen.querySelectorAll('[data-action="speed"]')) b.setAttribute("aria-pressed", String(b.dataset.value === draft.speed));
  video.playbackRate = SPEED[draft.speed];
}

// The preview plays the prototype's original recorded clip at the chosen speed.
video.addEventListener("loadeddata", () => {
  video.hidden = false; still.hidden = true;
  video.playbackRate = SPEED[draft.speed];
  if (!matchMedia("(prefers-reduced-motion: reduce)").matches && !screen.hidden) video.play().catch(() => {});
});
onEnter(to => {
  if (to !== "settings") { video.pause(); return; }
  if (!video.src) video.src = video.dataset.src;
  else if (!matchMedia("(prefers-reduced-motion: reduce)").matches) video.play().catch(() => {});
});

screen.addEventListener("input", e => {
  const key = e.target.dataset.setting;
  if (!key) return;
  draft[key] = e.target.type === "checkbox" ? e.target.checked : e.target.valueAsNumber;
  preview();
});

guard("settings", () => same(draft, prefs) || confirmDiscard());

Object.assign(actions, {
  settings: () => {                     // from the drawer; Back / Save return to wherever that was
    draft = { ...prefs };
    fillControls();
    go("settings");
  },
  speed: ({ value }) => {
    if (!Object.hasOwn(SPEED, value)) return;
    draft.speed = value;
    preview();
  },
  "restore-defaults": () => {
    draft = { ...DEFAULTS };
    fillControls();
    announce("تمت استعادة الإعدادات الافتراضية. اضغط حفظ لتطبيقها.");
  },
  save: () => {
    prefs = { ...draft };
    persist(prefs);
    apply();
    toast("تم حفظ التغييرات.");
    back();                             // no unsaved edits now, so the guard lets it through
  },
});
