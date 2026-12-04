// Simulated accounts, exactly as in the HCI prototype: nothing leaves the browser, passwords are never stored,
// and the "session" lives in sessionStorage. Sign in, sign up, guest, demo account, profile, edit, sign out.
import { go, back, guard, onEnter, redirect, openOverlay, closeOverlay, el } from "./router.js";
import { actions, announce, toast, confirmDiscard } from "./ui.js";

const KEY = "sadih.demo-session.v1";
const DEMO = Object.freeze({ kind: "signed-in", firstName: "مستخدم", lastName: "صادح التجريبي", email: "sadih@example.com" });
const MAX_EMAIL = 254, MIN_PASSWORD = 8;
const ONBOARDING = ["welcome", "account-options"];
const AUTH_FORMS = ["sign-in", "sign-up"];
const MENU_SCREENS = ["ready", "live", "stopped"];

const displayName = ({ firstName, lastName }) => lastName ? firstName + " " + lastName : firstName;

function isValidEmail(email) {
  if (!email || email.length > MAX_EMAIL) return false;
  const field = document.createElement("input");
  field.type = "email";
  field.value = email;
  return field.value === email && field.validity.valid && /@[^@.]+\.[^@]+$/.test(email);
}

function read() {
  try {
    const s = JSON.parse(sessionStorage.getItem(KEY));
    if (s?.kind === "guest") return { kind: "guest" };
    if (s?.kind === "signed-in" && isValidEmail(s.email) && typeof s.firstName === "string" && s.firstName.trim() &&
        s.firstName.length <= 80 && typeof s.lastName === "string" && s.lastName.length <= 80) {
      return { kind: "signed-in", firstName: s.firstName.trim(), lastName: s.lastName.trim(), email: s.email };
    }
  } catch {}
  return null;
}

let account = read();
export const current = () => account;
const signedIn = () => account?.kind === "signed-in";

function setAccount(session) {
  account = session;
  try { session ? sessionStorage.setItem(KEY, JSON.stringify(session)) : sessionStorage.removeItem(KEY); } catch {}
}

// Which screen to actually show, so Back never lands on a screen that no longer fits the account state.
redirect(name => {
  if (!account) return [...ONBOARDING, ...AUTH_FORMS].includes(name) ? name : "welcome";
  if (ONBOARDING.includes(name)) return "ready";
  if (signedIn() && AUTH_FORMS.includes(name)) return "ready";
  if (!signedIn() && name.startsWith("profile")) return "ready";
  return name;
});

const menuButton = document.querySelector('[data-action="open-menu"]');
onEnter(to => {
  menuButton.hidden = !(account && MENU_SCREENS.includes(to));
  if (to === "profile") fillProfile();
  if (to === "profile-edit") fillEdit();
  if (AUTH_FORMS.includes(to)) clearForm(el(to).querySelector("form"));
});

/* ───────── drawer ───────── */
const drawer = document.querySelector("#navigation-drawer");
const signOutDialog = document.querySelector("#sign-out-dialog");

function openDrawer() {
  if (drawer.open || !account) return;
  for (const n of drawer.querySelectorAll("[data-signed-in]")) n.hidden = !signedIn();
  for (const n of drawer.querySelectorAll("[data-guest]")) n.hidden = signedIn();
  drawer.querySelector("[data-drawer-name]").textContent = signedIn() ? displayName(account) : "ضيف";
  drawer.querySelector("[data-drawer-email]").textContent = signedIn() ? account.email : "";
  openOverlay(drawer);
  menuButton.setAttribute("aria-expanded", "true");
  drawer.querySelector('[data-action="close-menu"]').focus();
}
drawer.addEventListener("click", e => { if (e.target === drawer) drawer.close(); });   // tap on the backdrop
drawer.addEventListener("close", () => menuButton.setAttribute("aria-expanded", "false"));

/* ───────── profile ───────── */
function fillProfile() {
  if (!signedIn()) return;
  el("profile").querySelector("[data-profile-name]").textContent = displayName(account);
  el("profile").querySelector("[data-profile-email]").textContent = account.email;
}
function fillEdit() {
  const f = el("profile-edit").querySelector("form");
  clearForm(f);
  if (!signedIn()) return;
  f.elements["first-name"].value = account.firstName;
  f.elements["last-name"].value = account.lastName;
  f.elements.email.value = account.email;
}
function editChanged() {
  const f = el("profile-edit").querySelector("form");
  return signedIn() && (f.elements["first-name"].value.trim() !== account.firstName ||
    f.elements["last-name"].value.trim() !== account.lastName || f.elements.email.value.trim() !== account.email);
}
guard("profile-edit", () => !editChanged() || confirmDiscard());

/* ───────── form validation (unchanged from the prototype) ───────── */
const NAME_REQUIRED = {
  "first-name": "أدخل الاسم الأول. يجب ألا يقل عن حرف واحد.",
  "last-name": "أدخل الاسم الأخير. يجب ألا يقل عن حرف واحد.",
};
function validationMessage(input) {
  const value = input.value;
  switch (input.name) {
    case "first-name": case "last-name":
      return value.trim() ? "" : NAME_REQUIRED[input.name];
    case "email":
      if (!value.trim()) return "أدخل البريد الإلكتروني.";
      return isValidEmail(value.trim()) ? "" : "أدخل بريدًا إلكترونيًا بصيغة صحيحة، مثل name@hotmail.com.";
    case "password":
      if (!value.trim()) return "أدخل كلمة المرور.";
      return Array.from(value).length >= MIN_PASSWORD ? "" : "يجب ألا تقل كلمة المرور عن ٨ أحرف.";
    case "confirmation":
      if (!value) return "أعد إدخال كلمة المرور.";
      return value === input.form.elements.namedItem("password").value ? "" : "كلمتا المرور غير متطابقتين.";
    default: return "";
  }
}
function showFieldError(input, message) {
  const error = document.getElementById(input.id + "-error");
  if (!error) return;
  error.textContent = message;
  error.hidden = !message;
  message ? input.setAttribute("aria-invalid", "true") : input.removeAttribute("aria-invalid");
}
function clearForm(form) {
  form.reset();
  for (const input of form.querySelectorAll("input")) showFieldError(input, "");
}

const app = document.querySelector("#app");
app.addEventListener("focusout", e => {
  const input = e.target;
  if (input instanceof HTMLInputElement && input.form?.matches("[data-account-form]") &&
      (input.value || input.getAttribute("aria-invalid") === "true")) showFieldError(input, validationMessage(input));
});
app.addEventListener("input", e => {
  const input = e.target;
  if (!(input instanceof HTMLInputElement) || !input.form?.matches("[data-account-form]")) return;
  if (input.getAttribute("aria-invalid") === "true") showFieldError(input, validationMessage(input));
  const confirmation = input.form.elements.namedItem("confirmation");
  if (input.name === "password" && confirmation?.value) showFieldError(confirmation, validationMessage(confirmation));
});
app.addEventListener("submit", e => {
  const form = e.target;
  if (!form.matches?.("[data-account-form]")) return;
  e.preventDefault();
  let firstError = null;
  for (const input of form.querySelectorAll("input")) {
    const message = validationMessage(input);
    showFieldError(input, message);
    if (message && !firstError) firstError = input;
  }
  if (firstError) { firstError.focus(); announce(validationMessage(firstError)); return; }

  const mode = form.dataset.accountForm;
  const val = name => form.elements.namedItem(name)?.value.trim() || "";
  const email = val("email");
  for (const p of form.querySelectorAll('input[type="password"], input[name="password"], input[name="confirmation"]')) p.value = "";
  if (mode === "profile-edit") {
    setAccount({ kind: "signed-in", firstName: val("first-name"), lastName: val("last-name"), email });
    toast("تم حفظ التغييرات.");
    back();                                    // to the profile; the guard sees no unsaved edits now
  } else if (mode === "sign-up") {
    start({ kind: "signed-in", firstName: val("first-name"), lastName: val("last-name"), email }, "تم إنشاء الحساب وتسجيل الدخول.");
  } else {
    start({ kind: "signed-in", firstName: DEMO.firstName, lastName: DEMO.lastName, email }, "تم تسجيل الدخول.");
  }
});

function start(session, message) {
  setAccount(session);
  go("ready");
  if (message) toast(message);
}

// Sign-out must also end a live session; main.js sets this.
export let onSignOut = () => {};
export const setOnSignOut = fn => { onSignOut = fn; };

function togglePassword({ target }, control) {
  const input = document.getElementById(target);
  const show = input.type === "password";
  input.type = show ? "text" : "password";
  control.setAttribute("aria-pressed", String(show));
  control.querySelector("use").setAttribute("href", show ? "#i-eye-off" : "#i-eye");
}

Object.assign(actions, {
  continue: () => go("account-options"),
  "open-sign-in": () => go("sign-in"),
  "open-sign-up": () => go("sign-up"),
  "switch-account-form": ({ view }) => go(view, { replace: true }),
  "start-guest": () => start({ kind: "guest" }, "تتابع الآن كضيف."),
  "demo-sign-in": () => start(DEMO, "تم تسجيل الدخول بالحساب التجريبي."),
  "toggle-password": togglePassword,
  "open-menu": openDrawer,
  "close-menu": () => drawer.close(),
  "open-profile": () => { if (signedIn()) go("profile"); },
  "open-about": () => go("about"),
  "edit-profile": () => go("profile-edit"),
  "request-sign-out": async () => {
    if (!signedIn()) return;
    await closeOverlay();                      // the drawer gives its history entry back first
    signOutDialog.showModal();
    signOutDialog.querySelector('[data-action="cancel-sign-out"]').focus();
  },
  "cancel-sign-out": () => signOutDialog.close(),
  "confirm-sign-out": () => {
    signOutDialog.close();
    onSignOut();
    setAccount(null);
    go("account-options", { replace: true });
    toast("تم تسجيل الخروج.");
  },
});

