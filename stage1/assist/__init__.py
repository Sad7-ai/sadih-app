"""صادِح · assist: the reply options, the session summary and the server voice.
Ported from Sad7-ai/kitchen (Ziyad), stage1/assist/ at 53997d0. See README.md here.

  POST /api/next-reply      a finished sentence -> does the Deaf user need to answer it, and the 2 or 3 replies
  POST /api/reply-options   a question the other person asked -> 2 or 3 replies the Deaf user can tap
  POST /api/summary         one finished session -> what happened and what was said
  POST /api/speak           a reply sentence -> audio, only when a server voice is set

Which AI and which voice is chosen by env only (config.py), so a key and a model name turn the real thing on
with no code change. With no key, placeholder.py answers from the conversation's own words and says so.
The browser never sees a key, and nothing here stores what was said.
"""
from .config import ai_label, ai_missing, tts_label, tts_names  # noqa: F401
from .routes import make_router  # noqa: F401
