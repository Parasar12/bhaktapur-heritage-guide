"""The languages of the site, and the words shown in them.

APP_LANGUAGES have a file in translations/ with every button, message and place in that language.
To add one: copy translations/fr.json, translate the right-hand sides, and add a line below.

With one of the MORE_LANGUAGES the buttons stay in English, but the AI answers in that language.
"""
import json
import unicodedata

# code: (the name as its speakers write it, the English name we also give the AI)
APP_LANGUAGES = {
    "en": ("English", "English"),
    "ne": ("नेपाली", "Nepali"),
    "hi": ("हिन्दी", "Hindi"),
    "bn": ("বাংলা", "Bengali"),
    "zh": ("中文", "Simplified Chinese"),
    "ja": ("日本語", "Japanese"),
    "ko": ("한국어", "Korean"),
    "th": ("ไทย", "Thai"),
    "fr": ("Français", "French"),
    "de": ("Deutsch", "German"),
    "es": ("Español", "Spanish"),
    "it": ("Italiano", "Italian"),
    "pt": ("Português", "Portuguese"),
    "ru": ("Русский", "Russian"),
    "ar": ("العربية", "Arabic"),
}

MORE_LANGUAGES = {
    "af": ("Afrikaans", "Afrikaans"),
    "sq": ("Shqip", "Albanian"),
    "am": ("አማርኛ", "Amharic"),
    "hy": ("Հայերեն", "Armenian"),
    "az": ("Azərbaycanca", "Azerbaijani"),
    "eu": ("Euskara", "Basque"),
    "bg": ("Български", "Bulgarian"),
    "my": ("မြန်မာ", "Burmese"),
    "ca": ("Català", "Catalan"),
    "zh-Hant": ("繁體中文", "Traditional Chinese"),
    "hr": ("Hrvatski", "Croatian"),
    "cs": ("Čeština", "Czech"),
    "da": ("Dansk", "Danish"),
    "nl": ("Nederlands", "Dutch"),
    "et": ("Eesti", "Estonian"),
    "fil": ("Filipino", "Filipino"),
    "fi": ("Suomi", "Finnish"),
    "ka": ("ქართული", "Georgian"),
    "el": ("Ελληνικά", "Greek"),
    "gu": ("ગુજરાતી", "Gujarati"),
    "he": ("עברית", "Hebrew"),
    "hu": ("Magyar", "Hungarian"),
    "is": ("Íslenska", "Icelandic"),
    "id": ("Bahasa Indonesia", "Indonesian"),
    "ga": ("Gaeilge", "Irish"),
    "kn": ("ಕನ್ನಡ", "Kannada"),
    "kk": ("Қазақша", "Kazakh"),
    "km": ("ខ្មែរ", "Khmer"),
    "lo": ("ລາວ", "Lao"),
    "lv": ("Latviešu", "Latvian"),
    "lt": ("Lietuvių", "Lithuanian"),
    "ms": ("Bahasa Melayu", "Malay"),
    "ml": ("മലയാളം", "Malayalam"),
    "mr": ("मराठी", "Marathi"),
    "mn": ("Монгол", "Mongolian"),
    "no": ("Norsk", "Norwegian"),
    "fa": ("فارسی", "Persian"),
    "pl": ("Polski", "Polish"),
    "pa": ("ਪੰਜਾਬੀ", "Punjabi"),
    "ro": ("Română", "Romanian"),
    "sr": ("Српски", "Serbian"),
    "si": ("සිංහල", "Sinhala"),
    "sk": ("Slovenčina", "Slovak"),
    "sl": ("Slovenščina", "Slovenian"),
    "sw": ("Kiswahili", "Swahili"),
    "sv": ("Svenska", "Swedish"),
    "ta": ("தமிழ்", "Tamil"),
    "te": ("తెలుగు", "Telugu"),
    "tr": ("Türkçe", "Turkish"),
    "uk": ("Українська", "Ukrainian"),
    "ur": ("اردو", "Urdu"),
    "uz": ("Oʻzbekcha", "Uzbek"),
    "vi": ("Tiếng Việt", "Vietnamese"),
}

LANGUAGES = APP_LANGUAGES | MORE_LANGUAGES


def label(code):
    """What a list of languages shows, e.g. "Français (French)"."""
    own_name, english_name = LANGUAGES[code]
    return own_name if own_name == english_name else f"{own_name} ({english_name})"


def app_language_for(locale):
    """The language of a browser, e.g. "fr-CA" gives "fr". None if the site isn't translated into it."""
    code = (locale or "").replace("_", "-").split("-")[0].lower()
    return code if code in APP_LANGUAGES else None


def load_translation(code):
    """Everything in translations/<code>.json. Anything it doesn't have is shown in English."""
    with open("translations/en.json", encoding="utf-8") as f:
        translation = json.load(f)
    if code in APP_LANGUAGES and code != "en":
        with open(f"translations/{code}.json", encoding="utf-8") as f:
            own = json.load(f)
        translation = {part: translation[part] | own.get(part, {}) for part in translation}
    return translation


def is_rtl(text):
    """Is this text read from right to left, like Arabic or Hebrew? The first letter decides."""
    for letter in text:
        direction = unicodedata.bidirectional(letter)
        if direction in ("L", "R", "AL"):
            return direction != "L"
    return False


def reply_rule(code, tapped):
    """Tell the AI which language to answer in.

    A question from a button is our own text, so its language says nothing about the visitor.
    """
    name = LANGUAGES[code][1]
    if tapped:
        return f"Reply in {name}."
    return (f"Reply in {name}, unless the visitor's new question is clearly written in another language. "
            "Then reply in the language of that question.")
