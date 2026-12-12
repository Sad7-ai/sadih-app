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
