# صادح mobile UI · `/sadih`

The HCI course prototype (Arabic, RTL, dark, mobile-first), ported to plain HTML/CSS/ES modules and wired to the
real stage-1 pipeline. Same screens and look as the prototype; the fake mic and the single prerecorded clip are
replaced by live speech recognition and the avatar. Accounts are still simulated (demo only).

```
phone mic ──PCM16 16 kHz──▶ /ws/audio (server.py) ──▶ Munsit STT ──▶ tracker + clause segmenter ──▶ units
                                   │                                                                │
                                   │◀── interim / unit ─────────────────────────────────────────────┘
                                   │◀── motion (soke133, 24 fps) ◀── model service (RunPod GPU, serve/)
                                   ▼
  /static/client.js  SadihClient ──▶ js/translation.js ──▶ status badge · live captions · stopped screen
  /static/avatar.js  SadihAvatar ◀── onMotion ────────────▶ three.js SMPL-X avatar (+ Replay, PiP)
```

## Files

| file | what it does |
|---|---|
| `index.html` | Every screen as a `<section data-screen>`, the drawer, the dialogs, the icon sprite. |
| `css/app.css` | The prototype's styles unchanged, plus a short "Live pipeline" block at the end. |
| `js/main.js` | Boot: `GET /config`, the access-code gate, click → action routing, service worker. |
| `js/router.js` | One screen at a time, with real browser history: on-screen back arrows = system Back. |
| `js/translation.js` | Ready → permission → live → stopped, on `SadihClient` + `SadihAvatar`. |
| `js/mode.js` | «الوضع العادي» ↔ «وضع الرد», the switch on the live screen (`localStorage` `sadih.mode`, default normal). |
| `js/reply.js` | Reply mode: each finished sentence → `/api/next-reply` → the reply card (suggested replies, «اكتب ردك», «ردود أخرى», ✕). |
| `js/speech.js` | Says the chosen reply: `/api/speak` (server voice) or the phone's own `speechSynthesis` (ar-SA); mutes the mic meanwhile. |
| `js/settings.js` | Accessibility settings, saved in `localStorage`; Save returns to the live session. |
| `js/account.js` | Simulated sign-in / sign-up / guest / profile / sign-out (`sessionStorage`, no backend). |
| `js/ui.js` | Shared helpers: action registry, toast, screen-reader announcements, "discard changes?". |
| `manifest.webmanifest` | Its own install manifest (scope `/sadih`), served at `/sadih/manifest.webmanifest`. |
| `assets/` | The original logo, the Cairo font, the neutral avatar still, the original recorded clip. |

`/app` (the original demo) and `/sadih` are independent front ends: they share only the server and the
`client.js` / `avatar.js` / `worklet.js` / three.js modules, which are used as they are, not copied.
(`avatar.js` gained `setSpeed()`, default 1, so `/app` plays exactly as before; the one client tweak this UI needs
is a subclass in `js/translation.js`.)

## How each screen maps to the pipeline

| screen / control | pipeline |
|---|---|
| Ready → **بدء الترجمة** | Our explanation screen, then `client.start()` → the browser's real mic prompt. Skipped when the mic is already granted. |
| Mic denied | `start()` failed with the mic error from `client.js`. Retry → `start()`; Return → Ready. |
| Status badge | `client.state`: `connecting` «جارٍ الاتصال…», `live` «يستمع…», `finishing` «يُنهي…», `idle` → Stopped screen. |
| Live caption | `onInterim(buffer, pending)` is the live line (pending words dimmer); `onUnit(u)` commits `u.text`. Auto-scrolls unless the user scrolled up. |
| Avatar | `/config` `avatar: true` → `SadihAvatar` loads `/avatar.glb`, `onMotion` → `avatar.enqueue(m)`, «متأخر N ث» when it falls ≥ 2 s behind. Otherwise the neutral still and «الترجمة بالإشارة غير متاحة الآن — النص فقط»; captions keep working. |
| Replay | Re-enqueues the last motion message. Hidden until a clip has arrived. |
| النافذة العائمة (PiP) | `avatar.canvas.captureStream()` → hidden `<video>` → `requestPictureInPicture()`. Hidden where unsupported. |
| Stop / Resume | `client.stop()`; Stopped shows the last unit (`client.transcript`); Resume → `start()`. |
| Settings | Avatar size → CSS `--avatar-scale` (the canvas follows via `ResizeObserver`); text size / captions → caption area; speed 0.5× / 1× / 1.5× → `avatar.setSpeed()`. |
| Errors | `bad_code` → access-code gate; `busy`, `time_cap`, `no_key`, Munsit, network → an Arabic message with Retry. |

## Reply mode («وضع الرد»)

Ported from Sad7-ai/kitchen (Ziyad). The server side is `../../assist/` (see its README for the routes and the
keys); the card was rebuilt here in this UI's design. Kitchen's own UI was not copied.

| | |
|---|---|
| Normal (default) | Captions + signing, exactly as before. **Zero `/api` calls.** |
| Reply | Each finished sentence (units up to `sentence_final`) → `POST /api/next-reply`. Gemini decides whether the Deaf person is being asked something and writes 2–3 first-person replies. With no key, or when the AI fails or takes over 1.6 s, the recogniser's `is_question` rule decides and the placeholder writes the replies (marked «ردود جاهزة · تجريبي»). Server unreachable: the rule, with «أعد لو سمحت» / «اكتبها لي». |
| The card | Under the avatar: the question on top, the replies as big buttons, «اكتب ردك» (Arabic RTL text field; the typed text is treated exactly like a chosen reply), «ردود أخرى» (`/api/reply-options`), ✕. |
| A reply chosen | Shown large for the speaker; said by the server voice (`/api/speak`, e.g. Groq's Saudi voice), else the phone's own voice (ar-SA): no server voice, a failure, or a text longer than `tts_max_chars`. «قُلها مرة أخرى» repeats it. |
| The mic | Muted while the phone speaks (silence is sent, so the socket and Munsit's clock keep running), back 0.4 s after. A hook in `translation.js`'s client subclass; `client.js` is unchanged. |
| Never | The card never stops the session, the captions or the avatar. A question that arrives while typing or speaking waits its turn. |

## Run it

```
cd stage1
SADIH_MODEL_URL=mock python server.py --mock      # no keys, no GPU: scripted captions
python server.py                                  # real: MUNSIT_API_KEY + SADIH_MODEL_URL/SECRET in .env
```

Open `http://localhost:8000/sadih` (phone-sized window). Tests: `python tests/sadih_ui_smoke.py`,
`python tests/reply_mode_smoke.py` (reply mode, against `tools/fake_llm.py`), `python tests/test_assist.py`.

The browser smoke tests and `e2e_server.py` use the server's access code when `stage1/.env` sets
`SADIH_ACCESS_CODE`, and some of them then fail on their own requests. Run them with it blanked:
`SADIH_ACCESS_CODE= python tests/demo_smoke.py` (PowerShell: `$env:SADIH_ACCESS_CODE=' '; python tests/demo_smoke.py`: one space, because an empty
value removes the variable there and `.env` would fill it again; the server strips the space).
