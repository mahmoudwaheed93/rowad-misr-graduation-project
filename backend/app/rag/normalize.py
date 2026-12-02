from __future__ import annotations

import re

# Translation table: Arabic-Indic & Eastern Arabic digits -> ASCII digits,
# plus Alef/Alef-Maksura/Taa-Marbuta normalization.
_CHAR_TRANS = str.maketrans(
    {
        "٠": "0",
        "١": "1",
        "٢": "2",
        "٣": "3",
        "٤": "4",
        "٥": "5",
        "٦": "6",
        "٧": "7",
        "٨": "8",
        "٩": "9",
        "۰": "0",
        "۱": "1",
        "۲": "2",
        "۳": "3",
        "۴": "4",
        "۵": "5",
        "۶": "6",
        "۷": "7",
        "۸": "8",
        "۹": "9",
        "٫": ".",
        "٬": ",",
        "إ": "ا",
        "أ": "ا",
        "آ": "ا",
        "ى": "ي",
        "ة": "ه",
    }
)

# Arabic diacritics (tashkeel) and tatweel (kashida)
_DIACRITICS_TATWEEL_RE = re.compile(r"[\u064B-\u065F\u0670\u0640]")
_WHITESPACE_RE = re.compile(r"\s+")

# Thousands comma inside numbers like 3,500,000
_THOUSANDS_COMMA_RE = re.compile(r"(?<=\d),(?=\d{3}(?!\d))")
# Decimal comma like 3,5 مليون
_DECIMAL_COMMA_RE = re.compile(r"(?<=\d),(?=\d)")

_MULT_BUDGET_RE = re.compile(
    r"(?<![a-z0-9.])(\d+(?:\.\d+)?)\s*"
    r"(مليون|ملايين|million|m(?![a-z0-9²³])|الف|الاف|k(?![a-z0-9]))"
)

_BARE_BUDGET_RE = re.compile(
    r"(?<![a-z0-9.])(\d+(?:\.\d+)?)(?![a-z0-9.])"
    r"(?!\s*(?:غرف|غرفه|حمام|حمامات|bed|beds|bedroom|bedrooms|bath|baths|sqm|m2|m²|متر|م²))"
)

# Canonical Egyptian real-estate bilingual district alias groups
_LOCATION_GROUPS: tuple[tuple[str, ...], ...] = (
    (
        "التجمع الخامس",
        "التجمع",
        "القاهرة الجديدة",
        "القاهره الجديده",
        "new cairo",
        "fifth settlement",
        "5th settlement",
    ),
    (
        "الشيخ زايد",
        "زايد",
        "sheikh zayed",
        "el sheikh zayed",
        "zayed",
    ),
    (
        "6 اكتوبر",
        "اكتوبر",
        "السادس من اكتوبر",
        "6th of october",
        "6th october",
        "october",
        "6 october",
    ),
    (
        "المعادي",
        "maadi",
    ),
    (
        "مدينتي",
        "madinaty",
    ),
    (
        "العاصمة الادارية",
        "العاصمه الاداريه",
        "العاصمة الادارية الجديدة",
        "العاصمه الاداريه الجديده",
        "new capital",
        "new administrative capital",
        "administrative capital",
    ),
    (
        "مصر الجديدة",
        "مصر الجديده",
        "هيليوبوليس",
        "هليوبوليس",
        "heliopolis",
    ),
    (
        "مدينة نصر",
        "مدينه نصر",
        "nasr city",
    ),
    (
        "الساحل الشمالي",
        "الساحل",
        "north coast",
        "sahel",
    ),
    (
        "العين السخنة",
        "العين السخنه",
        "السخنة",
        "السخنه",
        "ain sokhna",
        "sokhna",
        "al ain al sokhna",
    ),
    (
        "الرحاب",
        "rehab",
        "al rehab",
        "el rehab",
        "rehab city",
    ),
    (
        "الشروق",
        "shorouk",
        "el shorouk",
        "al shorouk",
        "shorouk city",
    ),
    (
        "الجيزة",
        "الجيزه",
        "giza",
    ),
    (
        "الاسكندرية",
        "الاسكندريه",
        "اسكندرية",
        "اسكندريه",
        "alexandria",
        "alex",
    ),
    (
        "الزمالك",
        "zamalek",
    ),
    (
        "الدقي",
        "dokki",
    ),
    (
        "المهندسين",
        "mohandessin",
        "mohandiseen",
    ),
    (
        "المقطم",
        "mokattam",
    ),
    (
        "مستقبل سيتي",
        "مدينة المستقبل",
        "مدينه المستقبل",
        "mostakbal city",
        "al mostakbal",
    ),
    (
        "العبور",
        "obour",
        "el obour",
        "obour city",
    ),
    (
        "الغردقة",
        "الغردقه",
        "hurghada",
    ),
    (
        "الجونة",
        "الجونه",
        "el gouna",
        "gouna",
    ),
    (
        "القاهرة",
        "القاهره",
        "cairo",
    ),
)

_MILLION_UNITS = frozenset({"مليون", "ملايين", "million", "m"})
_THOUSAND_UNITS = frozenset({"الف", "الاف", "k"})


def normalize_text(text: str | None) -> str:
    """Normalize bilingual Arabic/English text for consistent indexing, matching, and parsing."""
    if text is None:
        return ""
    cleaned = str(text)
    cleaned = _DIACRITICS_TATWEEL_RE.sub("", cleaned)
    cleaned = cleaned.translate(_CHAR_TRANS)
    cleaned = cleaned.lower()
    return _WHITESPACE_RE.sub(" ", cleaned).strip()


def parse_budget(text: str | None) -> float | None:
    """Extract an EGP budget amount from Arabic or English text with multiplier support."""
    norm = normalize_text(text)
    if not norm:
        return None

    prepared = _THOUSANDS_COMMA_RE.sub("", norm)
    prepared = _DECIMAL_COMMA_RE.sub(".", prepared)

    mult_values: list[float] = []
    for num_str, unit in _MULT_BUDGET_RE.findall(prepared):
        try:
            num = float(num_str)
        except ValueError:
            continue
        if unit in _MILLION_UNITS:
            mult_values.append(num * 1_000_000.0)
        elif unit in _THOUSAND_UNITS:
            mult_values.append(num * 1_000.0)

    if mult_values:
        return max(mult_values)

    bare_values: list[float] = []
    for num_str in _BARE_BUDGET_RE.findall(prepared):
        try:
            bare_values.append(float(num_str))
        except ValueError:
            continue

    if bare_values:
        return max(bare_values)
    return None


def _dedupe_preserve_order(items: list[str]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for item in items:
        if item and item not in seen:
            seen.add(item)
            result.append(item)
    return result


def expand_location_aliases(location: str | None) -> list[str]:
    """Expand an Arabic or English Egyptian district name into bilingual search aliases."""
    norm_loc = normalize_text(location)
    if not norm_loc:
        return []

    # 1. Exact alias match has highest precision (avoids 'new cairo' expanding to 'cairo')
    for group in _LOCATION_GROUPS:
        for alias in group:
            if norm_loc == normalize_text(alias):
                return _dedupe_preserve_order([norm_loc, *group])

    # 2. Boundary-aware phrase match for compound strings (e.g. "5th Settlement, New Cairo")
    best_group: tuple[str, ...] | None = None
    best_len = 0
    for group in _LOCATION_GROUPS:
        for alias in group:
            norm_alias = normalize_text(alias)
            if not norm_alias:
                continue
            # Avoid matching generic governorate 'cairo' when parsing compound district strings
            if norm_alias in {"cairo", "القاهره"}:
                continue
            pattern = rf"(?:^|[\s,/،\-]){re.escape(norm_alias)}(?:$|[\s,/،\-])"
            if re.search(pattern, norm_loc) and len(norm_alias) > best_len:
                best_group = group
                best_len = len(norm_alias)

    if best_group is not None:
        return _dedupe_preserve_order([norm_loc, *best_group])

    return [norm_loc]
