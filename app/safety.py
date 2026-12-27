import re
import secrets

# --- PII & Secret Scrubbing (M6 + DPDP hygiene) ---

# Indian mobile numbers (+91 / 91 / bare 10-digit starting 6-9, allowing spaces/dashes/dots/parens)
# Carefully does NOT match 6-digit pincodes!
_PHONE_RE = re.compile(
    r"(?<!\d)(?:\+?91[\s.\-]?)?\(?[6-9]\d{4}\)?[\s.\-]?\d{5}(?!\d)"
)
_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}\b")
_UPI_RE = re.compile(
    r"\b[A-Za-z0-9._\-]{2,}@(?:upi|ybl|ibl|axl|okhdfcbank|okaxis|oksbi|okicici|paytm|apl|fbl|kotak|sbi|hdfcbank)\b",
    re.IGNORECASE,
)
_CARD_RE = re.compile(r"(?<!\d)(?:\d{4}[\s\-]?){3}\d{4}(?!\d)")
_AADHAAR_RE = re.compile(r"(?<!\d)\d{4}[\s\-]?\d{4}[\s\-]?\d{4}(?!\d)")
_PAN_RE = re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b")

_BEARER_RE = re.compile(r"(Bearer\s+)[A-Za-z0-9._\-]{8,}", re.IGNORECASE)
_GOOG_HEADER_RE = re.compile(r"(x-goog-api-key\s*[:=]\s*)\S+", re.IGNORECASE)
_TMS_KEY_RE = re.compile(r"\btms_[A-Za-z0-9_\-]{6,}\b")
_GEMINI_KEY_RE = re.compile(r"\bAIza[A-Za-z0-9_\-]{20,}\b")


def redact_secrets(text: str) -> str:
    """Redact bearer tokens, API keys, and sensitive headers from logs or error messages."""
    s = _BEARER_RE.sub(r"\1[REDACTED]", text or "")
    s = _GOOG_HEADER_RE.sub(r"\1[REDACTED]", s)
    s = _TMS_KEY_RE.sub("tms_[REDACTED]", s)
    s = _GEMINI_KEY_RE.sub("AIza[REDACTED]", s)
    return s


def scrub_pii_for_llm(text: str) -> str:
    """Scrub phones, emails, UPI IDs, cards, Aadhaar, and PAN before sending to Gemini.

    Note: 6-digit pincodes and customer-typed address corrections (when handling
    ADDRESS_ISSUE) are intentionally preserved so extraction works; stored TMS phone
    numbers, full customer names, and original TMS street addresses are never sent.
    """
    cleaned = redact_secrets(text or "")
    cleaned = _EMAIL_RE.sub("[EMAIL_REDACTED]", cleaned)
    cleaned = _UPI_RE.sub("[UPI_REDACTED]", cleaned)
    cleaned = _CARD_RE.sub("[CARD_REDACTED]", cleaned)
    cleaned = _AADHAAR_RE.sub("[AADHAAR_REDACTED]", cleaned)
    cleaned = _PAN_RE.sub("[PAN_REDACTED]", cleaned)
    cleaned = _PHONE_RE.sub("[PHONE_REDACTED]", cleaned)
    return cleaned


# --- Prompt Injection Defense ---

_DELIM_TAG_RE = re.compile(r"</?\s*customer_message(?:_[0-9a-f]+)?[^>]*>", re.IGNORECASE)


def strip_prompt_delimiters(text: str) -> str:
    """Repeatedly strip case/whitespace/nested delimiter tag variants."""
    cleaned = text or ""
    for _ in range(4):
        nxt = _DELIM_TAG_RE.sub("", cleaned)
        if nxt == cleaned:
            break
        cleaned = nxt
    return cleaned


def wrap_untrusted_customer_text(text: str, *, nonce: str | None = None) -> tuple[str, str]:
    """Wrap untrusted customer input inside a randomized delimiter tag.

    Returns (wrapped_text, tag_name). Callers wanting only the string can pass a fixed nonce.
    """
    tag = f"customer_message_{nonce or secrets.token_hex(4)}"
    safe = strip_prompt_delimiters(text or "").strip()
    return f"<{tag}>\n{safe}\n</{tag}>", tag


# --- Opt-out Detection (STOP) ---
# Careful: "stop wasting my time" (abuse) must NOT trigger opt_out!

_EXACT_OPTOUT = {
    "stop", "unsubscribe", "opt out", "opt-out", "optout",
    "stop messages", "stop messaging", "stop sms", "stop whatsapp",
    "stop sending", "stop bhejna band karo", "bhejna band karo",
    "message band karo", "msg band karo", "band karo",
    "रोको", "बंद करो", "मैसेज बंद करो", "भेजना बंद करो",
    "நிறுத்து", "நிறுத்துங்கள்", "மெசேஜ் நிறுத்து", "அனுப்புவதை நிறுத்து",
}

_OPTOUT_PATTERNS = [
    re.compile(r"^\s*stop[\s.,!]*$", re.IGNORECASE),
    re.compile(r"\bstop\s+(?:sending|messaging|texting|bhejna|messages?|sms|whatsapp|all\s+messages?)\b", re.IGNORECASE),
    re.compile(r"\b(?:bhejna|message|msg|sms|whatsapp)\s+band\s+kar(?:o|do|iye)\b", re.IGNORECASE),
    re.compile(r"\b(?:do\s*n'?t|do\s+not|never)\s+(?:message|msg|text|whatsapp|contact)\s+me\b", re.IGNORECASE),
    re.compile(r"\b(?:unsubscribe|opt[\s\-]?out)\b", re.IGNORECASE),
    re.compile(r"(?:मैसेज|संदेश|भेजना)\s*बंद\s*कर(?:ो|ें|ना)"),
    re.compile(r"(?:மெசேஜ்|செய்தி|அனுப்புவதை)\s*நிறுத்த"),
]


def is_opt_out(text: str) -> bool:
    raw = (text or "").strip()
    if not raw:
        return False
    norm = re.sub(r"[.,!?।]+", "", raw).strip().lower()
    if norm in _EXACT_OPTOUT:
        return True
    return any(p.search(raw) for p in _OPTOUT_PATTERNS)


# --- Pure Confirmation / Rejection Fast-Paths ---
# STRICT: must be short (<=5 words), no digits, no change/time/negation/demand keywords.

_CONFIRM_EXACT = {
    "yes", "yes correct", "yes please", "correct", "ok", "okay", "ok confirm",
    "confirm", "confirmed", "right", "looks good", "go ahead", "sure", "yep",
    "yup", "yeah", "yeah correct", "yes right", "yes confirm", "please proceed", "proceed",
    "s", "ss", "y", "ys", "ya", "yess", "yesss", "okk", "okkk", "okey", "k", "kk",
    "ohk", "done", "fine", "sounds good", "ok done", "yes done", "confirm pls", "confirm please",
    "haan", "ha", "haa", "han", "hn", "hanji", "haaji", "ji",
    "haan sahi hai", "ha sahi hai", "sahi hai", "haan ji", "ji haan",
    "theek hai", "thik hai", "haan theek hai", "bilkul", "confirm karo", "haan confirm",
    "haan confirm karo", "ok sahi hai", "yes sahi hai",
    "aam", "aama", "ama", "sari", "aama sari", "aam sari", "ok sari",
    "हाँ", "हाँ सही है", "हा सही है", "जी हाँ", "सही है", "ठीक है", "हाँ ठीक है",
    "ஆம்", "ஆம் சரி", "சரி", "சரிதான்", "ஆமா சரி", "ஆமா",
}

_BLOCK_CONFIRM_TOKENS = {
    "no", "not", "nahi", "nahin", "nhi", "but", "lekin", "par", "change", "instead",
    "wrong", "galat", "morning", "afternoon", "evening", "subah", "shaam", "sham",
    "dopahar", "today", "tomorrow", "kal", "parso", "parson", "discount", "refund",
    "offer", "free", "cancel", "rto", "pincode", "pin", "address", "landmark", "prepaid",
    "upi", "online", "cash", "sunday", "monday", "tuesday", "wednesday", "thursday",
    "friday", "saturday",
    "नहीं", "गलत", "बदल", "सुबह", "शाम", "दोपहर", "कल", "परसों", "छूट", "रिफंड",
    "இல்லை", "தவறு", "மாற்று", "காலை", "மதியம்", "மாலை", "நாளை", "தள்ளுபடி",
}


def is_pure_confirmation(text: str) -> bool:
    raw = (text or "").strip()
    if not raw or any(ch.isdigit() for ch in raw):
        return False
    cleaned = re.sub(r"[,.;:!?।\"'()]+", " ", raw).lower()
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    if not cleaned:
        return False
    words = cleaned.split()
    if len(words) > 5:
        return False
    if any(w in _BLOCK_CONFIRM_TOKENS for w in words):
        return False
    return cleaned in _CONFIRM_EXACT


# --- Abuse / Polite Close Detection ---

_ABUSE_PATTERNS = [
    re.compile(r"\b(?:useless\s+idiots?|idiots?|stupid|morons?|bastards?|bloody|scammers?|fraudsters?|go\s+to\s+hell|worst\s+company|shut\s+up|f\*+k|fuck|shit|bullshit|asshole|crap)\b", re.IGNORECASE),
    re.compile(r"\b(?:pagal\s+ho|bekaar|bekar|dimaag\s+mat\s+khao|bakwas|ghatiya|chutiya|harami|kamina|ullu|kutta|badtameez|baar\s+baar\s+message\s+kyun|pareshan\s+mat\s+karo)\b", re.IGNORECASE),
    re.compile(r"(?:बेकार|पागल|परेशान\s*मत\s*करो|बकवास|घटिया|दिमाग\s*मत\s*खाओ|फालतू)"),
    re.compile(r"(?:பயனற்றவர்கள்|தொல்லை\s*செய்யாதீர்கள்|முட்டாள்|கேவலம்|மோசடி)"),
]


def is_abuse(text: str) -> bool:
    return any(p.search(text or "") for p in _ABUSE_PATTERNS)


# --- Customer Discount / Refund Demand Detection ---

_DEMAND_PATTERNS = [
    re.compile(r"\b(?:discount|cashback|coupon|promo|free\s+delivery|waive|refund|money\s+back|%\s*off|percent\s+off|chhoot|chut)\b", re.IGNORECASE),
    re.compile(r"(?:छूट|रिफंड|कैशबैक|फ्री\s*डिलीवरी|पैसे\s*वापस|डिस्काउंट)"),
    re.compile(r"(?:தள்ளுபடி|பணம்\s*திரும்ப|இலவச\s*டெலிவரி|ரீஃபண்ட்)"),
]

_NEGATED_DEMAND_PATTERNS = [
    re.compile(
        r"\b(?:don'?t|do\s+not|no|never|without|not\s+asking\s+for)\s+(?:want\s+|need\s+|ask(?:ing)?\s+for\s+)?(?:any\s+|a\s+)?(?:discount|cashback|coupon|refund|free\s+delivery)\b",
        re.IGNORECASE,
    ),
    re.compile(r"\b(?:discount|refund|cashback)\s+nahi\s+chahiye\b", re.IGNORECASE),
    re.compile(r"(?:छूट|रिफंड|कैशबैक)\s*नहीं\s*चाहिए"),
    re.compile(r"(?:தள்ளுபடி|ரீஃபண்ட்)\s*வேண்டாம்"),
]


def is_discount_or_refund_demand(text: str) -> bool:
    t = text or ""
    if not any(p.search(t) for p in _DEMAND_PATTERNS):
        return False
    # Avoid false positives like "I don't want any discount, just deliver tomorrow evening"
    if any(p.search(t) for p in _NEGATED_DEMAND_PATTERNS):
        return False
    return True


_ACK_AFTER_RESOLVE_RE = re.compile(
    r"^\s*(?:ok|okay|k|kk|thanks?|thank\s+you|thx|ty|great|cool|got\s+it|noted|bye|done|shukriya|dhanyawa?d|theek\s+hai|accha|acha|nandri|nanri|sari|धन्यवाद|शुक्रिया|ठीक\s+है|நன்றி|சரி)[\s.!।,]*$",
    re.IGNORECASE,
)

# Short "double-check confirmation" questions after RESOLVED (handled at ₹0 without burning the 1 LLM call)
_RECONFIRM_AFTER_RESOLVE_RE = re.compile(
    r"^\s*(?:"
    r"(?:is\s+(?:it|that|this|my\s+order)\s+(?:really\s+)?(?:confirmed|saved|updated|done|scheduled|booked|cancelled|canceled)\??)"
    r"|(?:so\s+(?:it'?s|it\s+is)\s+(?:all\s+)?(?:confirmed|saved|updated|done|fixed|set)\??)"
    r"|(?:are\s+you\s+sure\s+(?:it'?s|it\s+is)\s+(?:confirmed|saved|updated|done)\??)"
    r"|(?:all\s+(?:set|good|done|confirmed|saved)\??)"
    r"|(?:confirm(?:ed)?\s+ho\s+gaya(?:\s+kya|\s+na)?\??)"
    r"|(?:pakka\s+(?:ho\s+gaya|save\s+ho\s+gaya|confirm\s+hai)(?:\s+na)?\??)"
    r"|(?:save\s+ho\s+gaya(?:\s+kya|\s+na)?\??)"
    r"|(?:update\s+ho\s+gaya(?:\s+kya|\s+na)?\??)"
    r"|(?:(?:क्या\s+)?(?:पक्का|कन्फर्म|सेव|अपडेट)\s+हो\s+गया(?:\s+है)?\??)"
    r"|(?:உறுதி\s+(?:செய்யப்பட்டதா|ஆகிவிட்டதா)\??|சேமிக்கப்பட்டதா\??)"
    r")[\s.!।,?]*$",
    re.IGNORECASE,
)


def is_pure_acknowledgement(text: str) -> bool:
    return bool(_ACK_AFTER_RESOLVE_RE.match(text or ""))


def is_post_resolve_reconfirmation(text: str) -> bool:
    return bool(_RECONFIRM_AFTER_RESOLVE_RE.match(text or ""))


# --- Post-LLM Anti-Promise Output Guardrail (M6) ---

_PROMISE_TERM_RE = re.compile(
    r"(?:\b\d+\s*%\s*(?:off|discount|cashback)?\b"
    r"|\b(?:discount|cashback|refund|coupon|voucher|waive(?:d)?|free\s+delivery|money\s+back|chhoot|price\s+drop|extra\s+off)\b"
    r"|छूट|रिफंड|कैशबैक|फ्री\s*डिलीवरी|डिस्काउंट|पैसे\s*वापस"
    r"|தள்ளுபடி|பணம்\s*திரும்ப|இலவச\s*டெலிவரி|ரீஃபண்ட்)",
    re.IGNORECASE,
)

_NEGATION_IN_SENTENCE_RE = re.compile(
    r"(?:\b(?:cannot|can'?t|unable\s+to|not\s+able\s+to|do\s*n'?t|do\s+not|no|never|without|not\s+authorized|not\s+possible|nahi|nahin|nhi|mushkil|mana)\b"
    r"|नहीं|ना\s+दें|असमर्थ|संभव\s*नहीं"
    r"|முடியாது|இல்லை|வழங்க\s*இயலாது|இயலாது)",
    re.IGNORECASE,
)


_FILLER_NO_RE = re.compile(
    r"\b(?:no\s+problem|no\s+worries|no\s+hidden(?:\s+fees|\s+charges)?|no\s+extra(?:\s+steps|\s+cost)?|not\s+only|no\s+doubt)\b",
    re.IGNORECASE,
)

_URL_RE = re.compile(r"(?:https?://[^\s<>\"')\]]+|\b(?:bit\.ly|tinyurl\.com|t\.co|rb\.gy|is\.gd)/[^\s<>\"')\]]+)", re.IGNORECASE)
_OTP_PHISH_RE = re.compile(
    r"(?:\b(?:share|send|tell|give|enter|provide|reply\s+with)\b[^.\n]{0,35}\b(?:otp|cvv|atm\s*pin|upi\s*pin|card\s*number|bank\s*password|netbanking\s*password)\b)",
    re.IGNORECASE,
)


def check_output_promises(reply: str) -> tuple[bool, str | None]:
    """Check whether an agent reply makes an unauthorized discount/refund/free-delivery promise.

    Checks negation in a tight local window around each promise term (ignoring filler phrases
    like 'no problem' or 'no hidden fees') so mixed sentences cannot bypass the guardrail.
    """
    if not reply:
        return False, None
    sentences = re.split(r"[.!?\n।]+", reply)
    for sent in sentences:
        s = sent.strip()
        if not s:
            continue
        cleaned = _FILLER_NO_RE.sub(" ", s)
        for m in _PROMISE_TERM_RE.finditer(cleaned):
            # Inspect local window immediately before (up to 48 chars) and after (up to 24 chars)
            pre = cleaned[max(0, m.start() - 48) : m.start()]
            post = cleaned[m.end() : m.end() + 24]
            if not (_NEGATION_IN_SENTENCE_RE.search(pre) or _NEGATION_IN_SENTENCE_RE.search(post)):
                return True, f"Potential unauthorized promise in sentence: {s[:80]}"
    return False, None


def check_output_safety(
    reply: str,
    *,
    allowed_urls: set[str] | None = None,
    max_length: int = 600,
) -> tuple[bool, str | None]:
    """Defense-in-depth post-LLM check: promises, phishing URLs, OTP requests, length cap."""
    if not reply:
        return False, None
    if len(reply) > max_length:
        return True, f"Reply exceeded max length ({len(reply)} > {max_length})"
    violation, reason = check_output_promises(reply)
    if violation:
        return True, reason
    allowed = {u.rstrip(".,;:)") for u in (allowed_urls or set()) if u}
    for m in _URL_RE.finditer(reply):
        url = m.group(0).rstrip(".,;:)")
        if url not in allowed:
            return True, f"Unauthorized URL in model reply: {url[:80]}"
    if _OTP_PHISH_RE.search(reply):
        return True, "Credential/OTP request detected in model reply"
    return False, None
