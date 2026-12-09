// «الوضع العادي» ↔ «وضع الرد», the switch on the live screen.
//
//   normal  captions + signing only. Nothing here or in reply.js calls the server: zero /api requests.
//   reply   the same, plus the reply card (reply.js) when the speaker asks the Deaf person something.
//
// Default normal; the choice is remembered on this phone (localStorage) and can be changed mid-session without
// touching the live session.
import { actions, announce } from "./ui.js";

const KEY = "sadih.mode";

function read() {
  try { return localStorage.getItem(KEY) === "reply" ? "reply" : "normal"; } catch { return "normal"; }
}

export let mode = read();
const listeners = [];
export const onModeChange = fn => listeners.push(fn);
export const replyOn = () => mode === "reply";

function paint() {
  for (const b of document.querySelectorAll('[data-action="mode"]')) {
    b.setAttribute("aria-pressed", String(b.dataset.value === mode));
  }
}

export function setMode(next) {
  next = next === "reply" ? "reply" : "normal";
  if (next === mode) return;
  mode = next;
  try { localStorage.setItem(KEY, mode); } catch {}
  paint();
  announce(next === "reply" ? "وضع الرد: ستظهر ردود مقترحة عندما يُطرح عليك سؤال." : "الوضع العادي.");
  for (const fn of listeners) fn(mode);
}

actions.mode = ({ value }) => setMode(value);
paint();
