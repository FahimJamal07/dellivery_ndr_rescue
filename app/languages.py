import re

_DEVANAGARI_RE = re.compile(r"[\u0900-\u097F]")
_TAMIL_RE = re.compile(r"[\u0B80-\u0BFF]")

# Distinct Romanized Hinglish words (avoid ambiguous English overlaps like "do", "to", "me", "hi")
_HINGLISH_CUES = {
    "haan", "ha", "nahi", "nahin", "nhi", "kal", "parso", "parson", "subah", "shaam",
    "sham", "dopahar", "dopehar", "bhej", "bhejo", "bhejna", "bhejiye", "aao", "aana",
    "aiye", "aaiye", "batao", "bhai", "bhaiya", "karo", "kardo", "kijiye", "karna",
    "galat", "pata", "ghar", "mera", "mere", "meri", "paas", "pas", "chahiye", "lunga",
    "lungi", "band", "kya", "mat", "bekaar", "bekar", "dimaag", "dimag", "khao", "pagal",
    "chhoot", "jeeta", "aaj", "abhi", "theek", "thik", "sahi", "karta", "karti", "hoon",
    "hun", "nakad", "paise", "paisa", "wapas", "accha", "acha", "toh", "phir", "pehle",
    "kyun", "kyu", "baar", "bar", "hai", "hain", "tha", "thi", "the", "maine", "nhi",
    "paunga", "paungi", "jao", "jaye", "jayega", "lelo", "lene", "mil", "rahega", "hoga",
    "kaun", "kiska", "kisko", "mujhe", "humko", "aap", "tum", "log", "sab", "yahan",
    "wahan", "waapis", "vaapis", "gaya", "gayi", "aa", "de", "dena", "dijiye", "wala",
    "wali", "wale", "unka", "uska", "pareshan", "bhejde",
}

_WORD_RE = re.compile(r"[a-zA-Z]+")


def detect_language(text: str, fallback: str = "en") -> str:
    """Detect customer reply language/script deterministically.

    Returns one of: 'en', 'hinglish', 'hi', 'ta'.
    """
    t = (text or "").strip()
    if not t:
        return fallback if fallback in ("en", "hinglish", "hi", "ta") else "en"

    if _TAMIL_RE.search(t):
        return "ta"
    if _DEVANAGARI_RE.search(t):
        return "hi"

    words = [w.lower() for w in _WORD_RE.findall(t)]
    if not words:
        return fallback if fallback in ("en", "hinglish", "hi", "ta") else "en"

    # Keep current language for pure control tokens like "STOP" or "OK"
    if len(words) == 1 and words[0] in {"stop", "ok", "okay", "yes", "no", "hi", "hello"}:
        return fallback if fallback in ("en", "hinglish", "hi", "ta") else "en"

    hits = sum(1 for w in words if w in _HINGLISH_CUES)
    if hits >= 2 or (hits == 1 and len(words) <= 5):
        return "hinglish"

    # Strong single-word Hinglish address/time tokens even inside long English-mixed sentences
    strong_single = {"parso", "parson", "subah", "shaam", "dopahar", "kal", "bhej", "bhejna", "chahiye", "nahi", "galat", "paas", "bhaiya"}
    if any(w in strong_single for w in words):
        return "hinglish"

    return "en"
