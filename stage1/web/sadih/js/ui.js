// Small shared helpers. Every button in index.html carries data-action="name"; each module adds its handlers to
// `actions`, and main.js routes clicks to them.

export const actions = {};

export const esc = s => String(s).replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

const live = document.querySelector("#announcement");
export function announce(text) {               // for screen readers
  live.textContent = "";
  requestAnimationFrame(() => { live.textContent = text; });
}

const toastEl = document.querySelector("[data-toast]");
let toastTimer;
export function toast(text) {                  // a short visible confirmation ("تم حفظ التغييرات.")
  toastEl.querySelector("span").textContent = text;
  toastEl.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { toastEl.hidden = true; }, 2600);
  announce(text);
}

// "Discard unsaved changes?" Resolves true when the user chooses to discard.
const confirmEl = document.querySelector("#confirm-dialog");
export function confirmDiscard() {
  return new Promise(resolve => {
    let discard = false;
    confirmEl.querySelector('[data-confirm="discard"]').onclick = () => { discard = true; confirmEl.close(); };
    confirmEl.querySelector('[data-confirm="keep"]').onclick = () => confirmEl.close();
    confirmEl.addEventListener("close", () => resolve(discard), { once: true });
    confirmEl.showModal();
  });
}

// POST JSON to one of the server's /api routes (reply mode only), with the access code and a time limit.
// Resolves to the Response, or null when the server could not be reached in time: callers then fall back.
export async function api(path, body, ms) {
  const ctl = new AbortController(), timer = setTimeout(() => ctl.abort(), ms);
  const code = window.sadihCode.get();
  try {
    return await fetch(path, {
      method: "POST", signal: ctl.signal, cache: "no-store",
      headers: { "Content-Type": "application/json", ...(code ? { "X-Sadih-Code": code } : {}) },
      body: JSON.stringify(body),
    });
  } catch { return null; } finally { clearTimeout(timer); }
}
