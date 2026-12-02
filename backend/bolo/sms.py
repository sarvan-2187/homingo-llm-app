"""Every SMS Bolo sends to an applicant, per language. Short (feature phones), Unicode, and each one
ends with the anti-fraud line."""

from __future__ import annotations

LANGS = ("hi", "ta", "te", "kn", "ml", "en", "hi-Latn", "ta-Latn")

FRAUD_LINE = {
    "hi": "Bolo कभी पैसे या OTP नहीं माँगता।",
    "ta": "Bolo பணமோ OTPயோ கேட்காது.",
    "te": "Bolo డబ్బు లేదా OTP ఎప్పుడూ అడగదు.",
    "kn": "Bolo ಹಣ ಅಥವಾ OTP ಕೇಳುವುದಿಲ್ಲ.",
    "ml": "Bolo പണമോ OTPയോ ചോദിക്കില്ല.",
    "en": "Bolo never asks for money or OTPs.",
    "hi-Latn": "Bolo kabhi paise ya OTP nahi maangta.",
    "ta-Latn": "Bolo panamo OTP-yo ketkaadhu.",
}

_CODE = {
    "hi": "Bolo कोड: {code}. यह कोड किसी को न बताएँ।",
    "ta": "Bolo குறியீடு: {code}. இதை யாரிடமும் சொல்ல வேண்டாம்.",
    "te": "Bolo కోడ్: {code}. ఈ కోడ్ ఎవరికీ చెప్పకండి.",
    "kn": "Bolo ಕೋಡ್: {code}. ಇದನ್ನು ಯಾರಿಗೂ ಹೇಳಬೇಡಿ.",
    "ml": "Bolo കോഡ്: {code}. ഇത് ആരോടും പറയരുത്.",
    "en": "Bolo code: {code}. Do not share this code.",
    "hi-Latn": "Bolo code: {code}. Yeh code kisi ko na batayein.",
    "ta-Latn": "Bolo code: {code}. Idhai yaaridamum solla vendaam.",
}


def lang_key(lang: str | None) -> str:
    code = lang or "en"
    if code in LANGS:
        return code
    base = code.split("-")[0]
    return base if base in LANGS else "en"


def with_fraud_line(text: str, lang: str | None) -> str:
    return f"{text} {FRAUD_LINE[lang_key(lang)]}"


def code_text(lang: str | None, code: str) -> str:
    """One-time code SMS (login or delete). English always carries "Do not share this code"."""
    k = lang_key(lang)
    text = _CODE[k].format(code=code)
    if k != "en":
        text += " Do not share this code."
    return with_fraud_line(text, k)


STATUSES = ("received", "under_review", "approved", "needs_document", "rejected")

_STATUS_WORD = {
    "hi": {"received": "मिल गया", "under_review": "जाँच में है", "approved": "मंज़ूर", "needs_document": "दस्तावेज़ चाहिए",
           "rejected": "नामंज़ूर"},
    "ta": {"received": "பெறப்பட்டது", "under_review": "பரிசீலனையில்", "approved": "ஏற்கப்பட்டது",
           "needs_document": "ஆவணம் தேவை", "rejected": "நிராகரிக்கப்பட்டது"},
    "te": {"received": "అందింది", "under_review": "పరిశీలనలో ఉంది", "approved": "ఆమోదించబడింది",
           "needs_document": "పత్రం కావాలి", "rejected": "తిరస్కరించబడింది"},
    "kn": {"received": "ಸಿಕ್ಕಿದೆ", "under_review": "ಪರಿಶೀಲನೆಯಲ್ಲಿದೆ", "approved": "ಅನುಮೋದಿಸಲಾಗಿದೆ",
           "needs_document": "ದಾಖಲೆ ಬೇಕು", "rejected": "ತಿರಸ್ಕರಿಸಲಾಗಿದೆ"},
    "ml": {"received": "ലഭിച്ചു", "under_review": "പരിശോധനയിൽ", "approved": "അംഗീകരിച്ചു",
           "needs_document": "രേഖ വേണം", "rejected": "നിരസിച്ചു"},
    "en": {"received": "received", "under_review": "under review", "approved": "approved",
           "needs_document": "needs a document", "rejected": "not approved"},
    "hi-Latn": {"received": "mil gaya", "under_review": "jaanch mein", "approved": "manzoor",
                "needs_document": "document chahiye", "rejected": "namanzoor"},
    "ta-Latn": {"received": "kidaithadhu", "under_review": "parisheelanaiyil", "approved": "ettrukkollappattadhu",
                "needs_document": "aavanam thevai", "rejected": "nirakarikkappattadhu"},
}

_STATUS = {
    "hi": "Bolo: {org} आवेदन {ref}: {word}.",
    "ta": "Bolo: {org} விண்ணப்பம் {ref}: {word}.",
    "te": "Bolo: {org} దరఖాస్తు {ref}: {word}.",
    "kn": "Bolo: {org} ಅರ್ಜಿ {ref}: {word}.",
    "ml": "Bolo: {org} അപേക്ഷ {ref}: {word}.",
    "en": "Bolo: {org} application {ref}: {word}.",
    "hi-Latn": "Bolo: {org} application {ref}: {word}.",
    "ta-Latn": "Bolo: {org} vinnappam {ref}: {word}.",
}

_DELETED = {
    "hi": "Bolo: आपकी जानकारी मिटा दी गई है।",
    "ta": "Bolo: உங்கள் தகவல்கள் நீக்கப்பட்டன.",
    "te": "Bolo: మీ వివరాలు తొలగించబడ్డాయి.",
    "kn": "Bolo: ನಿಮ್ಮ ಮಾಹಿತಿ ಅಳಿಸಲಾಗಿದೆ.",
    "ml": "Bolo: നിങ്ങളുടെ വിവരങ്ങൾ മായ്ച്ചു.",
    "en": "Bolo: Your details were deleted.",
    "hi-Latn": "Bolo: Aapki jaankari mita di gayi hai.",
    "ta-Latn": "Bolo: Ungal thagavalgal neekkappattana.",
}


def status_word(lang: str | None, status: str) -> str:
    return _STATUS_WORD[lang_key(lang)].get(status, status)


def _clip(s: str, n: int) -> str:
    s = " ".join((s or "").split())
    return s if len(s) <= n else s[: n - 1].rstrip() + "…"


def status_text(lang: str | None, org: str, ref: str | None, status: str, reason: str | None = None) -> str:
    k = lang_key(lang)
    text = _STATUS[k].format(org=_clip(org, 16), ref=ref or "", word=status_word(k, status))
    if reason:
        text = text[:-1] + f": {_clip(reason, 24)}."
    return with_fraud_line(text, k)


def delete_code_text(lang: str | None, code: str) -> str:
    """Code read back on the call to delete the applicant's data."""
    return code_text(lang, code)


def deleted_text(lang: str | None) -> str:
    return with_fraud_line(_DELETED[lang_key(lang)], lang)
