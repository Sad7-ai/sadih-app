// The reply card, in reply mode only (mode.js). Captions, the avatar and the live session carry on underneath it.
//
//   each unit ──▶ collected until the recogniser closes the sentence (sentence_final)
//            ──▶ POST /api/next-reply {sentence, context, is_question}
//                  AI on:  Gemini decides whether the Deaf person is being asked something, and writes 2–3
//                          first-person replies
//                  no AI / AI failed / too slow:  the recogniser's is_question rule decides, placeholder replies
//                  server unreachable:  the rule decides here, with the two help replies
//            ──▶ needs_reply → the card: the question, the replies, «اكتب ردك», «ردود أخرى», ✕
//   a reply tapped (or typed and sent) ──▶ shown large for the speaker, and said out loud (speech.js)
//
// Ported from Sad7-ai/kitchen (Ziyad): onUnit / nextReply / openCard / askOptions / choose / renderCard of
// stage1/web/sadih/app.js, rebuilt for this UI. In normal mode nothing here calls the server.
import { el } from "./router.js";
import { announce, api, esc } from "./ui.js";
import * as speech from "./speech.js";
import { replyOn, onModeChange } from "./mode.js";

// the help replies, for when the server cannot be reached at all (the same two the server's placeholder gives)
const HELP = [{ label: "أعد لو سمحت", say: "ممكن تعيد لو سمحت؟" }, { label: "اكتبها لي", say: "ممكن تكتبها لي؟" }];

const box = el("live").querySelector("[data-reply-card]");
let client = null;
let sentence = [];            // the units of the sentence being heard
let card = null;              // {key, question, context, state, options, source, model, ai_error, chosen, draft}
let queued = null;            // a newer question that came while the Deaf person was typing or the phone speaking
let epoch = 0;                // bumped on reset, so a late answer for an old session or mode is dropped

export function bind(c) { client = c; speech.bind(c); }
export const configure = speech.configure;

const qText = t => { t = (t || "").trim(); return /[؟?]$/.test(t) ? t : t + "؟"; };
const busy = c => c && (c.state === "typing" || c.state === "speaking");

/* ───────── from the live session (translation.js) ───────── */
export function onUnit(u) {
  if (!replyOn() || !client) return;
  sentence.push(u);
  if (u.sentence_final) nextReply();
}

// The session ended or started, or the mode went back to normal: no card, nothing pending, the phone quiet.
export function reset() {
  epoch++;
  sentence = []; queued = null; card = null;
  speech.stop();
  render();
}
onModeChange(m => { if (m !== "reply") reset(); });

async function nextReply() {
  const units = sentence;
  sentence = [];
  if (!units.length) return;
  const my = epoch, last = units.at(-1);
  const text = units.map(x => x.text).join(" "), isQ = units.some(x => x.is_question);
  const n = client.units.length - units.length;
  const context = client.units.slice(Math.max(0, n - 5), Math.max(0, n)).map(x => x.text);
  const r = await api("/api/next-reply", { sentence: text, context, is_question: isQ }, 3000);
  let j = null;
  try { j = r && r.ok ? await r.json() : null; } catch { j = null; }
  if (my !== epoch || !replyOn()) return;
  if (!j) {                                                     // no server: the question rule, here
    if (!isQ) return;
    j = { needs_reply: true, question: text, options: HELP, kind: "rule", source: "placeholder", ai_error: true };
  }
  if (!j.needs_reply) return;
  const next = {
    key: last.unit_id, question: j.kind === "ai" ? j.question || text : qText(j.question || text), context,
    state: "shown", options: j.options?.length ? j.options : HELP, source: j.source, model: j.model || "",
    ai_error: !!j.ai_error, draft: "",
  };
  if (card && card.key > next.key) return;                     // a later sentence's card is already up
  if (busy(card)) { queued = next; return; }                   // never lose what they are typing or hearing
  open(next);
}

function open(next) {
  card = next;
  render();
  announce("سؤال لك: " + card.question);
  box.scrollIntoView({ block: "nearest", behavior: "smooth" });
}

function openQueued() {
  if (!queued || busy(card)) return;
  const next = queued;
  queued = null;
  open(next);
}

/* ───────── what the card does ───────── */
async function moreOptions() {                                 // «ردود أخرى»
  const c = card;
  if (!c || c.state !== "shown") return;
  c.state = "loading";
  render();
  const r = await api("/api/reply-options", { question: c.question, context: c.context }, 8000);
  let j = null;
  try { j = r && r.ok ? await r.json() : null; } catch { j = null; }
  if (card !== c) return;                                      // closed, or a newer question took its place
  if (j?.options?.length) {
    c.options = j.options; c.source = j.source; c.model = j.model || ""; c.ai_error = !!j.ai_error;
  } else c.ai_error = true;                                    // keep the replies they had
  c.state = "shown";
  render();
}

function choose(o) {                                           // a suggested reply, or their own text
  const c = card;
  if (!c || !o?.say) return;
  c.state = "speaking"; c.chosen = o;
  render();
  announce("الجوال يقول: " + o.say);
  speech.say(o.say, {
    onend: () => {
      if (card !== c) return;
      c.state = "spoken";
      render();
      openQueued();
    },
  });
}

function close() {
  if (!card) return;
  if (card.state === "speaking") speech.stop();
  card = null;
  render();
  openQueued();
}

function write() {
  if (!card || card.state !== "shown") return;
  card.state = "typing";
  render();
  box.querySelector("textarea")?.focus();
}

function sendTyped() {
  const t = box.querySelector("textarea");
  const text = (t?.value || "").replace(/\s+/g, " ").trim();
  if (!text) { t?.focus(); return; }
  choose({ label: text, say: text, typed: true });              // exactly like a chosen reply
}

box.addEventListener("click", e => {
  const b = e.target.closest("[data-reply]");
  if (!b || !card) return;
  const what = b.dataset.reply;
  if (what === "close") close();
  else if (what === "choose") choose(card.options[+b.dataset.i]);
  else if (what === "more") moreOptions();
  else if (what === "write") write();
  else if (what === "suggested") { card.draft = box.querySelector("textarea")?.value || ""; card.state = "shown"; render(); }
  else if (what === "again" && card.chosen) choose(card.chosen);
});
box.addEventListener("submit", e => { e.preventDefault(); sendTyped(); });
box.addEventListener("input", e => { if (card && e.target.matches("textarea")) card.draft = e.target.value; });
box.addEventListener("keydown", e => {                         // Enter sends; Shift+Enter is a new line
  if (e.key === "Enter" && !e.shiftKey && !e.isComposing && e.target.matches("textarea")) { e.preventDefault(); sendTyped(); }
});

/* ───────── drawing it ───────── */
const icon = id => `<svg class="i" aria-hidden="true"><use href="#${id}"/></svg>`;

function render() {
  const c = card;
  box.hidden = !c;
  box.dataset.state = c ? c.state : "";
  if (!c) { box.innerHTML = ""; return; }
  const ai = c.source && c.source !== "placeholder";
  const tag = ai ? `<span class="badge green" data-reply-source="ai">ذكاء اصطناعي</span>`
    : `<span class="badge amber" data-reply-source="placeholder">ردود جاهزة · تجريبي</span>`;
  let body = "";
  if (c.state === "loading") {
    body = `<div class="reply-skeleton" aria-hidden="true"><i></i><i></i></div><p class="note">يجهّز ردودًا أخرى…</p>`;
  } else if (c.state === "shown") {
    body = (c.ai_error ? `<p class="note reply-warn" data-reply-warn>تعذّر الوصول للذكاء الاصطناعي، هذه ردود جاهزة.</p>` : "")
      + `<div class="reply-options">`
      + c.options.map((o, i) => `<button type="button" class="reply-option" data-reply="choose" data-i="${i}">`
        + `<span>${esc(o.label)}</span>${o.say && o.say !== o.label ? `<small>${esc(o.say)}</small>` : ""}</button>`).join("")
      + `<button type="button" class="reply-option write" data-reply="write">${icon("i-pen")}<span>اكتب ردك</span></button>`
      + `</div><button type="button" class="reply-link" data-reply="more">${icon("i-replay")}<span>ردود أخرى</span></button>`;
  } else if (c.state === "typing") {
    body = `<form class="reply-form" data-reply-form>
        <label class="caption-label" for="reply-text">ردك، بكلماتك</label>
        <textarea id="reply-text" dir="rtl" lang="ar" rows="3" maxlength="500" enterkeyhint="send"
          placeholder="اكتب ما تريد أن يقوله الجوال…">${esc(c.draft || "")}</textarea>
        <div class="action-pair">
          <button type="submit" class="button primary">${icon("i-speaker")}<span>قُل الرد</span></button>
          <button type="button" class="button secondary" data-reply="suggested"><span>الردود المقترحة</span></button>
        </div></form>`;
  } else {
    const speaking = c.state === "speaking";
    body = `<div class="reply-said" data-reply-said>
        <p class="caption-label">${speaking ? `${icon("i-speaker")} الجوال يقول…` : "قيل للمتحدث"}</p>
        <p class="reply-said-text" lang="ar">${esc(c.chosen.say)}</p></div>`
      + (speaking ? "" : `<button type="button" class="reply-link" data-reply="again">${icon("i-speaker")}<span>قُلها مرة أخرى</span></button>`);
  }
  box.innerHTML = `<div class="reply-head"><h2 class="caption-label">سؤال لك</h2>${tag}
      <button type="button" class="icon-button reply-close" data-reply="close" aria-label="إغلاق" title="إغلاق">${icon("i-close")}</button></div>
    <p class="reply-question" data-reply-question>${esc(c.question)}</p>${body}`;
}

// For tests and the console.
export const debug = { card: () => card, queued: () => queued, speech: speech.stats };
