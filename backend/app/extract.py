"""Read a survivor's own complaint text (typed, or read from a photo, scan or PDF) and pull out the fields of the
formatted report, so she does not have to type them again. Works on English, Hindi and Kannada. She always checks and
corrects the result before sending.

How a letter is read:
- Devanagari (०-९) and Kannada (೦-೯) digits become 0-9; OCR's "|" for the Hindi full stop becomes "।".
- The letter is split at the salutation ("Respected Sir", "महोदय", "ಮಾನ್ಯರೇ") and the closing ("Yours faithfully",
  "भवदीया", "ಇಂತಿ"): the station's address and the letter's own date above it are not her details, the part between
  is her account, and the line after the closing is her signature.
- Her own details (name, age, parents, school or work, address, pin) are looked for in what she writes before the
  incident; the incident's date, place, locality and the accused's description in the incident itself.
- Kannada case endings are taken off ("ಹೆಬ್ಬಾಳದಲ್ಲಿ" -> "ಹೆಬ್ಬಾಳ", "ಕಾಲೇಜಿನಲ್ಲಿ" -> "ಕಾಲೇಜು").
- With OCR word confidences, each field gets the lowest confidence of the words it came from, so the form can say
  which fields to check.
"""
import re
from datetime import date

from .config import CASE_YEAR
from .intake import detect_language, self_named
from .redaction import PATTERNS, TRIMMED

LOW_CONFIDENCE = 70

DIGITS = str.maketrans("०१२३४५६७८९೦೧೨೩೪೫೬೭೮೯", "01234567890123456789")
MONTHS = {
    "january": 1, "february": 2, "march": 3, "april": 4, "may": 5, "june": 6, "july": 7, "august": 8, "september": 9,
    "october": 10, "november": 11, "december": 12, "jan": 1, "feb": 2, "mar": 3, "apr": 4, "jun": 6, "jul": 7, "aug": 8,
    "sep": 9, "sept": 9, "oct": 10, "nov": 11, "dec": 12,
    "जनवरी": 1, "फ़रवरी": 2, "फरवरी": 2, "मार्च": 3, "अप्रैल": 4, "अप्रेल": 4, "मई": 5, "जून": 6, "जुलाई": 7, "अगस्त": 8,
    "सितंबर": 9, "सितम्बर": 9, "अक्टूबर": 10, "अक्तूबर": 10, "नवंबर": 11, "नवम्बर": 11, "दिसंबर": 12, "दिसम्बर": 12,
    "ಜನವರಿ": 1, "ಫೆಬ್ರವರಿ": 2, "ಫೆಬ್ರುವರಿ": 2, "ಮಾರ್ಚ್": 3, "ಮಾರ್ಚ": 3, "ಏಪ್ರಿಲ್": 4, "ಮೇ": 5, "ಜೂನ್": 6, "ಜುಲೈ": 7,
    "ಆಗಸ್ಟ್": 8, "ಆಗಸ್ಟ": 8, "ಸೆಪ್ಟೆಂಬರ್": 9, "ಅಕ್ಟೋಬರ್": 10, "ನವೆಂಬರ್": 11, "ಡಿಸೆಂಬರ್": 12,
}
_MONTH_ALT = "|".join(re.escape(m) for m in sorted(MONTHS, key=len, reverse=True))
DAY_MONTH_RE = re.compile(rf"(?<!\d)(\d{{1,2}})(?:st|nd|rd|th)?\s+({_MONTH_ALT})\.?(?:,?\s+(\d{{4}}))?", re.IGNORECASE)
MONTH_DAY_RE = re.compile(rf"(?<![\wऀ-෿])({_MONTH_ALT})\.?\s+(\d{{1,2}})(?:st|nd|rd|th)?,?\s+(\d{{4}})", re.IGNORECASE)
NUM_DATE_RE = re.compile(r"(?<!\d)(\d{1,2})\s*[/.-]\s*(\d{1,2})\s*[/.-]\s*(\d{4})(?!\d)")
HEADER_DATE_LINE = re.compile(r"^\s*(?:Date|Dated|दिनांक|तारीख|ದಿನಾಂಕ)\s*[:\-–]?\s*[\d./\- ]+\s*$", re.I | re.M)

SALUTATION = re.compile(
    r"^[ \t]*(?:(?:Respected|Dear|Respectfully)\b[^\n]{0,30}?(?:Sir|Madam)\S*|(?:आदरणीय\s+|माननीय\s+)?महोदय(?:ा|/महोदया)?"
    r"|ಮಾನ್ಯರೇ|ಮಾನ್ಯ\s+\S+ರೇ|ಗೌರವಾನ್ವಿತ\s+\S+(?:\s+\S+)?)[ \t]*[,.।]?[ \t]*$", re.I | re.M)
CLOSING = re.compile(
    r"^[ \t]*(?:Yours\s+(?:faithfully|sincerely|truly|obediently)|भवदीया|भवदीय|प्रार्थिनी|आपकी\s+विश्वासी"
    r"|ಇಂತಿ(?:\s+ನಿಮ್ಮ|\s+ತಮ್ಮ)?(?:\s+ವಿಶ್ವಾಸಿ)?|ತಮ್ಮ\s+ವಿಶ್ವಾಸಿ|ನಿಮ್ಮ\s+ವಿಶ್ವಾಸಿ)[ \t]*[,.।]?[ \t]*$", re.I | re.M)

# Text until a full stop that ends a sentence; abbreviations with their own full stop stay inside.
# ...and so does a short word whose full stop is followed by a number ("No. 14", or "ನಂ. 7" misread by OCR).
_ABBR = r"(?:(?:St|No|Govt|Dr|Mt|Sri|Smt|Shri|Mr|Mrs|Ms|Pvt|ನಂ|ಶ್ರೀ)\.|[^\s.]{1,4}\.(?=\s*\d))"
SENT = rf"((?:{_ABBR}|[^.\n।])+?)"
HI_IN = r"([^।\n]+?)"                       # inside one Hindi sentence
KN_IN = rf"((?:{_ABBR}|[^.\n])+?)"          # inside one Kannada sentence ("ನಂ." stays inside)
END = r"\s*(?:[.।](?:\s|$)|\n|$)"

STOP = {"है", "हैं", "था", "थी", "और", "का", "की", "के", "ने", "को", "से", "में", "मैं", "पर", "शाम", "सुबह", "रात", "दोपहर",
        "जब", "तब", "एक", "मेरे", "मेरी", "ಅವರ", "ಅವರು", "ಅವರಿಗೆ", "ಜೊತೆ", "ಮತ್ತು", "ನಾನು", "ಸಂಜೆ", "ಬೆಳಿಗ್ಗೆ", "ರಾತ್ರಿ",
        "is", "was", "and", "the", "my"}

AGE_RES = [
    re.compile(r"\b(?:I am|I'm|aged|age)\s*:?\s*(\d{1,2})\b", re.IGNORECASE),
    re.compile(r"\b(\d{1,2})\s*(?:years?|yrs?)\s*old\b", re.IGNORECASE),
    re.compile(r"(?:उम्र|आयु)\s*:?\s*(\d{1,2})"),
    re.compile(r"ನನಗೆ\s*(\d{1,2})\s*ವರ್ಷ"),
    re.compile(r"ವಯಸ್ಸು\s*:?\s*(\d{1,2})"),
]
NAME_RES = [
    re.compile(r"\bI,\s+([A-Z][a-z]+(?:\s[A-Z][a-z]+){0,2}),"),
    re.compile(r"मैं\s+([^\s,।]+(?:\s[^\s,।]+)?),\s*(?:उम्र|आयु)"),
    re.compile(r"ನಾನು\s+([^\s,.]+(?:\s[^\s,.]+)?),\s*ವಯಸ್ಸು"),
]
EN_NAME = r"((?:Mr\.?\s+|Mrs\.?\s+|Smt\.?\s+|Shri\s+|Sri\s+)?[A-Z][a-z]+(?:\s[A-Z][a-z]+)?)"
PARENTS_BOTH = [
    re.compile(rf"\b(?:daughter|D/o)\.?\s+(?:of\s+)?{EN_NAME}\s+and\s+{EN_NAME}"),
    re.compile(rf"मैं\s+{HI_IN}\s+और\s+{HI_IN}\s+की\s+(?:बेटी|पुत्री)"),
    re.compile(rf"ನಾನು\s+{KN_IN}\s+ಮತ್ತು\s+{KN_IN}\s+(?:ಅವರ\s+)?ಮಗಳು"),
]
RELATIVES = {
    "father_name": [
        re.compile(rf"\b[Ff]ather(?:'s name)?\s*(?:is|:|,|-)?\s*{EN_NAME}"),
        re.compile(rf"\b(?:D/o|daughter of)\.?\s+{EN_NAME}"),
        re.compile(r"पिता\s+(?:का\s+नाम\s+|जी\s+)?(?:श्री\s+)?([^\s।,]+(?:\s[^\s।,]+)?)"),
        re.compile(r"ತಂದೆ(?:ಯ\s+ಹೆಸರು)?\s+(?:ಶ್ರೀ\s+)?([^\s,.]+(?:\s[^\s,.]+)?)"),
    ],
    "mother_name": [
        re.compile(rf"\b[Mm]other(?:'s name)?\s*(?:is|:|,|-)?\s*{EN_NAME}"),
        re.compile(r"(?:माता|माँ|मां)\s+(?:का\s+नाम\s+|जी\s+)?(?:श्रीमती\s+)?([^\s।,]+(?:\s[^\s।,]+)?)"),
        re.compile(r"ತಾಯಿ(?:ಯ\s+ಹೆಸರು)?\s+(?:ಶ್ರೀಮತಿ\s+)?([^\s,.]+(?:\s[^\s,.]+)?)"),
    ],
}
SCHOOL_RES = [
    re.compile(rf"\bI\s+(?:study|studied|am studying|go to|attend)\s+(?:in|at)?\s*{SENT}{END}"),
    re.compile(rf"\bI am a student (?:of|at|in)\s+{SENT}{END}"),
    re.compile(rf"\bI\s+(?:work|am working|am employed)\s+(?:at|in|with)\s+{SENT}{END}"),
    re.compile(rf"मैं\s+{HI_IN}\s+(?:में|की)\s+(?:कक्षा\s+\d+\s+में\s+)?(?:पढ़?़?ती|पढ़ती|पढ़ाई|छात्रा|काम\s+करती|नौकरी\s+करती)"),
    re.compile(rf"ನಾನು\s+{KN_IN}\s+(?:\d+ನೇ\s+ತರಗತಿಯಲ್ಲಿ\s+)?(?:ಓದು|ಕೆಲಸ|ಕಲಿಯು)"),
]
SCHOOL_WORDS = re.compile(r"(?:[A-Z][\w.'-]*\s+){1,4}(?:Vidyalaya|Vidya Mandir|Vidyapeeth|Convent|Academy|Institute)\b"
                          r"|(?:[^\s।,]+\s){1,3}(?:विद्या मंदिर|इंटर कॉलेज|गारमेंट्स|कंपनी|फैक्ट्री)"
                          r"|(?:[^\s,.]+\s){0,3}[^\s,.]*(?:ಶಾಲೆ|ವಿದ್ಯಾಲಯ|ಕಾಲೇಜು|ಗಾರ್ಮೆಂಟ್ಸ್|ಕಂಪನಿ|ಆಸ್ಪತ್ರೆ)")
ADDRESS_RES = [
    re.compile(rf"\bI\s+(?:live|am living|reside|am residing|stay|am staying)\s+(?:at|in)\s+{SENT}{END}"),
    re.compile(rf"\b(?:[Mm]y\s+)?(?:residential\s+)?[Aa]ddress\s*(?:is|:|-|–)\s*{SENT}{END}"),
    re.compile(r"(?<![ऀ-ॿ])पता\s*(?:है)?\s*[:\-–]?\s*(.+?)(?:\s+है)?\s*(?:।|\n|$)"),
    re.compile(rf"मैं\s+{HI_IN}\s+में\s+रहती"),
    re.compile(rf"ವಿಳಾಸ\s*[:\-–]?\s*{SENT}{END}"),
    re.compile(rf"ನಾನು\s+{KN_IN}\s+(?:ಇಲ್ಲಿ\s+)?ವಾಸ"),
]
PIN_TAIL = re.compile(r"[\s,–-]*(?:PIN(?:\s*code)?|Pin(?:\s*code)?|पिन(?:\s*कोड)?|ಪಿನ್(?:\s*ಕೋಡ್)?)?\s*[:\-–]?\s*\d{6}\s*$", re.I)
PIN_RE = re.compile(r"(?<![\d-])[1-9]\d{5}(?![\d-])")
ACCUSED_RES = [
    re.compile(r"\b(?:The|That)\s+(?:man|person|accused|boy)\s+(?:was|is|looked|looks)\s+(.+?)\.(?:\s|$)"),
    re.compile(r"\bHe\s+(?:was|is|looked|looks)\s+((?:about|around|approximately|nearly|roughly|a|an|tall|short|thin|fat|heavy|young|old)\b.+?)\.(?:\s|$)"),
    re.compile(r"(?:वह|उस)\s+(?:आदमी|व्यक्ति|लड़का|लडका)\s+(.+?)\s+(?:था|है)\s*।"),
    re.compile(r"आरोपी\s+(.+?)\s+(?:था|है)\s*।"),
    re.compile(r"ಆ\s+(?:ವ್ಯಕ್ತಿ|ಮನುಷ್ಯ|ಹುಡುಗ)\s+(.+?)\.(?:\s|$)"),
    re.compile(r"ಆರೋಪಿ\s+(.+?)\.(?:\s|$)"),
]
EN_PLACE = re.compile(r"\b(?:near|at|outside|behind|opposite|in front of)\s+(?:the\s+)?([a-z][a-z' -]{1,30}?)(?:\s+in\s+|,\s*)([A-Z][\w-]+(?:\s[A-Z][\w-]+)?)")
HI_PLACE = re.compile(r"([^\s,।]+(?:\s[^\s,।]+)?)\s+के\s+(?:पास|सामने|पीछे|बाहर|नज़दीक|नजदीक)")
HI_LOCALITY = re.compile(r"([^\s,।]+(?:\s[^\s,।]+)?)\s+में(?=[\s,।])")
KN_PLACE = re.compile(r"([^\s,.]+(?:\s[^\s,.]+)?)\s+(?:ಬಳಿ|ಹತ್ತಿರ|ಎದುರು|ಹಿಂದೆ)")
KN_LOCATIVE = re.compile(r"([^\s,.]+?)(?:ದಲ್ಲಿ|ಯಲ್ಲಿ|‌?ನಲ್ಲಿ)(?=[\s,.]|$)")
EN_INCIDENT_HINT = re.compile(r"\b(?:near|outside|behind|opposite|in front of)\b", re.I)

# Letters are addressed to a station but rarely give a pin code for the incident; the city they name gives a
# starting pin to check.
CITY_PINS = [
    (("bengaluru", "bangalore", "ಬೆಂಗಳೂರು", "बेंगलुरु", "बैंगलोर"), "560001"),
    (("mysuru", "mysore", "ಮೈಸೂರು", "मैसूर"), "570001"),
    (("delhi", "दिल्ली", "ದೆಹಲಿ"), "110001"),
]


def normalise(text: str) -> str:
    # OCR writes the Kannada anusvara as the look-alike digit zero: after a letter or vowel sign it is the anusvara.
    text = re.sub(r"([\u0c95-\u0cb9\u0cbe-\u0ccc])\u0ce6", "\\1\u0c82", text or "")
    # Joiners are invisible spelling hints ("ಮಾರ್ಚ್‌"); OCR adds or drops them, so they never decide a match.
    text = text.translate(DIGITS).replace("\u200d", "").replace("\u200c", "").replace("\r", "")
    # OCR reads a capital I at the start of a sentence as 1 ("1 live at No. 21").
    text = re.sub(r"(^|[.!?]\s+|\n)1(?=\s+(?:live|study|work|am|was|attend|reside)\b)", r"\1I", text)
    text = re.sub(r"(^|[.!?]\s+|\n)1,(?=\s+[A-Z][a-z])", r"\1I,", text)  # "1, Ananya Gowda, aged 15"
    if re.search(r"[ऀ-ॿ]", text):
        text = re.sub(r"\s*\|\s*(?=\s|$)", "। ", text)  # OCR reads the Hindi full stop as "|"
    text = re.sub(r"[ \t]+", " ", text)
    return "\n".join(line.strip() for line in text.split("\n"))


def sections(text: str) -> dict:
    """Header (to the station), body (her account) and signature, split at the salutation and closing lines."""
    sal = SALUTATION.search(text)
    start = sal.end() if sal else 0
    close = CLOSING.search(text, start)
    body = text[start:close.start()] if close else text[start:]
    signature = None
    if close:
        for line in text[close.end():].split("\n"):
            line = line.strip(" ,.।")
            if line:
                if len(line.split()) <= 4 and not re.search(r"\d", line):
                    signature = line
                break
    return {"header": text[:start] if sal else "", "body": body.strip(), "signature": signature}


def _flat(text: str) -> str:
    """Lines joined, so a sentence broken across lines by OCR still matches; paragraph breaks kept."""
    return re.sub(r"(?<!\n)\n(?!\n)", " ", text)


def _clean(value: str | None) -> str | None:
    if not value:
        return None
    words = value.split()
    while words and words[0] in STOP:
        words.pop(0)
    while words and words[-1].strip(",.।") in STOP:
        words.pop()
    value = " ".join(words).strip(" ,.।:-–")
    return value or None


def _city_pin(text: str) -> str | None:
    clean = text.replace("‌", "").lower()
    for names, pin in CITY_PINS:
        if any(n in clean for n in names):
            return pin
    return None


def _first_by_kind(text: str, kind: str) -> str | None:
    """First school or place the redaction patterns recognise, as written."""
    found = []
    for k, rx in PATTERNS:
        if k == kind:
            found += [(m.start(), m.group(0)) for m in rx.finditer(text)]
    for k, rx, stop in TRIMMED:
        if k == kind:
            for m in rx.finditer(text):
                words = m.group(1).split()
                while words and words[0] in stop:
                    words.pop(0)
                if words:
                    found.append((m.start() + m.group(0).index(words[0]), " ".join(words) + " " + m.group(2)))
    if kind == "school":
        found += [(m.start(), m.group(0)) for m in SCHOOL_WORDS.finditer(text)]
    return min(found)[1].strip(" ,.") if found else None


# Kannada case endings on the last word: locative "in", genitive "of". The form wants the plain name.
KN_LOCATIVE_ENDINGS = [(re.compile(r"ಿನಲ್ಲಿ$"), "ು"), (re.compile(r"(?:ದಲ್ಲಿ|ಯಲ್ಲಿ|‌?ನಲ್ಲಿ)$"), "")]
KN_GENITIVE_ENDINGS = [(re.compile(r"ಿನ$"), "ು"), (re.compile(r"‌ನ$"), ""), (re.compile(r"(?<=[ಾ-ೌ])ಯ$|(?<=ೆ)ಯ$|(?<=ಿ)ಯ$"), ""),
                       (re.compile(r"(?<![ಾ-ೌ್])ದ$"), "")]
KN_ENDINGS = [(re.compile(r"ಶಾಲೆ(?:ಯ|ಯಲ್ಲಿ|ಗೆ|ಯಿಂದ)$"), "ಶಾಲೆ"), (re.compile(r"ಕಾಲೇಜ(?:ಿನ|ಿನಲ್ಲಿ|ಿಗೆ|ಿಂದ)$"), "ಕಾಲೇಜು")]


def _strip(value: str | None, endings) -> str | None:
    if not value:
        return value
    words = value.split()
    for rx, base in endings:
        new = rx.sub(base, words[-1])
        if new != words[-1]:
            words[-1] = new
            break
    return " ".join(words)


def _plain(name: str | None) -> str | None:
    for rx, base in KN_ENDINGS:
        name = rx.sub(base, name) if name else name
    return name


def _relative(text: str, field: str) -> str | None:
    for rx in RELATIVES[field]:
        m = rx.search(text)
        if m:
            value = _clean(m.group(1))
            if value:
                return value
    return None


def _dates(text: str) -> list[tuple[int, str]]:
    """(position, ISO date) for every date written in the text, skipping a header line that is only the letter date."""
    skip = [(m.start(), m.end()) for m in HEADER_DATE_LINE.finditer(text)]
    out = []

    def add(pos: int, y: int, mo: int, d: int) -> None:
        if any(a <= pos < b for a, b in skip):
            return
        try:
            out.append((pos, date(y, mo, d).isoformat()))
        except ValueError:
            pass

    for m in DAY_MONTH_RE.finditer(text):
        add(m.start(), int(m.group(3)) if m.group(3) else CASE_YEAR, MONTHS[m.group(2).lower()], int(m.group(1)))
    for m in MONTH_DAY_RE.finditer(text):
        add(m.start(), int(m.group(3)), MONTHS[m.group(1).lower()], int(m.group(2)))
    for m in NUM_DATE_RE.finditer(text):
        add(m.start(), int(m.group(3)), int(m.group(2)), int(m.group(1)))
    return sorted(out)


def _sentence_at(text: str, pos: int) -> tuple[int, str]:
    starts = [m.end() for m in re.finditer(r"(?<!\b(?:No|St|Dr|Mr|Ms))[.।!?](?=\s)|\n\n", text[:pos])]
    start = starts[-1] if starts else 0
    end = re.search(r"[.।!?](?=\s|$)|\n\n", text[pos:])
    return start, text[start:pos + (end.start() if end else len(text) - pos)]


def _incident_place(sentence: str, lang: str) -> tuple[str | None, str | None]:
    if lang == "en":
        m = EN_PLACE.search(sentence)
        return (_clean(m.group(1)), m.group(2)) if m else (None, None)
    if lang == "hi":
        place = HI_PLACE.search(sentence)
        loc = next((v for v in (_clean(m.group(1)) for m in HI_LOCALITY.finditer(sentence)) if v), None)
        return (_clean(place.group(1)) if place else None), loc
    place = KN_PLACE.search(sentence)
    value = None
    if place:
        words = [w for w in place.group(1).split() if not re.search(r"ಲ್ಲಿ$", w) and w not in STOP]
        value = _strip(" ".join(words), KN_GENITIVE_ENDINGS) if words else None
    loc = KN_LOCATIVE.search(sentence)
    return value, (loc.group(1) if loc else None)


def _tokens(text: str) -> list[str]:
    # Not \w: Python's \w stops at Indic vowel signs and viramas, splitting one Kannada word into many.
    return re.findall(r"[^\s,.।:;()'\"\-–/]+", text.replace("\u200c", "").lower())


def _word_confidence(words: list[dict] | None) -> dict[str, int]:
    conf: dict[str, int] = {}
    for w in words or []:
        for token in _tokens(normalise(str(w.get("t", "")))):
            c = int(w.get("c", 0))
            conf[token] = min(conf.get(token, 100), c)
    return conf


def _field_confidence(value: str, conf: dict[str, int]) -> int | None:
    tokens = [t for t in _tokens(value) if t in conf]
    return min(conf[t] for t in tokens) if tokens else None


def extract(text: str, words: list[dict] | None = None) -> dict:
    text = normalise(text)
    lang = detect_language(text)
    parts = sections(text)
    body = _flat(parts["body"]) or _flat(text)
    dates = _dates(body)
    if dates:
        sent_start, incident = _sentence_at(body, dates[0][0])
    else:
        hint = EN_INCIDENT_HINT.search(body) or re.search(r"के पास|ಬಳಿ", body)
        sent_start, incident = _sentence_at(body, hint.start()) if hint else (len(body), "")
    about = body[:sent_start] or body  # what she says about herself comes before the incident

    names = [n for rx in NAME_RES for m in [rx.search(about)] if m for n in [_clean(m.group(1))] if n] + self_named(about)
    age = next((m.group(1) for rx in AGE_RES for m in [rx.search(about)] if m), None)
    father, mother = _relative(about, "father_name"), _relative(about, "mother_name")
    for rx in PARENTS_BOTH:
        m = rx.search(about)
        if m:
            father, mother = _clean(m.group(1)), _clean(m.group(2))
            break
    school = next((v for rx in SCHOOL_RES for m in [rx.search(about)] if m for v in [_clean(m.group(1))] if v), None)
    if school and lang == "kn":
        school = _strip(school, KN_LOCATIVE_ENDINGS)
    school = _plain(school or _first_by_kind(about, "school"))
    address = next((v for rx in ADDRESS_RES for m in [rx.search(about)] if m for v in [_clean(m.group(1))] if v), None)
    pins = PIN_RE.findall(about) or PIN_RE.findall(body)
    if address:
        address = _clean(PIN_TAIL.sub("", address))
    place, locality = _incident_place(incident, lang)
    if not locality:
        locality = _first_by_kind(incident, "place")
    accused = next((v for rx in ACCUSED_RES for m in [rx.search(body)] if m for v in [m.group(1).strip(" ,.।")] if v), None)

    identity = {
        "name": names[0] if names else parts["signature"],
        "age": age,
        "father_name": father,
        "mother_name": mother,
        "school_or_workplace": school,
        "address": address,
        "pincode": pins[0] if pins else None,
    }
    incident_fields = {
        "date": dates[0][1] if dates else None,
        "locality": locality,
        "place": place,
        "pincode": pins[0] if pins else _city_pin(text),
    }
    found = [k for k, v in identity.items() if v] + [f"incident.{k}" for k, v in incident_fields.items() if v]
    if accused:
        found.append("accused")
    out = {"language": lang, "identity": identity, "incident": incident_fields, "accused": accused,
           "narrative": parts["body"].strip() or text.strip(), "found": found}
    if words:
        conf = _word_confidence(words)
        values = {**identity, **{f"incident.{k}": v for k, v in incident_fields.items()}, "accused": accused}
        scored = {k: c for k, v in values.items() if v for c in [_field_confidence(str(v), conf)] if c is not None}
        out["confidence"] = scored
        out["low_confidence"] = sorted(k for k, c in scored.items() if c < LOW_CONFIDENCE)
    return out
