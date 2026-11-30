"""Legal/risk sub-agent: reads the form's terms text and produces a plain-language summary and risks.

Uses Gemini when a key is configured, otherwise a keyword-based analyser that needs no network.
"""
import re

RISK_PATTERNS: list[tuple[str, str, dict[str, str]]] = [
    ("third_party", r"third[- ]part|share[sd]?\b.{0,60}\b(with|to)\b|disclos|transfer.{0,30}partners?", {
        "en": "Your personal data may be shared with third parties.",
        "ta": "உங்கள் தனிப்பட்ட தகவல்கள் மூன்றாம் தரப்பினருடன் பகிரப்படலாம்.",
    }),
    ("liability", r"waive|not (be )?liable|no liability|hold harmless|indemnif|relinquish", {
        "en": "You give up your right to claim compensation or hold the department responsible.",
        "ta": "இழப்பீடு கோரும் அல்லது துறையைப் பொறுப்பாக்கும் உங்கள் உரிமையை விட்டுக்கொடுக்கிறீர்கள்.",
    }),
    ("retention", r"indefinite|permanent(ly)?\b|forever|without (any )?time limit|retain.{0,40}(as long as|any period)", {
        "en": "Your data may be kept for an unlimited time.",
        "ta": "உங்கள் தகவல்கள் காலவரையின்றி வைத்திருக்கப்படலாம்.",
    }),
    ("marketing", r"marketing|promotion|advertis|profil(e|ing)|commercial", {
        "en": "Your data may be used for marketing or profiling.",
        "ta": "உங்கள் தகவல்கள் விளம்பரம் அல்லது சுயவிவரம் உருவாக்க பயன்படுத்தப்படலாம்.",
    }),
    ("unilateral", r"(modify|change|amend|alter).{0,50}(without|any time)", {
        "en": "The terms can be changed later without telling you first.",
        "ta": "விதிமுறைகள் உங்களுக்கு முன்னறிவிப்பின்றி பின்னர் மாற்றப்படலாம்.",
    }),
    ("penalty", r"penalt|forfeit|recover(y)? of|repay|refund.{0,30}(benefit|amount)", {
        "en": "You may have to repay benefits or pay a penalty.",
        "ta": "நீங்கள் பெற்ற உதவித்தொகையைத் திருப்பிச் செலுத்த அல்லது அபராதம் செலுத்த நேரிடலாம்.",
    }),
]

DEFAULT_SUMMARY = {
    "en": "These terms say the details you give must be true and are used to process your pension.",
    "ta": "நீங்கள் அளிக்கும் விவரங்கள் உண்மையாக இருக்க வேண்டும் என்றும், அவை உங்கள் ஓய்வூதியத்தை செயல்படுத்தப் பயன்படும் என்றும் இந்த விதிமுறைகள் கூறுகின்றன.",
}


def analyze_terms_rule_based(text: str, lang: str) -> tuple[str, list[str]]:
    lowered = text.lower()
    risks = [msgs.get(lang) or msgs["en"]
             for _, pattern, msgs in RISK_PATTERNS
             if re.search(pattern, lowered, re.DOTALL)]
    return DEFAULT_SUMMARY.get(lang, DEFAULT_SUMMARY["en"]), risks
