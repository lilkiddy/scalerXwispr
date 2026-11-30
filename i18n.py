"""Bilingual (Tamil / English) message templates spoken and shown by the agent."""

MESSAGES: dict[str, dict[str, str]] = {
    "greet": {
        "en": "Vanakkam! I will help you fill the Tamil Nadu pension application. "
              "I will ask a few questions one by one. You can speak in Tamil or English.",
        "ta": "வணக்கம்! தமிழ்நாடு ஓய்வூதிய விண்ணப்பத்தை நிரப்ப நான் உங்களுக்கு உதவுகிறேன். "
              "ஒவ்வொன்றாக சில கேள்விகள் கேட்பேன். தமிழிலோ ஆங்கிலத்திலோ பேசலாம்.",
    },
    "checklist_intro": {
        "en": "I found {n} details to collect. You will also need these documents: {docs}.",
        "ta": "நான் {n} விவரங்களை சேகரிக்க வேண்டும். இந்த ஆவணங்களும் தேவைப்படும்: {docs}.",
    },
    "ask": {
        "en": "Please tell me your {label}.",
        "ta": "உங்கள் {label} என்ன என்று சொல்லுங்கள்.",
    },
    "ask_select": {
        "en": "Please tell me your {label}. Options are: {options}.",
        "ta": "உங்கள் {label} என்ன? விருப்பங்கள்: {options}.",
    },
    "ack": {"en": "Got it.", "ta": "சரி, பதிவு செய்தேன்."},
    "invalid": {
        "en": "I could not use that for {label}: {reason} Please say it again.",
        "ta": "{label} க்கு அதை ஏற்க முடியவில்லை: {reason} மீண்டும் சொல்லுங்கள்.",
    },
    "heard_digits": {
        "en": "(heard {count} digits)",
        "ta": "({count} இலக்கங்கள் கிடைத்தன)",
    },
    "generic_invalid": {
        "en": "the format is not valid.",
        "ta": "வடிவம் சரியில்லை.",
    },
    "not_understood": {
        "en": "Sorry, I did not understand that.",
        "ta": "மன்னிக்கவும், எனக்குப் புரியவில்லை.",
    },
    "no_speech": {
        "en": "I did not catch that. Could you please repeat?",
        "ta": "எனக்குக் கேட்கவில்லை. மீண்டும் சொல்ல முடியுமா?",
    },
    "off_topic": {
        "en": "I can only help with filling this pension application.",
        "ta": "இந்த ஓய்வூதிய விண்ணப்பத்தை நிரப்புவதில் மட்டுமே என்னால் உதவ முடியும்.",
    },
    "docs_ask": {
        "en": "Do you have these documents ready: {docs}? Say yes or no.",
        "ta": "இந்த ஆவணங்கள் தயாராக உள்ளனவா: {docs}? ஆம் அல்லது இல்லை என்று சொல்லுங்கள்.",
    },
    "docs_missing": {
        "en": "No problem. Please arrange them before you visit the office. We can continue.",
        "ta": "பரவாயில்லை. அலுவலகம் செல்லும் முன் அவற்றை ஏற்பாடு செய்யுங்கள். நாம் தொடரலாம்.",
    },
    "readback": {
        "en": "Let me confirm what you told me. {items} Is everything correct? "
              "Say yes to continue, or tell me which detail to change.",
        "ta": "நீங்கள் சொன்னதை உறுதிசெய்கிறேன். {items} எல்லாம் சரியா? "
              "தொடர ஆம் என்று சொல்லுங்கள், அல்லது எதை மாற்ற வேண்டும் என்று சொல்லுங்கள்.",
    },
    "ending_digits": {"en": "ending {tail}", "ta": "கடைசி நான்கு இலக்கங்கள் {tail}"},
    "which_change": {
        "en": "Which detail would you like to change?",
        "ta": "எந்த விவரத்தை மாற்ற வேண்டும்?",
    },
    "filling": {
        "en": "Thank you. I am now entering your details into the form.",
        "ta": "நன்றி. இப்போது உங்கள் விவரங்களை படிவத்தில் உள்ளிடுகிறேன்.",
    },
    "fill_error": {
        "en": "I could not enter {label}: {reason}",
        "ta": "{label} ஐ உள்ளிட முடியவில்லை: {reason}",
    },
    "legal_intro": {
        "en": "Before you give consent, I read the terms for you. {summary}",
        "ta": "நீங்கள் ஒப்புதல் அளிக்கும் முன், விதிமுறைகளைப் படித்தேன். {summary}",
    },
    "legal_risks": {
        "en": "Please be careful about these points: {risks}",
        "ta": "இந்த விஷயங்களில் கவனமாக இருங்கள்: {risks}",
    },
    "legal_no_risks": {
        "en": "I did not find any unusual clauses.",
        "ta": "வழக்கத்துக்கு மாறான விதிகள் எதுவும் எனக்குத் தெரியவில்லை.",
    },
    "ask_consent": {
        "en": "Do you agree to these terms? Say yes to accept, or no to decline.",
        "ta": "இந்த விதிமுறைகளை ஏற்கிறீர்களா? ஏற்க ஆம் என்றும், மறுக்க இல்லை என்றும் சொல்லுங்கள்.",
    },
    "consent_declined": {
        "en": "Understood. I will not accept the terms or submit anything. "
              "Tell me if you want to change a detail, or say yes to review the terms again.",
        "ta": "புரிகிறது. நான் விதிமுறைகளை ஏற்கவோ எதையும் சமர்ப்பிக்கவோ மாட்டேன். "
              "ஏதாவது மாற்ற வேண்டுமா என்று சொல்லுங்கள், அல்லது விதிமுறைகளை மீண்டும் கேட்க ஆம் என்று சொல்லுங்கள்.",
    },
    "ask_submit": {
        "en": "Everything is filled in. Shall I submit the application now? Say yes to submit, or no to cancel.",
        "ta": "எல்லாம் நிரப்பப்பட்டுவிட்டது. இப்போது விண்ணப்பத்தை சமர்ப்பிக்கலாமா? சமர்ப்பிக்க ஆம், ரத்து செய்ய இல்லை என்று சொல்லுங்கள்.",
    },
    "submitted": {
        "en": "Your application has been submitted. Your reference number is {ref}. Please keep it safe.",
        "ta": "உங்கள் விண்ணப்பம் சமர்ப்பிக்கப்பட்டது. உங்கள் குறிப்பு எண் {ref}. அதைப் பத்திரமாக வைத்திருங்கள்.",
    },
    "submit_cancelled": {
        "en": "Okay, I have not submitted the form. Nothing was sent.",
        "ta": "சரி, படிவத்தை சமர்ப்பிக்கவில்லை. எதுவும் அனுப்பப்படவில்லை.",
    },
    "tool_failed": {
        "en": "I had trouble using the form: {msg} Please check the form on the screen or try again.",
        "ta": "படிவத்தைப் பயன்படுத்துவதில் சிக்கல்: {msg} திரையில் உள்ள படிவத்தைப் பாருங்கள் அல்லது மீண்டும் முயற்சிக்கவும்.",
    },
    "confirm_unclear": {
        "en": "Please say yes or no.",
        "ta": "ஆம் அல்லது இல்லை என்று சொல்லுங்கள்.",
    },
    "already_done": {
        "en": "Your application is already submitted. Reference number {ref}.",
        "ta": "உங்கள் விண்ணப்பம் ஏற்கனவே சமர்ப்பிக்கப்பட்டது. குறிப்பு எண் {ref}.",
    },
    "generic_help": {
        "en": "I need this detail to complete the application.",
        "ta": "விண்ணப்பத்தை முடிக்க இந்த விவரம் தேவை.",
    },
}


def t(key: str, lang: str, **kwargs) -> str:
    entry = MESSAGES[key]
    template = entry.get(lang) or entry["en"]
    return template.format(**kwargs) if kwargs else template
