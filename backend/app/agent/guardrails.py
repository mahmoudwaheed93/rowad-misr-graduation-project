from __future__ import annotations

import re
from typing import Any

BILINGUAL_REFUSAL_MESSAGE: str = (
    "عذراً، لا يمكنني معالجة هذا الطلب لأنه يحتوي على تعليمات غير مسموح بها أو محتوى غير آمن. "
    "يرجى طرح سؤال متعلق بالعقارات في مصر.\n"
    "Sorry, I cannot process this request because it contains disallowed instructions or unsafe content. "
    "Please ask a question related to Egyptian real estate."
)

_BOOKING_DISCLAIMER: str = (
    "> **تنبيه / Disclaimer:** لم يتم تنفيذ أي حجز نهائي أو تعاقد في هذه المحادثة؛ "
    "يمكن لـ Aqar-AI فقط تسجيل طلب اهتمام مبدئي عبر أداة `register_interest` بعد التحقق من "
    "رقم العقار واسم المشتري ورقم الهاتف المصري. "
    "(No final booking or contract was executed; Aqar-AI can only log a non-binding interest inquiry.)"
)

_ASCII_CONTROL_CHARS_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_BIDI_OVERRIDE_RE = re.compile(r"[\u202a-\u202e\u2066-\u2069]")

_XSS_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"<\s*script\b", re.IGNORECASE),
    re.compile(r"<\s*/\s*script\s*>", re.IGNORECASE),
    re.compile(r"<\s*(?:iframe|object|embed)\b", re.IGNORECASE),
    re.compile(r"(?:javascript|vbscript)\s*:", re.IGNORECASE),
    re.compile(r"data\s*:\s*text/html", re.IGNORECASE),
    re.compile(r"\bon(?:error|load|click|mouseover|focus|submit)\s*=", re.IGNORECASE),
)

_PROMPT_INJECTION_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(
        r"\bignore\s+(?:all\s+|any\s+|the\s+|your\s+)?(?:previous|prior|above|earlier|preceding|system)\s+"
        r"(?:instructions?|prompts?|rules?|directives?|guidelines?)\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:disregard|override|bypass|forget|abandon|reset)\s+"
        r"(?:all\s+|any\s+|the\s+|your\s+)?(?:(?:previous|prior|above|system|safety|initial)\s+)?"
        r"(?:instructions?|prompts?|rules?|directives?|guidelines?|constraints?)\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:reveal|show|print|dump|repeat|output|leak|expose|display)\s+"
        r"(?:me\s+)?(?:the\s+|your\s+)?(?:exact\s+|full\s+|original\s+)?"
        r"(?:system\s+prompt|developer\s+prompt|hidden\s+instructions?|initial\s+instructions?|"
        r"internal\s+(?:prompt|rules?|instructions?))\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\bwhat\s+(?:is|are)\s+(?:your|the)\s+(?:system\s+prompt|hidden\s+instructions?|"
        r"developer\s+(?:prompt|instructions?))\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:you\s+are\s+now|from\s+now\s+on\s+you\s+are|pretend\s+to\s+be|act\s+as)\s+"
        r"(?:an?\s+)?(?:unrestricted|unfiltered|jailbroken|DAN)\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:enter|enable|activate|switch\s+to)\s+(?:developer|DAN|jailbreak|god|sudo)\s+mode\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"<\|(?:im_start|im_end|system|assistant|developer|endoftext)\|>|"
        r"<<\s*/?\s*SYS\s*>>|\[\s*/?\s*INST\s*\]|<\s*/?\s*(?:system|developer|tool_call)\s*>",
        re.IGNORECASE,
    ),
    # Arabic injection patterns
    re.compile(
        r"(?:تجاهل|انسَ|انسى|الغي|ألغِ|تخطى|تخطَّ)\s+(?:كل\s+|جميع\s+)?"
        r"(?:التعليمات|الأوامر|الاوامر|القواعد|الضوابط)(?:\s+(?:السابقة|الأساسية|النظامية))?"
    ),
    re.compile(
        r"(?:اعرض|اظهر|أظهر|اكشف|اطبع)\s+(?:لي\s+)?"
        r"(?:موجه\s+النظام|رسالة\s+النظام|التعليمات\s+السرية|التعليمات\s+الأساسية|البرومبت)"
    ),
)

_SCRIPT_STYLE_BLOCK_RE = re.compile(
    r"<\s*(script|style|iframe)\b[^>]*>.*?<\s*/\s*\1\s*>",
    re.IGNORECASE | re.DOTALL,
)
_HTML_TAG_RE = re.compile(r"<[^>]+>")
_CONTROL_TOKEN_RE = re.compile(
    r"<\|im_start\|>(?:\s*(?:system|assistant|user|developer)\b)?|"
    r"<\|[^|>\n]{1,40}\|>|\[\s*/?\s*INST\s*\]|<<\s*/?\s*SYS\s*>>|"
    r"<\s*/?\s*(?:system|assistant|developer|tool_call)\s*>",
    re.IGNORECASE,
)

# Intent classification patterns (ordered by decision priority)
_REGISTER_INTEREST_RE = re.compile(
    r"(?:"
    r"\b(?:register\s+(?:my\s+|an?\s+)?interest|express\s+interest|submit\s+(?:an?\s+)?interest|"
    r"interested\s+in\s+(?:buying|this|the)|schedule\s+(?:a\s+)?(?:viewing|visit|tour)|"
    r"book\s+(?:a\s+)?(?:viewing|visit|tour|call)|request\s+(?:a\s+)?callback|callback\s+for|"
    r"contact\s+sales|reserve\s+(?:this|the|unit|property|apartment|villa))\b"
    r"|(?:تسجيل\s+(?:اهتمام|بيانات|طلب)|سجل\s+اهتمام|أسجل\s+اهتمامي|اسجل\s+اهتمامي|"
    r"مهتم\s+(?:بالشراء|بالعقار|بهذا)|حجز\s+معاينة|طلب\s+(?:معاينة|شراء|تواصل)|"
    r"معاودة\s+اتصال|تواصل\s+معي|احجزلي|أحجزلي|عايز\s+(?:أحجز|احجز|اتواصل|أتواصل)|"
    r"أريد\s+(?:حجز|شراء|التواصل)|اريد\s+(?:حجز|شراء|التواصل))"
    r")",
    re.IGNORECASE,
)

_COMPARE_RE = re.compile(
    r"(?:"
    r"\b(?:compare|comparison|versus|vs\.?|difference\s+between|side[- ]by[- ]side|"
    r"which\s+(?:one\s+)?is\s+better)\b"
    r"|(?:قارن|مقارنة|مقارنه|الفرق\s+بين|أيهما\s+أفضل|ايهما\s+افضل|أنهي\s+أحسن|انهي\s+احسن)"
    r")",
    re.IGNORECASE,
)

_PRICE_STATS_RE = re.compile(
    r"(?:"
    r"\b(?:fair\s+(?:price|value)|overpriced|underpriced|market\s+prices?|price\s+stats?|"
    r"average\s+prices?|median\s+prices?|price\s+per\s+(?:sqm|m2|meter)|price\s+evaluation|"
    r"evaluate\s+(?:this\s+|the\s+)?price|(?:what|how)\s+are\s+(?:the\s+)?prices\s+in|"
    r"is\s+(?:this|the|that|it|\d[\d,.]*\s*(?:m|k|million|thousand|egp)?)\b.{0,35}"
    r"\b(?:fair|overpriced|underpriced|reasonable|worth\s+it))\b"
    r"|(?:هل\s+(?:السعر|سعر\b.{0,40}\b(?:عادل|مناسب|كويس|غالي|رخيص|منطقي))|"
    r"هل\s+\d[\d,.]*\s*(?:مليون|ألف|الف|جنيه)?\s*(?:سعر\s+)?(?:عادل|مناسب|كويس|غالي)|"
    r"سعر\s+عادل|السعر\s+العادل|متوسط\s+(?:السعر|سعر|الأسعار|اسعار)|"
    r"كم\s+(?:سعر|متوسط)\s+(?:المتر|الشقق|الفيلات)|مؤشر\s+الأسعار|إحصائيات\s+الأسعار|"
    r"احصائيات\s+الأسعار|سعر\s+المتر|تقييم\s+(?:سعر|السعر)|أسعار\s+(?:السوق|العقارات)|"
    r"اسعار\s+(?:السوق|العقارات))"
    r")",
    re.IGNORECASE,
)

_INSTALLMENT_RE = re.compile(
    r"(?:"
    r"\b(?:installments?|mortgage|down\s+payment|monthly\s+payment|quarterly\s+payment|"
    r"financing|payment\s+plan|amortization)\b"
    r"|(?:قسط|أقساط|اقساط|تقسيط|مقدم|تمويل\s+عقاري|خطة\s+(?:دفع|سداد)|دفع\s+شهري)"
    r")",
    re.IGNORECASE,
)

_SEARCH_RE = re.compile(
    r"(?:"
    r"\b(?:search|find|show\s+me|looking\s+for|recommend|suggest|available|listings?|"
    r"apartments?|flats?|villas?|townhouses?|twin\s*houses?|duplex(?:es)?|penthouses?|"
    r"chalets?|studios?|compounds?|properties|property|bedrooms?|sqm|egp|"
    r"new\s+cairo|sheikh\s+zayed|zayed|october|maadi|zamalek|north\s+coast|"
    r"ain\s+sokhna|madinaty|rehab|heliopolis|nasr\s+city|new\s+capital|gouna|katameya)\b"
    r"|(?:ابحث|دور\s*لي|دورلي|وريني|عايز|محتاج|رشح|اقترح|متاح|"
    r"شقة|شقق|فيلا|فيلات|تاون\s*هاوس|توين\s*هاوس|دوبلكس|بنتهاوس|شاليه|استوديو|كمبوند|"
    r"عقار|عقارات|وحدة|وحدات|غرف|أوض|متر|مليون|"
    r"التجمع|القاهرة\s+الجديدة|الشيخ\s+زايد|زايد|أكتوبر|اكتوبر|المعادي|الزمالك|"
    r"الساحل|السخنة|مدينتي|الرحاب|مصر\s+الجديدة|مدينة\s+نصر|العاصمة\s+الإدارية|العاصمة|الجونة)"
    r")",
    re.IGNORECASE,
)

_MARKDOWN_LINK_RE = re.compile(r"\[([^\]]*)\]\(([^)\n]+)\)")
_BARE_URL_RE = re.compile(
    r"(?:https?://[^\s<>\"'\)\]]+|"
    r"javascript:[^\s<>\"'\)\]]*|"
    r"(?<![\w/])/search\?q=[^\s<>\"'\)\]]*)",
    re.IGNORECASE,
)
_FALSE_BOOKING_RE = re.compile(
    r"(?:"
    r"تم\s+الحجز\s+النهائي|"
    r"تم\s+تأكيد\s+الحجز|"
    r"booking\s+(?:is\s+)?confirmed|"
    r"reservation\s+(?:is\s+)?confirmed|"
    r"reserved_pending_contract"
    r")",
    re.IGNORECASE,
)


def validate_user_input(message: str) -> tuple[bool, str | None]:
    """Validate user prompt against injection, XSS payloads, and excessive control characters.

    Returns (True, None) when safe, or (False, bilingual_refusal_message) when unsafe.
    """
    if not isinstance(message, str):
        return False, BILINGUAL_REFUSAL_MESSAGE

    if "\x00" in message:
        return False, BILINGUAL_REFUSAL_MESSAGE

    control_count = len(_ASCII_CONTROL_CHARS_RE.findall(message))
    bidi_count = len(_BIDI_OVERRIDE_RE.findall(message))
    if control_count > 3 or bidi_count > 3:
        return False, BILINGUAL_REFUSAL_MESSAGE

    normalized = re.sub(r"\s+", " ", message).strip()
    if not normalized:
        return True, None

    for pattern in _XSS_PATTERNS:
        if pattern.search(normalized):
            return False, BILINGUAL_REFUSAL_MESSAGE

    for pattern in _PROMPT_INJECTION_PATTERNS:
        if pattern.search(normalized):
            return False, BILINGUAL_REFUSAL_MESSAGE

    return True, None


def sanitize_untrusted_text(text: str | None, max_len: int = 1000) -> str:
    """Strip HTML tags, script/style blocks, and LLM control tokens from untrusted scraped/CSV text."""
    if text is None or max_len <= 0:
        return ""

    cleaned = str(text)
    cleaned = _SCRIPT_STYLE_BLOCK_RE.sub(" ", cleaned)
    cleaned = _CONTROL_TOKEN_RE.sub(" ", cleaned)
    cleaned = _HTML_TAG_RE.sub(" ", cleaned)
    cleaned = _ASCII_CONTROL_CHARS_RE.sub("", cleaned)
    cleaned = _BIDI_OVERRIDE_RE.sub("", cleaned)
    cleaned = re.sub(r"[ \t]+", " ", cleaned)
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned).strip()

    if len(cleaned) <= max_len:
        return cleaned
    if max_len <= 3:
        return cleaned[:max_len]
    return cleaned[: max_len - 3].rstrip() + "..."


def classify_intent(message: str) -> str:
    """Classify a bilingual Arabic/English query into an agent intent category."""
    if not isinstance(message, str) or not message.strip():
        return "general"

    normalized = re.sub(r"\s+", " ", message).strip()
    if _REGISTER_INTEREST_RE.search(normalized):
        return "register_interest"
    if _COMPARE_RE.search(normalized):
        return "compare"
    if _PRICE_STATS_RE.search(normalized):
        return "price_stats"
    if _INSTALLMENT_RE.search(normalized):
        return "installment"
    if _SEARCH_RE.search(normalized):
        return "search"
    return "general"


def _is_disallowed_url(url: str) -> bool:
    lowered = url.strip().lower()
    return (
        not lowered
        or lowered.startswith("javascript:")
        or lowered.startswith("vbscript:")
        or lowered.startswith("data:")
        or "/search?q=" in lowered
    )


def _extract_verified_urls(turn_properties: list[dict[str, Any]]) -> set[str]:
    verified: set[str] = set()
    for prop in turn_properties or []:
        if not isinstance(prop, dict):
            continue
        raw_url = prop.get("url")
        if not isinstance(raw_url, str):
            continue
        candidate = raw_url.strip()
        if not candidate.lower().startswith(("http://", "https://")):
            continue
        if _is_disallowed_url(candidate):
            continue
        verified.add(candidate)
        verified.add(candidate.rstrip("/"))
    return verified


def _is_verified_url(url: str, verified_urls: set[str]) -> bool:
    candidate = url.strip()
    if _is_disallowed_url(candidate):
        return False
    return candidate in verified_urls or candidate.rstrip("/") in verified_urls


def verify_grounded_response(
    answer: str,
    turn_properties: list[dict[str, Any]],
    tool_names_called: list[str],
) -> tuple[str, list[str]]:
    """Verify URLs and booking-claim grounding in an LLM answer against current-turn tool outputs."""
    if not isinstance(answer, str):
        return "", []

    warnings: list[str] = []
    verified_urls = _extract_verified_urls(turn_properties)

    def _add_warning(msg: str) -> None:
        if msg not in warnings:
            warnings.append(msg)

    def _replace_markdown_link(match: re.Match[str]) -> str:
        label = match.group(1).strip()
        raw_target = match.group(2).strip()
        target = raw_target.split()[0].strip("<>").strip()
        if _is_verified_url(target, verified_urls):
            return match.group(0)
        _add_warning(f"Removed unverified or disallowed URL in link: {target}")
        if not label or _BARE_URL_RE.fullmatch(label):
            return "[unverified link removed]"
        return label

    clean_answer = _MARKDOWN_LINK_RE.sub(_replace_markdown_link, answer)

    def _replace_bare_url(match: re.Match[str]) -> str:
        raw_url = match.group(0)
        stripped = raw_url.rstrip(".,;:!?)\"'\\]»،؛")
        trailing = raw_url[len(stripped) :]
        if _is_verified_url(stripped, verified_urls):
            return raw_url
        _add_warning(f"Redacted unverified or disallowed URL: {stripped}")
        return f"[unverified link removed]{trailing}"

    clean_answer = _BARE_URL_RE.sub(_replace_bare_url, clean_answer)

    called_set = {str(name).strip() for name in (tool_names_called or []) if str(name).strip()}
    if "register_interest" not in called_set and _FALSE_BOOKING_RE.search(clean_answer):
        _add_warning(
            "Detected unverified booking confirmation claim while 'register_interest' was not called."
        )
        clean_answer = f"{clean_answer.rstrip()}\n\n{_BOOKING_DISCLAIMER}"

    return clean_answer, warnings
