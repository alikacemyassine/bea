"""
Bilingual Algerian Name Matcher (Arabic + French/Latin).

Normalizes French/Latin titles and Algerian prefixes (`ben`, `bou`, `bel`,
`abd`, `el`/`al`), normalizes Arabic characters (alef/hamza/tashkeel/teh marbuta),
and supports cross-script Arabic <-> Latin matching via unidecode.
"""
import difflib
import re
from unidecode import unidecode

_TITLES_RE = re.compile(
    r"\b(dr|prof|pr|mr|mme|mlle|m|docteur|professeur)\b\.?\s*",
    re.IGNORECASE,
)
_ARABIC_SCRIPT_RE = re.compile(r"[\u0600-\u06FF]")
_ARABIC_TASHKEEL_RE = re.compile(r"[\u064B-\u065F\u0670\u0640]")


def normalize_latin(name: str) -> str:
    text = _TITLES_RE.sub("", name.strip())
    text = unidecode(text)
    text = re.sub(r"[-_]", " ", text)
    text = re.sub(r"[^a-zA-Z\s']", " ", text).lower()
    for prefix in ("ben", "bou", "bel", "abd", "el", "al"):
        text = re.sub(rf"\b{prefix}\s+", prefix, text)
    return re.sub(r"\s+", " ", text).strip()


def normalize_arabic(name: str) -> str:
    text = _ARABIC_TASHKEEL_RE.sub("", name.strip())
    text = re.sub(r"[أإآٱ]", "ا", text)
    text = text.replace("ى", "ي").replace("ة", "ه").replace("ؤ", "و").replace("ئ", "ي")
    return re.sub(r"\s+", " ", text).strip()


def normalize_name(name: str) -> str:
    if _ARABIC_SCRIPT_RE.search(name or ""):
        return normalize_arabic(name)
    return normalize_latin(name or "")


def _token_set_ratio(a: str, b: str) -> float:
    tokens_a = set(a.split())
    tokens_b = set(b.split())
    if not tokens_a or not tokens_b:
        return 0.0
    common = tokens_a & tokens_b
    rem_a = tokens_a - common
    rem_b = tokens_b - common

    base = " ".join(sorted(common))
    sa = (base + " " + " ".join(sorted(rem_a))).strip()
    sb = (base + " " + " ".join(sorted(rem_b))).strip()
    return max(
        difflib.SequenceMatcher(None, base, sa).ratio(),
        difflib.SequenceMatcher(None, base, sb).ratio(),
        difflib.SequenceMatcher(None, sa, sb).ratio(),
    )


def match_names(name_a: str, name_b: str, threshold: float = 0.72) -> tuple[bool, float]:
    """Compare two names across same-script or Arabic-to-Latin transliteration."""
    if not name_a or not name_b:
        return False, 0.0

    norm_a = normalize_name(name_a)
    norm_b = normalize_name(name_b)
    best = _token_set_ratio(norm_a, norm_b)

    is_ar_a = bool(_ARABIC_SCRIPT_RE.search(name_a))
    is_ar_b = bool(_ARABIC_SCRIPT_RE.search(name_b))
    if is_ar_a != is_ar_b:
        lat_a = normalize_latin(unidecode(norm_a)) if is_ar_a else norm_a
        lat_b = normalize_latin(unidecode(norm_b)) if is_ar_b else norm_b
        best = max(best, _token_set_ratio(lat_a, lat_b))

    return best >= threshold, round(best, 3)
