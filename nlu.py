"""Utterance understanding: field extraction, validation, yes/no detection.

Deterministic (regex based) so the agent runs with no API key. When a Gemini key is
present, `llm_extract` is tried first and this module normalises and validates its output.
"""
import difflib
import logging
import re
from dataclasses import dataclass, field
from datetime import date

from i18n import t

logger = logging.getLogger("xenon.nlu")

SENSITIVE_FIELDS = {"aadhaar", "bank_account"}


def mask_for_log(field_id: str, value: object) -> str:
    s = str(value)
    if field_id in SENSITIVE_FIELDS:
        return f"***{s[-4:]}" if len(s) > 4 else "***"
    return s


def mask_log_args(args: dict) -> dict:
    if "field_id" in args and "value" in args:
        return {**args, "value": mask_for_log(str(args["field_id"]), args["value"])}
    return args

TAMIL_DIGITS = str.maketrans("௦௧௨௩௪௫௬௭௮௯", "0123456789")

DIGIT_WORDS = {
    "zero": "0", "oh": "0", "o": "0", "one": "1", "two": "2", "three": "3", "four": "4",
    "five": "5", "six": "6", "seven": "7", "eight": "8", "nine": "9",
    "பூஜ்யம்": "0", "சுழியம்": "0", "பூஜ்ஜியம்": "0", "சைபர்": "0",
    "ஒன்று": "1", "ஒன்னு": "1", "இரண்டு": "2", "இரெண்டு": "2", "ரெண்டு": "2",
    "மூன்று": "3", "மூணு": "3", "மூனு": "3", "நான்கு": "4", "நாங்கு": "4", "நாலு": "4", "நாளு": "4",
    "ஐந்து": "5", "அஞ்சு": "5", "ஆறு": "6", "ஏழு": "7", "எட்டு": "8", "ஒன்பது": "9", "ஒம்பது": "9",
}
NUMBER_WORDS = {
    "zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7,
    "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13,
    "fourteen": 14, "fifteen": 15, "sixteen": 16, "seventeen": 17, "eighteen": 18,
    "nineteen": 19, "twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60,
    "seventy": 70, "eighty": 80, "ninety": 90,
}
MAGNITUDES = {"hundred": 100, "thousand": 1000, "lakh": 100000, "lac": 100000, "crore": 10000000}

MONTHS = {
    "january": 1, "february": 2, "march": 3, "april": 4, "may": 5, "june": 6, "july": 7,
    "august": 8, "september": 9, "october": 10, "november": 11, "december": 12,
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "jun": 6, "jul": 7, "aug": 8, "sep": 9,
    "sept": 9, "oct": 10, "nov": 11, "dec": 12,
    "ஜனவரி": 1, "பிப்ரவரி": 2, "மார்ச்": 3, "ஏப்ரல்": 4, "மே": 5, "ஜூன்": 6, "ஜூலை": 7,
    "ஆகஸ்ட்": 8, "செப்டம்பர்": 9, "அக்டோபர்": 10, "நவம்பர்": 11, "டிசம்பர்": 12,
}

OPTION_SYNONYMS = {
    "old_age": ["old age", "senior", "elderly", "முதியோர்", "வயதான"],
    "widow": ["widow", "விதவை", "கணவரை இழந்த"],
    "differently_abled": ["disab", "differently", "handicap", "மாற்றுத்திறன்"],
    "male": ["male", "man", "boy", "ஆண்", "ஆன்"],
    "female": ["female", "woman", "girl", "பெண்", "பென்"],
    "other": ["other", "transgender", "மற்றவை", "மூன்றாம் பாலினம்"],
}

FIELD_SYNONYMS = {
    "aadhaar": ["aadhaar", "aadhar", "adhar", "ஆதார்"],
    "mobile": ["mobile", "phone", "cell", "மொபைல்", "தொலைபேசி"],
    "full_name": ["name", "பெயர்"],
    "dob": ["birth", "dob", "பிறந்த"],
    "address": ["address", "முகவரி"],
    "district": ["district", "மாவட்டம்"],
    "bank_account": ["bank", "account", "வங்கி", "கணக்கு"],
    "ifsc": ["ifsc"],
    "annual_income": ["income", "salary", "வருமானம்"],
    "gender": ["gender", "பாலினம்"],
    "scheme_type": ["scheme", "pension type", "திட்டம்"],
}

YES_EN = {"yes", "yeah", "yep", "yup", "ok", "okay", "sure", "confirm", "confirmed", "correct",
          "right", "proceed", "agree", "accept", "submit", "continue", "fine"}
NO_EN = {"no", "nope", "not", "cancel", "stop", "decline", "wrong", "dont", "don't", "never",
         "disagree", "reject", "change"}
YES_TA = ["ஆம்", "ஆமாம்", "ஆமா", "சரி", "சரிங்க", "ஒப்புக்கொள்", "உறுதி", "ஓகே", "ஓக்கே", "தொடர", "கரெக்ட்"]
NO_TA = ["இல்லை", "இல்ல", "வேண்டாம்", "வேணாம்", "தவறு", "தப்பு", "மாற்று", "மாற்ற", "ரத்து"]


@dataclass
class Extraction:
    values: dict[str, str] = field(default_factory=dict)
    question_answer: str = ""        # non-empty when the user asked something about the form
    off_topic: bool = False


def to_ascii_digits(text: str) -> str:
    return text.translate(TAMIL_DIGITS)


def classify_yes_no(text: str) -> str | None:
    lowered = to_ascii_digits(text).lower()
    tokens = set(re.findall(r"[a-z']+", lowered))
    says_no = bool(tokens & NO_EN) or any(w in text for w in NO_TA)
    says_yes = bool(tokens & YES_EN) or any(w in text for w in YES_TA)
    if says_no:
        return "no"
    if says_yes:
        return "yes"
    return None


def field_label(f: dict, lang: str) -> str:
    if lang == "ta" and f.get("label_ta"):
        return f["label_ta"]
    return f.get("label") or f["id"]


def field_help(f: dict, lang: str) -> str:
    if lang == "ta" and f.get("help_ta"):
        return f["help_ta"]
    return f.get("help") or ""


def normalize_options(f: dict) -> list[dict]:
    out = []
    for opt in f.get("options") or []:
        if isinstance(opt, str):
            out.append({"value": opt, "label": opt.replace("_", " ").title(), "label_ta": ""})
        else:
            value = str(opt.get("value", ""))
            out.append({
                "value": value,
                "label": opt.get("label") or value,
                "label_ta": opt.get("label_ta") or "",
            })
    return out


def option_label(f: dict, value: str, lang: str) -> str:
    for opt in normalize_options(f):
        if opt["value"] == value:
            return (opt["label_ta"] if lang == "ta" and opt["label_ta"] else opt["label"])
    return value


MONTH_NAMES = {
    "en": ["January", "February", "March", "April", "May", "June", "July", "August", "September",
           "October", "November", "December"],
    "ta": ["ஜனவரி", "பிப்ரவரி", "மார்ச்", "ஏப்ரல்", "மே", "ஜூன்", "ஜூலை", "ஆகஸ்ட்", "செப்டம்பர்",
           "அக்டோபர்", "நவம்பர்", "டிசம்பர்"],
}


def spoken_date(iso: str, lang: str) -> str:
    try:
        d = date.fromisoformat(iso)
    except ValueError:
        return iso
    return f"{d.day} {MONTH_NAMES.get(lang, MONTH_NAMES['en'])[d.month - 1]} {d.year}"


def mask_value(f: dict, value: str, lang: str) -> str:
    if f["id"] in SENSITIVE_FIELDS and len(value) > 4:
        return t("ending_digits", lang, tail=value[-4:])
    if f.get("type") == "select":
        return option_label(f, value, lang)
    if f.get("type") == "date":
        return spoken_date(value, lang)
    return value


# ---------------------------------------------------------------- number handling
def digits_from_speech(text: str) -> str:
    """Extracts a digit string from digits, Tamil digits or spoken English digit words."""
    text = to_ascii_digits(text).lower()
    out = []
    for token in re.findall(r"[a-z]+|\d+|[\u0B80-\u0BFF]+", text):
        if token.isdigit():
            out.append(token)
        elif token in DIGIT_WORDS:
            out.append(DIGIT_WORDS[token])
    return "".join(out)


def parse_amount(text: str) -> str | None:
    text = to_ascii_digits(text).lower().replace(",", "")
    text = text.replace("லட்சம்", " lakh ").replace("ஆயிரம்", " thousand ")
    match = re.search(r"\d+(?:\.\d+)?", text)
    if match:
        number = float(match.group())
        rest = text[match.end():]
        for word, mult in MAGNITUDES.items():
            if re.match(r"\s*" + word, rest):
                number *= mult
                break
        return str(int(number)) if number == int(number) else str(number)

    total, current, found = 0, 0, False
    for token in re.findall(r"[a-z]+", text):
        if token in NUMBER_WORDS:
            current += NUMBER_WORDS[token]
            found = True
        elif token in MAGNITUDES:
            mult = MAGNITUDES[token]
            if mult == 100:
                current = max(current, 1) * 100
            else:
                total += max(current, 1) * mult
                current = 0
            found = True
    return str(total + current) if found else None


def parse_date(text: str) -> str | None:
    text = to_ascii_digits(text).lower()

    def build(y: int, m: int, d: int) -> str | None:
        try:
            return date(y, m, d).isoformat()
        except ValueError:
            return None

    m = re.search(r"\b(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})\b", text)
    if m:
        return build(int(m[1]), int(m[2]), int(m[3]))
    m = re.search(r"\b(\d{1,2})[-/.](\d{1,2})[-/.](\d{4})\b", text)
    if m:
        return build(int(m[3]), int(m[2]), int(m[1]))

    month_pattern = "|".join(sorted(MONTHS, key=len, reverse=True))
    m = re.search(rf"\b(\d{{1,2}})(?:st|nd|rd|th)?\s*(?:of\s+)?({month_pattern})[\s,]*(\d{{4}})", text)
    if m:
        return build(int(m[3]), MONTHS[m[2]], int(m[1]))
    m = re.search(rf"({month_pattern})\s*(\d{{1,2}})(?:st|nd|rd|th)?[\s,]*(\d{{4}})", text)
    if m:
        return build(int(m[3]), MONTHS[m[1]], int(m[2]))
    return None


def match_option(f: dict, text: str) -> str | None:
    lowered = to_ascii_digits(text).lower()
    options = normalize_options(f)
    candidates: list[tuple[str, str]] = []
    for opt in options:
        names = [opt["value"].replace("_", " "), opt["label"], opt["label_ta"]]
        names += OPTION_SYNONYMS.get(opt["value"], [])
        candidates += [(n.lower(), opt["value"]) for n in names if n]
    candidates.sort(key=lambda c: len(c[0]), reverse=True)  # "female" must win over "male"
    for name, value in candidates:
        if name in lowered:
            return value

    words = re.findall(r"[a-z]+", lowered)
    labels = {c[0]: c[1] for c in candidates}
    for word in words:
        close = difflib.get_close_matches(word, labels, n=1, cutoff=0.78)
        if close:
            return labels[close[0]]
    return None


NAME_PREFIX = re.compile(
    r"^\s*(my name is|my name|i am|i'm|it is|it's|this is|my address is|my address|address is|"
    r"என் பெயர்|என்னுடைய பெயர்|பெயர்|என் முகவரி|முகவரி)\s*[:,-]?\s*",
    re.IGNORECASE,
)


def parse_value(f: dict, text: str) -> str | None:
    """Turns a spoken answer into the canonical string value for one field."""
    ftype = f.get("type", "text")
    fid = f["id"]
    if ftype == "select":
        return match_option(f, text)
    if ftype == "date":
        return parse_date(text)
    if ftype == "number":
        return parse_amount(text)
    if fid == "ifsc":
        compact = re.sub(r"[^A-Za-z0-9]", "", to_ascii_digits(text)).upper()
        words = re.findall(r"[a-z]+|\d+", text.lower())
        if any(w in DIGIT_WORDS for w in words):
            compact = "".join(DIGIT_WORDS.get(w, w) for w in words).upper()
        return compact or None
    pattern = f.get("pattern") or ""
    if fid in ("aadhaar", "mobile", "bank_account") or re.fullmatch(r"\^?\[0-9\].*", pattern):
        digits = digits_from_speech(text)
        return digits or None
    cleaned = NAME_PREFIX.sub("", text).strip(" .,\n")
    return cleaned or None


def validate_value(f: dict, value: str, lang: str) -> str | None:
    """Returns a user-facing reason string if invalid, else None."""
    generic = field_help(f, lang) or t("generic_invalid", lang)
    if not value:
        return generic
    pattern = f.get("pattern")
    if pattern:
        try:
            if not re.fullmatch(pattern, value):
                return generic
        except re.error:
            pass
    ftype = f.get("type")
    if ftype == "date":
        try:
            if date.fromisoformat(value) > date.today():
                return generic
        except ValueError:
            return generic
    if ftype == "number":
        try:
            if float(value) < 0:
                return generic
        except ValueError:
            return generic
    if ftype == "select":
        if value not in [o["value"] for o in normalize_options(f)]:
            return generic
    return None


def match_field_in_text(fields: list[dict], text: str) -> str | None:
    lowered = text.lower()
    for f in fields:
        names = [f.get("label", ""), f.get("label_ta", ""), f["id"].replace("_", " ")]
        names += FIELD_SYNONYMS.get(f["id"], [])
        if any(n and n.lower() in lowered for n in names):
            return f["id"]
    return None


QUESTION_START = re.compile(r"^\s*(what|why|how|explain|where|which|can you|could you)\b", re.IGNORECASE)
QUESTION_TA = ("என்ன", "ஏன்", "எப்படி", "விளக்கு", "எது")


def looks_like_question(text: str) -> bool:
    return "?" in text or bool(QUESTION_START.match(text)) or any(w in text for w in QUESTION_TA)


def extract_rule_based(text: str, current: dict | None, lang: str) -> Extraction:
    """Mock-mode understanding: one field at a time, plus a help answer for questions."""
    fid = current["id"] if current else None
    if current and looks_like_question(text):
        ans = field_help(current, lang) or t("generic_help", lang)
        logger.debug("rule_based question detected for field=%s -> answer=%r", fid, ans)
        return Extraction(question_answer=ans)
    if current:
        value = parse_value(current, text)
        logger.debug("rule_based parse field=%s text=%r -> value=%r", fid, text, mask_for_log(fid, value) if value is not None else None)
        if value is not None:
            return Extraction(values={current["id"]: value})
    return Extraction()
