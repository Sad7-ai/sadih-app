# assist/ · reply mode on the server

**Origin:** ported from **Sad7-ai/kitchen** (Ziyad's repo), `stage1/assist/` at commit `53997d0`
(«Merge pull request #11 from Sad7-ai/sprint3-voice»). The Python files are his, unchanged apart from the
credit line in `__init__.py`. Also ported: `tools/fake_llm.py` and `tests/test_assist.py`. Kitchen's own UI
(its `web/sadih/`) was **not** copied: `/sadih` here is the HCI UI, and the reply card was rebuilt inside it
(`web/sadih/js/reply.js`, `speech.js`, `mode.js`).

## What it does

| route | what |
|---|---|
| `POST /api/next-reply` | `{sentence, context, is_question}`: does the Deaf person need to answer this sentence, and with what 2–3 replies. The AI decides in one call (limit 1.6 s). With no AI, or when it fails or is slow, the recogniser's `is_question` rule decides and `placeholder.py` writes the replies. |
| `POST /api/reply-options` | `{question, context}`: 2–3 new replies for a question (the card's «ردود أخرى»). |
| `POST /api/speak` | `{text}`: audio from the server voice. `409` with no server voice, `413` when the text is longer than the voice takes, `502` when it fails. In each case the phone's own voice (`speechSynthesis`, ar-SA) says it. |
| `POST /api/summary` | ported as is; `/sadih` does not use it (session summaries are out of scope). |

All of them need the access code when `SADIH_ACCESS_CODE` is set (`X-Sadih-Code` header or `?code=`), exactly
like the mic. None of them stores or logs what was said; the keys never leave the server, and `/config` only
names the provider, model and voice.

`/sadih` calls these **only in reply mode** («وضع الرد» on the live screen). In normal mode the page makes no
`/api/*` call at all.

## Keys

Read from `stage1/.env` (git-ignored; `server.py` loads it at start-up), with kitchen's variable names. Every
setting is listed in `config.py`; blank ones are in `../.env.example`. Restart the server after editing.

```
# Gemini, through its OpenAI-compatible endpoint
SADIH_LLM_PROVIDER=openai
SADIH_LLM_BASE_URL=https://generativelanguage.googleapis.com/v1beta/openai
SADIH_LLM_API_KEY=<Gemini key>
SADIH_LLM_MODEL=gemini-3.5-flash-lite

# Groq's Saudi voice
SADIH_TTS_PROVIDER=openai
SADIH_TTS_BASE_URL=https://api.groq.com/openai/v1
SADIH_TTS_API_KEY=<Groq key>
SADIH_TTS_MODEL=canopylabs/orpheus-arabic-saudi
SADIH_TTS_VOICE=fahad
SADIH_TTS_FORMAT=wav
SADIH_TTS_MAX_CHARS=200
```

The start-up line says what is on, never a key:
`AI: openai · gemini-3.5-flash-lite   ·   voice: openai (canopylabs/orpheus-arabic-saudi, fahad, wav, at most 200 characters)`.

## Tests

```
python tests/test_assist.py        # the routes against tools/fake_llm.py: placeholders, both AI shapes, voice, failures, the access code
python tests/reply_mode_smoke.py   # /sadih in headless Edge: the toggle, the card, a reply spoken, «اكتب ردك», ✕, normal mode = no /api calls
```
