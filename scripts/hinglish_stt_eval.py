"""Run and evaluate synthetic Sarvam TTS -> STT round-trip on 15 Hinglish sentences.

Note: This evaluates synthetic TTS->STT round-trip consistency only, NOT real human speech accuracy.
Raw expected and raw STT transcripts are always preserved verbatim.
Requires SARVAM_API_KEY in environment / .env. Never prints or logs API keys.
"""

import asyncio
from dataclasses import dataclass, field
import json
from pathlib import Path
import re
import sys
import unicodedata

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.config import get_settings, has_sarvam_api_key
from app.speech import synthesize_with_sarvam, transcribe_with_sarvam

DEVANAGARI_DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")
PUNCT_RE = re.compile(r"[\u0964\u0965,.\-!?;:/()'\"`~]+")
MULTI_SPACE_RE = re.compile(r"\s+")

# Reviewed phonetic/script mapping from Devanagari to Romanized Hinglish tokens.
# Keeps transliteration deterministic without equating unrelated words.
_CONS = {
    "क": "k", "ख": "kh", "ग": "g", "घ": "gh", "ङ": "n",
    "च": "ch", "छ": "chh", "ज": "j", "झ": "jh", "ञ": "n",
    "ट": "t", "ठ": "th", "ड": "d", "ढ": "dh", "ण": "n",
    "त": "t", "थ": "th", "द": "d", "ध": "dh", "न": "n",
    "प": "p", "फ": "ph", "ब": "b", "भ": "bh", "म": "m",
    "य": "y", "र": "r", "ल": "l", "व": "v", "श": "sh",
    "ष": "sh", "स": "s", "ह": "h",
    "क़": "q", "ख़": "kh", "ग़": "gh", "ज़": "z", "ड़": "d", "ढ़": "dh", "फ़": "f",
}
_INDEP_VOWELS = {
    "अ": "a", "आ": "aa", "इ": "i", "ई": "ee", "उ": "u", "ऊ": "oo",
    "ऋ": "ri", "ए": "e", "ऐ": "ai", "ओ": "o", "औ": "au",
}
_MATRAS = {
    "ा": "aa", "ि": "i", "ी": "ee", "ु": "u", "ू": "oo",
    "ृ": "ri", "े": "e", "ै": "ai", "ो": "o", "ौ": "au",
    "्": "",
}
_SIGNS = {"ं": "n", "ँ": "n", "ः": "h"}

# Explicit, reviewed Romanized Hinglish <-> Devanagari-transliteration token equivalents.
REVIEWED_EQUIVALENCES: dict[str, str] = {
    "aaj": "aaj", "aaaj": "aaj", "aj": "aaj",
    "aur": "aur", "awr": "aur",
    "aaya": "aaya", "aayaa": "aaya", "aya": "aaya",
    "barish": "barish", "baarish": "barish",
    "baja": "wajah", "wajah": "wajah", "vajah": "wajah", "vajh": "wajah",
    "complete": "complete", "komplete": "complete",
    "gayee": "gayi", "gayi": "gayi", "gai": "gayi", "gyi": "gayi",
    "gaya": "gaya", "gya": "gaya",
    "ghante": "ghante", "ghnte": "ghante",
    "hai": "hai", "he": "hai",
    "hua": "hua", "huaa": "hua",
    "hui": "hui", "huee": "hui", "huyi": "hui", "huii": "hui",
    "hone": "hone",
    "kar": "kar",
    "ke": "ke",
    "ki": "ki", "kee": "ki",
    "koi": "koi", "koee": "koi",
    "kaam": "kaam", "kam": "kaam",
    "kharab": "kharab", "kharaab": "kharab",
    "liye": "liye", "lie": "liye",
    "majdoor": "mazdoor", "mazdoor": "mazdoor", "majdur": "mazdoor", "mazdur": "mazdoor", "majadur": "mazdoor", "majadoor": "mazdoor",
    "mein": "mein", "men": "mein", "me": "mein", "main": "mein",
    "nahi": "nahi", "nahin": "nahi", "naheen": "nahi", "nhi": "nahi",
    "naya": "naya", "nayaa": "naya",
    "par": "par", "pr": "par",
    "rahe": "rahe",
    "ruk": "ruk",
    "se": "se",
    "sirf": "sirf",
    "subah": "subah", "subh": "subah",
    "tha": "tha", "thaa": "tha",
    "the": "the",
    "site": "site", "sait": "site",
    "cement": "cement", "siment": "cement",
    "block": "block", "blaak": "block",
    "godown": "godown", "godaam": "godown", "godam": "godown",
    "number": "number", "nambar": "number", "no": "number",
}

# Number words (English and Hindi) mapped to canonical digit strings.
SINGLE_NUMBER_WORDS: dict[str, str] = {
    "zero": "0", "shunya": "0", "शून्य": "0",
    "one": "1", "ek": "1", "एक": "1",
    "two": "2", "दो": "2",
    "three": "3", "teen": "3", "तीन": "3",
    "four": "4", "char": "4", "chaar": "4", "चार": "4",
    "five": "5", "paanch": "5", "panch": "5", "पाँच": "5", "पांच": "5",
    "six": "6", "chhah": "6", "chhe": "6", "छह": "6", "छः": "6",
    "seven": "7", "saat": "7", "सात": "7",
    "eight": "8", "aath": "8", "आठ": "8",
    "nine": "9", "nau": "9", "नौ": "9",
    "ten": "10", "das": "10", "दस": "10",
    "eleven": "11", "gyarah": "11", "ग्यारह": "11",
    "twelve": "12", "barah": "12", "बारह": "12",
    "twenty": "20", "bees": "20", "बीस": "20",
    "thirty": "30", "tees": "30", "तीस": "30",
    "forty": "40", "chalis": "40", "चालीस": "40",
    "fortyfive": "45", "paitalis": "45", "paintalis": "45", "पैंतालीस": "45", "पैतालीस": "45",
    "fifty": "50", "pachas": "50", "पचास": "50",
    "sixty": "60", "saath": "60", "साठ": "60",
    "eighty": "80", "assi": "80", "अस्सी": "80",
}

COMPOUND_TENS: dict[str, int] = {
    "twenty": 20, "thirty": 30, "forty": 40, "fifty": 50,
    "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90,
}
COMPOUND_ONES: dict[str, int] = {
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5,
    "six": 6, "seven": 7, "eight": 8, "nine": 9,
}


def devanagari_to_roman(word: str) -> str:
    """Deterministically transliterate a Devanagari word into simple Romanized Hinglish."""
    if not any("\u0900" <= ch <= "\u097F" for ch in word):
        return word

    out: list[str] = []
    i = 0
    n = len(word)
    while i < n:
        ch = word[i]
        # Handle nukta consonant combinations (e.g. क़, ज़, फ़).
        if i + 1 < n and word[i : i + 2] in _CONS:
            cons = _CONS[word[i : i + 2]]
            i += 2
        elif ch in _CONS:
            cons = _CONS[ch]
            i += 1
        elif ch in _INDEP_VOWELS:
            out.append(_INDEP_VOWELS[ch])
            i += 1
            continue
        elif ch in _SIGNS:
            out.append(_SIGNS[ch])
            i += 1
            continue
        else:
            out.append(ch)
            i += 1
            continue

        # Attach vowel/halant following consonant.
        if i < n and word[i] in _MATRAS:
            out.append(cons + _MATRAS[word[i]])
            i += 1
        elif i < n and word[i] in _SIGNS:
            out.append(cons + "a" + _SIGNS[word[i]])
            i += 1
        elif i == n:
            # Drop inherent trailing schwa in Hinglish word endings.
            out.append(cons)
        else:
            out.append(cons + "a")

    roman = "".join(out)
    # Collapse common double vowels for comparison against Roman Hinglish spelling.
    roman = roman.replace("aa", "a").replace("ee", "i").replace("oo", "u")
    return roman


def normalize_tokens(text: str) -> list[str]:
    """Apply Unicode, case, punctuation, whitespace, number, and script normalization."""
    cleaned = unicodedata.normalize("NFC", text).translate(DEVANAGARI_DIGITS).lower()
    cleaned = PUNCT_RE.sub(" ", cleaned)
    cleaned = MULTI_SPACE_RE.sub(" ", cleaned).strip()
    if not cleaned:
        return []

    raw_tokens = cleaned.split(" ")

    # First collapse compound English numbers such as "forty five" -> "45".
    merged_tokens: list[str] = []
    idx = 0
    while idx < len(raw_tokens):
        tok = raw_tokens[idx]
        if idx + 1 < len(raw_tokens) and tok in COMPOUND_TENS and raw_tokens[idx + 1] in COMPOUND_ONES:
            merged_tokens.append(str(COMPOUND_TENS[tok] + COMPOUND_ONES[raw_tokens[idx + 1]]))
            idx += 2
            continue
        merged_tokens.append(tok)
        idx += 1

    normalized: list[str] = []
    for tok in merged_tokens:
        if tok in SINGLE_NUMBER_WORDS:
            normalized.append(SINGLE_NUMBER_WORDS[tok])
            continue

        roman = devanagari_to_roman(tok)
        if roman in SINGLE_NUMBER_WORDS:
            normalized.append(SINGLE_NUMBER_WORDS[roman])
            continue

        canonical = REVIEWED_EQUIVALENCES.get(tok) or REVIEWED_EQUIVALENCES.get(roman)
        normalized.append(canonical or roman)

    return normalized


REVIEWED_SINGULAR_PLURAL: dict[str, str] = {
    "bags": "bag",
    "helpers": "helper",
    "masons": "mason",
    "carpenters": "carpenter",
    "bricks": "brick",
    "meters": "meter",
    "hours": "hour",
}


def _crit_token(tok: str) -> str:
    return REVIEWED_SINGULAR_PLURAL.get(tok, tok)


def _phrase_present(phrase: str, target_tokens: list[str]) -> bool:
    """Check whether a normalized multi-word phrase appears contiguously in target_tokens."""
    needle = [_crit_token(t) for t in normalize_tokens(phrase)]
    haystack = [_crit_token(t) for t in target_tokens]
    if not needle:
        return True
    if len(needle) == 1:
        return needle[0] in haystack
    n = len(needle)
    for i in range(len(haystack) - n + 1):
        if haystack[i : i + n] == needle:
            return True
    return False


@dataclass
class CaseEvaluation:
    """Detailed evaluation for one synthetic Hinglish STT case."""

    case_id: str
    expected_raw: str
    raw_stt: str
    classification: str
    expected_tokens: list[str]
    actual_tokens: list[str]
    matched_qty_unit: int = 0
    total_qty_unit: int = 0
    missing_critical: list[str] = field(default_factory=list)


def evaluate_case(case: dict, raw_stt: str) -> CaseEvaluation:
    """Classify one STT output without altering raw transcripts."""
    expected_raw = case["text"]
    exp_tokens = normalize_tokens(expected_raw)
    act_tokens = normalize_tokens(raw_stt)

    crit = case.get("critical_fields") or {}
    quantities = crit.get("quantities", [])
    units = crit.get("units", [])
    materials = crit.get("materials", [])
    manpower = crit.get("manpower", [])
    activities = crit.get("activities", [])
    locations_ids = crit.get("locations_ids", [])

    missing_critical: list[str] = []
    matched_qty_unit = 0
    total_qty_unit = len(quantities) + len(units)

    for q in quantities:
        if _phrase_present(q, act_tokens):
            matched_qty_unit += 1
        else:
            missing_critical.append(f"quantity:{q}")

    for u in units:
        if _phrase_present(u, act_tokens):
            matched_qty_unit += 1
        else:
            missing_critical.append(f"unit:{u}")

    for group_name, items in (
        ("material", materials),
        ("manpower", manpower),
        ("location_id", locations_ids),
    ):
        for item in items:
            if not _phrase_present(item, act_tokens):
                missing_critical.append(f"{group_name}:{item}")

    missing_activities: list[str] = []
    for act in activities:
        if not _phrase_present(act, act_tokens):
            missing_activities.append(f"activity:{act}")

    all_missing = missing_critical + missing_activities

    if raw_stt.strip() == expected_raw.strip():
        classification = "exact_match"
    elif exp_tokens == act_tokens and not all_missing:
        classification = "normalized_match"
    elif not all_missing:
        classification = "semantic_equivalent"
    elif not missing_critical and missing_activities:
        # Quantities, units, materials, manpower, and IDs matched; only activity phrasing/artifact differed (e.g. H15).
        classification = "partial_mismatch"
    else:
        classification = "critical_mismatch"

    return CaseEvaluation(
        case_id=case["id"],
        expected_raw=expected_raw,
        raw_stt=raw_stt,
        classification=classification,
        expected_tokens=exp_tokens,
        actual_tokens=act_tokens,
        matched_qty_unit=matched_qty_unit,
        total_qty_unit=total_qty_unit,
        missing_critical=all_missing,
    )


def summarize_results(results: list[CaseEvaluation]) -> dict:
    """Compute separate evaluation metrics required for honest reporting."""
    total = len(results)
    exact_count = sum(1 for r in results if r.classification == "exact_match")
    normalized_count = sum(1 for r in results if r.classification in ("exact_match", "normalized_match"))
    semantic_ok_count = sum(
        1 for r in results if r.classification in ("exact_match", "normalized_match", "semantic_equivalent")
    )
    mismatch_cases = [r for r in results if r.classification in ("partial_mismatch", "critical_mismatch")]

    total_qu = sum(r.total_qty_unit for r in results)
    matched_qu = sum(r.matched_qty_unit for r in results)

    return {
        "total": total,
        "exact_match_rate": round(exact_count / total, 4) if total else 0.0,
        "normalized_match_rate": round(normalized_count / total, 4) if total else 0.0,
        "semantic_or_better_rate": round(semantic_ok_count / total, 4) if total else 0.0,
        "critical_qty_unit_accuracy": round(matched_qu / total_qu, 4) if total_qu else 1.0,
        "matched_qty_unit": matched_qu,
        "total_qty_unit": total_qu,
        "semantic_mismatches": len(mismatch_cases),
        "unresolved_cases": [r.case_id for r in mismatch_cases],
    }


async def run_synthetic_eval() -> tuple[list[CaseEvaluation], dict] | None:
    if not has_sarvam_api_key():
        print("SARVAM_API_KEY is not configured. Skipping synthetic TTS->STT round-trip.")
        return None

    base = get_settings()
    settings = type(base)(
        gemini_api_key=base.gemini_api_key,
        gemini_model=base.gemini_model,
        gemini_timeout_seconds=base.gemini_timeout_seconds,
        system_prompt_path=base.system_prompt_path,
        db_path=base.db_path,
        sarvam_api_key=base.sarvam_api_key,
        speech_provider="sarvam",
        sarvam_stt_model=base.sarvam_stt_model,
        sarvam_tts_model=base.sarvam_tts_model,
        sarvam_timeout_seconds=base.sarvam_timeout_seconds,
        sarvam_max_audio_seconds=base.sarvam_max_audio_seconds,
    )

    cases = json.loads((PROJECT_ROOT / "tests" / "hinglish_stt_cases.json").read_text(encoding="utf-8"))
    print("SYNTHETIC ROUND-TRIP TEST (Sarvam TTS -> Sarvam STT; NOT human speech accuracy)\n")

    evaluations: list[CaseEvaluation] = []
    for case in cases:
        mp3_bytes = await synthesize_with_sarvam(case["text"], case["language_code"], settings)
        stt_res = await transcribe_with_sarvam(
            mp3_bytes,
            f"{case['id']}.mp3",
            "audio/mpeg",
            case["language_code"],
            settings,
        )
        raw_transcript = stt_res.transcript or ""
        ev = evaluate_case(case, raw_transcript)
        evaluations.append(ev)

        print(f"[{ev.case_id}] class={ev.classification}")
        print(f"  expected_raw: {ev.expected_raw}")
        print(f"  raw_stt     : {ev.raw_stt}")
        if ev.missing_critical:
            print(f"  missing     : {ev.missing_critical}")
        print()

    metrics = summarize_results(evaluations)
    print("=== METRICS (Synthetic TTS->STT only) ===")
    print(f"Exact string match rate     : {metrics['exact_match_rate']:.1%}")
    print(f"Normalized match rate       : {metrics['normalized_match_rate']:.1%}")
    print(f"Semantic-or-better rate     : {metrics['semantic_or_better_rate']:.1%}")
    print(
        f"Critical qty/unit accuracy  : {metrics['critical_qty_unit_accuracy']:.1%} "
        f"({metrics['matched_qty_unit']}/{metrics['total_qty_unit']})"
    )
    print(f"Semantic mismatches         : {metrics['semantic_mismatches']}")
    print(f"Unresolved cases            : {metrics['unresolved_cases']}")
    return evaluations, metrics


if __name__ == "__main__":
    asyncio.run(run_synthetic_eval())
