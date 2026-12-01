// Screen switching with real browser history, so the on-screen back arrows, the browser's Back button and
// Android's system Back all do the same thing.
//
//   go("settings")                 push a screen
//   go("live", { replace: true })  swap the current entry (a step the user should not go "back" into)
//   back()                         same as the system Back button
//
// Modules hook in with:
//   onEnter(fn)            fn(to, from) after every screen change
//   guard(screen, fn)      before leaving `screen` by Back; fn() returns true (nothing to lose) or a
//                          Promise<boolean> from asking the user (false = stay)
//   redirect(fn)           fn(screen) may return another screen name, e.g. "ready" for the sign-in screens
//                          once signed in, so Back never lands on a screen that no longer makes sense

const app = document.querySelector("#app");
const screens = new Map([...app.querySelectorAll(".screen")].map(el => [el.dataset.screen, el]));
const enterHooks = [];
const guards = new Map();
let redirectFn = s => s;
let current = null;
let overlay = null;        // an open drawer owns one history entry, so Back closes it first
let bypassGuard = false;
let overlayClosed = null;  // resolves closeOverlay() once the drawer's history entry is gone

export const screen = () => current;
export const el = name => screens.get(name);
export const onEnter = fn => enterHooks.push(fn);
export const guard = (name, fn) => guards.set(name, fn);
export const redirect = fn => { redirectFn = fn; };

function show(name, { focus = true } = {}) {
  if (!screens.has(name)) throw new Error("no screen " + name);
  const from = current;
  for (const [key, section] of screens) section.hidden = key !== name;
  app.dataset.current = current = name;
  for (const fn of enterHooks) fn(name, from);
  if (focus) {
    screens.get(name).querySelector("h1")?.focus({ preventScroll: true });
    window.scrollTo({ top: 0, behavior: "instant" });
  }
}

export function go(name, { replace = false, focus = true } = {}) {
  name = redirectFn(name) || name;
  if (overlay) {                       // navigating from inside the drawer: its history entry becomes the screen
    overlay.close(); overlay = null; replace = true;
  }
  history[replace ? "replaceState" : "pushState"]({ screen: name }, "");
  show(name, { focus });
}

export const back = () => history.back();

// The drawer: pushes an entry for the same screen, so system Back closes it instead of leaving the screen.
export function openOverlay(dialog) {
  overlay = dialog;
  history.pushState({ screen: current, overlay: true }, "");
  dialog.showModal();
  dialog.addEventListener("close", () => {
    if (overlay === dialog) { overlay = null; history.back(); }   // closed by ✕, Esc or the backdrop
  }, { once: true });
}

// Close the drawer and wait until its history entry has been popped, before opening another dialog.
export function closeOverlay() {
  if (!overlay) return Promise.resolve();
  return new Promise(resolve => { overlayClosed = resolve; overlay.close(); });
}

addEventListener("popstate", async e => {
  if (overlay) {                       // Back with the drawer open: just close it
    const d = overlay; overlay = null; d.close();
    return;
  }
  if (overlayClosed) { overlayClosed(); overlayClosed = null; }
  const target = e.state?.screen;
  if (!target || (target === current && !e.state.overlay)) return;   // the drawer closed; same screen
  const verdict = !bypassGuard && guards.get(current)?.();   // true = nothing to lose, or a Promise<boolean>
  if (verdict && verdict !== true) {
    history.pushState({ screen: current }, "");               // undo the pop while we ask
    if (await verdict) { bypassGuard = true; history.back(); }
    return;
  }
  bypassGuard = false;
  const to = redirectFn(target) || target;
  if (to !== target) history.replaceState({ screen: to }, "");
  show(to);
});
