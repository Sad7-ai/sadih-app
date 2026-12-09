"""The answers when no AI is connected. They are NOT AI: they only reuse the words of the conversation, or a fixed
help reply, and every answer is marked `source: placeholder` so the app can say so on screen.

  choice question   «تشرب شاي ولا قهوة؟»  -> شاي / قهوة          say «شاي، لو سمحت.»
  yes/no question   «تبغى ماء؟»            -> نعم / لا           say «نعم.» / «لا، شكرًا.»
  anything else     «وين المختبر؟»         -> أعد لو سمحت / اكتبها لي
  summary           only facts from the session: date, length, sentences heard, questions heard, replies chosen
"""
import re
from datetime import datetime, timedelta, timezone

_TASHKEEL = re.compile("[ؐ-ًؚ-ٰٟۖ-ۭ]")
_PUNCT = re.compile(r"[؟?!.,،؛;:«»\"'()\[\]…ـ]+")
SEP = {"ولا", "او", "وإلا", "والا", "ام"}           # compared after norm(): أو -> او, أم -> ام
YESNO = {"هل", "تبي", "تبين", "تبغى", "تبغي", "تبغين", "تريد", "تريدين", "اتريد", "ودك", "عندك", "عندكم", "فيه"}

HELP = [{"label": "أعد لو سمحت", "say": "ممكن تعيد لو سمحت؟"},
        {"label": "اكتبها لي", "say": "ممكن تكتبها لي؟"}]
YES_NO = [{"label": "نعم", "say": "نعم."}, {"label": "لا", "say": "لا، شكرًا."}]
HEADING = "ملخص تجريبي: الذكاء الاصطناعي غير مربوط"


def norm(w: str) -> str:
    """For matching keywords only. Labels keep the speaker's own spelling."""
    w = _PUNCT.sub("", _TASHKEEL.sub("", w))
    return w.replace("أ", "ا").replace("إ", "ا").replace("آ", "ا")


def clean(w: str) -> str:
    return _PUNCT.sub("", w).strip()


def _choices(words: list[str]) -> list[str] | None:
    keys = [norm(w) for w in words]
    seps = [i for i, k in enumerate(keys) if k in SEP and 0 < i < len(words) - 1]
    if not seps:
        return None
    parts, start = [], 0
    for i in seps:
        parts.append(words[start:i])
        start = i + 1
    parts.append(words[start:])
    parts = [[clean(w) for w in p if clean(w)] for p in parts]
    if not 2 <= len(parts) <= 3 or any(not p for p in parts):
        return []
    # «تشرب شاي ولا قهوة»: the next choice has one word, so the first choice is the last word before «ولا».
    # «عصير برتقال ولا عصير تفاح ولا ماء»: the next choice has two, so the first takes two.
    parts[0] = parts[0][-len(parts[1]):]
    out = []
    for p in parts:
        label = " ".join(p)
        if label not in out:
            out.append(label)
    return out


def question_text(text: str, is_question: bool = True) -> str:
    """How a heard question is shown and quoted everywhere: the unit's own words, with a ؟ if it lost it."""
    t = (text or "").strip()
    return t if not is_question or t.endswith(("؟", "?")) else t + "؟"


def reply_options(question: str) -> dict:
    words = (question or "").split()
    choices = _choices(words)
    if choices and not any(norm(c) == "لا" for c in choices):
        return {"options": [{"label": c, "say": f"{c}، لو سمحت."} for c in choices], "kind": "choice"}
    first = norm(words[0]) if words else ""
    if choices is not None and choices and any(norm(c) == "لا" for c in choices):
        return {"options": [dict(o) for o in YES_NO], "kind": "yesno"}       # «تبي شاي ولا لا؟»
    if choices is None and (first in YESNO or (first.startswith("و") and first[1:] in YESNO)):
        return {"options": [dict(o) for o in YES_NO], "kind": "yesno"}
    return {"options": [dict(o) for o in HELP], "kind": "help"}


# ---- the summary: facts only ----

DAYS = ["الإثنين", "الثلاثاء", "الأربعاء", "الخميس", "الجمعة", "السبت", "الأحد"]      # datetime.weekday() order
MONTHS = ["يناير", "فبراير", "مارس", "أبريل", "مايو", "يونيو", "يوليو", "أغسطس", "سبتمبر", "أكتوبر", "نوفمبر", "ديسمبر"]
FORMS = {   # one, two, 3 to 10, 11 and up
    "second": ("ثانية واحدة", "ثانيتان", "ثوانٍ", "ثانية"),
    "minute": ("دقيقة واحدة", "دقيقتان", "دقائق", "دقيقة"),
}


def count(n: int, unit: str) -> str:
    one, two, few, many = FORMS[unit]
    return one if n == 1 else two if n == 2 else f"{n} {few}" if 3 <= n <= 10 else f"{n} {many}"


def duration(seconds: float) -> str:
    s = max(0, int(round(seconds)))
    if s == 0:
        return "أقل من ثانية"
    m, s = divmod(s, 60)
    parts = ([count(m, "minute")] if m else []) + ([count(s, "second")] if s else [])
    return " و".join(parts)


def _local(ms: float, tz_offset_min: int) -> datetime:
    """The phone's own clock. getTimezoneOffset() is minutes BEHIND UTC, so Riyadh sends -180."""
    return datetime.fromtimestamp(ms / 1000, tz=timezone.utc) - timedelta(minutes=tz_offset_min)


def clock(d: datetime) -> str:
    h = d.hour % 12 or 12
    return f"{h}:{d.minute:02d} {'ص' if d.hour < 12 else 'م'}"


def summary(s: dict) -> dict:
    heard = s.get("heard") or []
    started, ended = float(s.get("started_at") or 0), float(s.get("ended_at") or 0)
    tz = int(s.get("tz_offset_min") or 0)
    d = _local(started, tz)
    lines = [f"التاريخ: {DAYS[d.weekday()]} {d.day} {MONTHS[d.month - 1]} {d.year}",
             f"البداية: {clock(d)}",
             f"المدة: {duration(max(0.0, ended - started) / 1000)}",
             f"الجمل المسموعة: {len(heard)}"]
    events = []
    for h in heard:
        if h.get("q"):
            events.append((float(h.get("t") or 0), "q", question_text(h.get("text", ""))))
    events = sorted(events)[:5]
    for r in s.get("replies") or []:
        events.append((float(r.get("t") or 0), "r", (r.get("text") or "").strip()))
    said = []
    for _, kind, text in sorted(events, key=lambda e: e[0]):
        if text:
            said.append(f"سُئلت: «{text}»" if kind == "q" else f"رددت: «{text}»")
    if not any(k == "q" for _, k, _ in events):
        said.insert(0, "لم تُسمع أسئلة.")
    return {"heading": HEADING, "summary": "\n".join(lines), "said": said}
