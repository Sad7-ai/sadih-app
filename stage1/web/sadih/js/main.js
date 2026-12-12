// Boot: wire the modules together, ask the server what it offers (/config), show the first screen.
//
//   router.js       which screen is showing, and browser history (Back)
//   account.js      simulated accounts, drawer, profile
//   settings.js     accessibility settings (localStorage)
//   translation.js  the live pipeline: SadihClient + SadihAvatar
//   mode.js         «الوضع العادي» ↔ «وضع الرد» (localStorage)
//   reply.js        reply mode: the reply card (+ speech.js, the voice that says the chosen reply)
import { go, back } from "./router.js";
import { actions } from "./ui.js";
import * as account from "./account.js";
import * as settings from "./settings.js";
import * as translation from "./translation.js";
import * as reply from "./reply.js";

/* ───────── access code (only when the server sets SADIH_ACCESS_CODE; same rules as /app) ───────── */
const gate = document.querySelector("#gate-dialog");
const gateInput = gate.querySelector("#gate-code");
function openGate(message = "") {
  gate.querySelector("[data-gate-error]").textContent = message;
  gateInput.value = "";
  if (!gate.open) gate.showModal();
  gateInput.focus();
}
gate.querySelector("[data-gate-form]").addEventListener("submit", e => {
  const code = gateInput.value.trim();
  if (!code) { e.preventDefault(); return; }
  window.sadihCode.set(code);          // remembered in localStorage; the server re-checks it on every session
  translation.codeEntered();           // load the avatar body, and resume a Start the gate interrupted
});

/* ───────── wiring ───────── */
account.setOnSignOut(translation.endSession);
actions.back = back;                   // every on-screen back arrow = the system Back button
actions.reset = () => {                // the prototype's "restart the experience" link
  translation.endSession();
  settings.reset();
  go(account.current() ? "ready" : "welcome", { replace: true });
};

document.addEventListener("click", e => {
  const control = e.target.closest("[data-action]");
  if (!control || control.disabled) return;
  if (control.tagName === "A") e.preventDefault();
  actions[control.dataset.action]?.(control.dataset, control);
});

settings.apply();
go(account.current() ? "ready" : "welcome", { replace: true, focus: false });

// The server says whether it needs a code and whether the avatar is available; it never sends the code itself.
fetch("/config", { cache: "no-store" })
  .then(r => r.json())
  .catch(() => ({}))
  .then(cf => translation.configure(cf, openGate));

// Installable on its own (/sadih/manifest.webmanifest, scope /sadih). Uses the site's existing /sw.js as is;
// it is network-first, so it never pins an old build.
if ("serviceWorker" in navigator) navigator.serviceWorker.register("/sw.js", { scope: "/" }).catch(() => {});

// For tests and the console: the one live session.
window.sadihApp = { client: translation.client, reply: reply.debug };
