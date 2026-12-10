"""Reading a complaint page into the formatted report: the rules in English, Hindi and Kannada (native digits, month
names, letter layout), field confidence from OCR words, PDF originals sealed and revealed, and the optional Google
Cloud Vision reader (its network call replaced here; nothing leaves the machine in tests)."""
import base64

import pytest

from app import ocr
from app.demo import CHILD
from app.extract import extract
from tests.helpers import sql

EN = """To,
The Station House Officer,
Hebbal Police Station, Bengaluru.

Date: 08/03/2026

Respected Sir/Madam,

I, Ananya Gowda, aged 15, am writing this complaint. My father's name is Ramesh Gowda and my mother's name is
Sunitha Gowda. I study at Government High School, Jayanagar. I live at No. 14, 2nd Main Road, Jayanagar, Bengaluru - 560041.

On March 5, 2026, at about 6 pm, I was standing near the bus stop in Hebbal when a man followed me and tried to pull
my hand. The man was about 30 years old, tall, with a beard and a red shirt.

Yours faithfully,
Ananya Gowda
"""

HI = """सेवा में,
थाना प्रभारी,
जनकपुरी थाना, दिल्ली।

दिनांक: ०८.०३.२०२६

महोदय,

मैं प्रिया शर्मा, उम्र १७ साल, आपको यह शिकायत लिख रही हूँ। मेरे पिता सुरेश शर्मा और मेरी माँ कमला शर्मा हैं।
मैं राजकीय कन्या इंटर कॉलेज की छात्रा हूँ। मैं मकान नंबर ४५, ब्लॉक सी, जनकपुरी, दिल्ली में रहती हूँ। पिन ११००५८।

५ मार्च २०२६ को शाम ६ बजे मैं जनकपुरी में मेट्रो स्टेशन के पास थी, तब एक आदमी ने मेरा पीछा किया।
वह आदमी करीब 40 साल का, नाटा और गंजा, नीली वर्दी में था।

भवदीया,
प्रिया शर्मा
"""

KN = """ಇವರಿಗೆ,
ಠಾಣಾಧಿಕಾರಿಗಳು,
ಹೆಬ್ಬಾಳ ಪೊಲೀಸ್ ಠಾಣೆ, ಬೆಂಗಳೂರು.

ದಿನಾಂಕ: ೦೮.೦೩.೨೦೨೬

ಮಾನ್ಯರೇ,

ನನ್ನ ಹೆಸರು ಸ್ಪಂದನಾ ಹೆಗಡೆ. ನನಗೆ ೧೬ ವರ್ಷ.
ನನ್ನ ತ೦ದೆಯ ಹೆಸರು ಸುರೇಶ್ ಹೆಗಡೆ ಮತ್ತು ತಾಯಿಯ ಹೆಸರು ಗೀತಾ ಹೆಗಡೆ.
ನಾನು ಕೇಂದ್ರೀಯ ವಿದ್ಯಾಲಯದಲ್ಲಿ ಓದುತ್ತಿದ್ದೇನೆ.
ನನ್ನ ವಿಳಾಸ: ನಂ. 7, 5ನೇ ಅಡ್ಡ ರಸ್ತೆ, ಮಲ್ಲೇಶ್ವರಂ, ಬೆಂಗಳೂರು - 560003.

ಮಾರ್ಚ್ 5, 2026 ರಂದು ಸಂಜೆ ನಾನು ಹೆಬ್ಬಾಳದಲ್ಲಿ ಬಸ್ ನಿಲ್ದಾಣದ ಬಳಿ ಇದ್ದಾಗ ಒಬ್ಬ ವ್ಯಕ್ತಿ ನನ್ನನ್ನು ಹಿಂಬಾಲಿಸಿದ.
ಆ ವ್ಯಕ್ತಿ ಸುಮಾರು 30 ವರ್ಷದವನು, ಎತ್ತರವಾಗಿದ್ದ.

ಇಂತಿ ನಿಮ್ಮ ವಿಶ್ವಾಸಿ,
ಸ್ಪಂದನಾ ಹೆಗಡೆ
"""

# Smallest valid one-page PDF (synthetic, no content).
PDF = (b"%PDF-1.4\n1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj 2 0 obj<</Type/Pages/Kids[3 0 R]/Count 1>>endobj "
       b"3 0 obj<</Type/Page/Parent 2 0 R/MediaBox[0 0 595 842]>>endobj\ntrailer<</Root 1 0 R>>\n%%EOF\n")
PDF_URL = "data:application/pdf;base64," + base64.b64encode(PDF).decode()


def test_english_letter_fills_the_formatted_report():
    r = extract(EN)
    assert r["language"] == "en"
    assert r["identity"] == {"name": "Ananya Gowda", "age": "15", "father_name": "Ramesh Gowda", "mother_name": "Sunitha Gowda",
                             "school_or_workplace": "Government High School, Jayanagar", "address": "No. 14, 2nd Main Road, Jayanagar, Bengaluru",
                             "pincode": "560041"}
    assert r["incident"]["date"] == "2026-03-05"  # month-first date, and not the letter's own date in the header
    assert (r["incident"]["place"], r["incident"]["locality"]) == ("bus stop", "Hebbal")
    assert r["accused"].startswith("about 30 years old, tall")
    assert r["narrative"].startswith("I, Ananya Gowda") and "Yours faithfully" not in r["narrative"] and "Station House" not in r["narrative"]


def test_hindi_letter_with_devanagari_digits():
    r = extract(HI)
    assert r["language"] == "hi"
    i = r["identity"]
    assert (i["name"], i["age"], i["father_name"], i["mother_name"]) == ("प्रिया शर्मा", "17", "सुरेश शर्मा", "कमला शर्मा")
    assert i["school_or_workplace"] == "राजकीय कन्या इंटर कॉलेज"  # a Hindi school name (a gap before)
    assert i["address"] == "मकान नंबर 45, ब्लॉक सी, जनकपुरी, दिल्ली" and i["pincode"] == "110058"
    assert r["incident"]["date"] == "2026-03-05"
    assert (r["incident"]["place"], r["incident"]["locality"]) == ("मेट्रो स्टेशन", "जनकपुरी")
    assert r["accused"] == "करीब 40 साल का, नाटा और गंजा, नीली वर्दी में"


def test_kannada_letter_with_kannada_digits_and_case_endings():
    r = extract(KN)
    assert r["language"] == "kn"
    i = r["identity"]
    assert (i["name"], i["age"]) == ("ಸ್ಪಂದನಾ ಹೆಗಡೆ", "16")
    # Kannada relatives' names (a gap before), even with the anusvara read as the look-alike zero "೦"
    assert (i["father_name"], i["mother_name"]) == ("ಸುರೇಶ್ ಹೆಗಡೆ", "ಗೀತಾ ಹೆಗಡೆ")
    assert i["school_or_workplace"] == "ಕೇಂದ್ರೀಯ ವಿದ್ಯಾಲಯ"  # "ವಿದ್ಯಾಲಯದಲ್ಲಿ" back to the plain name
    assert i["address"] == "ನಂ. 7, 5ನೇ ಅಡ್ಡ ರಸ್ತೆ, ಮಲ್ಲೇಶ್ವರಂ, ಬೆಂಗಳೂರು" and i["pincode"] == "560003"
    assert r["incident"]["date"] == "2026-03-05"
    assert (r["incident"]["place"], r["incident"]["locality"]) == ("ಬಸ್ ನಿಲ್ದಾಣ", "ಹೆಬ್ಬಾಳ")
    assert r["accused"] == "ಸುಮಾರು 30 ವರ್ಷದವನು, ಎತ್ತರವಾಗಿದ್ದ"


@pytest.mark.parametrize("text, want", [
    ("On 5th March 2026 I was near the gate.", "2026-03-05"),
    ("२६ जनवरी २०२६ को यह हुआ।", "2026-01-26"),
    ("೧೨ ಫೆಬ್ರವರಿ ೨೦೨೬ ರಂದು ಇದು ನಡೆಯಿತು.", "2026-02-12"),
    ("It happened on 14/02/2026 in the evening.", "2026-02-14"),
])
def test_dates_in_all_three_languages(text, want):
    assert extract(text)["incident"]["date"] == want


def test_low_confidence_words_flag_their_fields():
    words = [{"t": w, "c": 95} for w in EN.split()]
    words = [{"t": w["t"], "c": 40} if w["t"].startswith("Ramesh") else w for w in words]
    r = extract(EN, words)
    assert r["confidence"]["name"] == 95 and r["confidence"]["father_name"] == 40
    assert r["low_confidence"] == ["father_name"]


def test_extract_endpoint_takes_ocr_words_and_returns_the_report_fields(kv):
    s = kv.survivor()
    r = kv.post("/survivor/extract", {"text": KN, "words": [{"t": "ಸುರೇಶ್", "c": 31}]}, s, expect=200).json()
    assert r["identity"]["father_name"] == "ಸುರೇಶ್ ಹೆಗಡೆ" and r["low_confidence"] == ["father_name"]
    assert r["accused"] and r["incident"]["place"] == "ಬಸ್ ನಿಲ್ದಾಣ" and r["narrative"]
    kv.post("/survivor/extract", {"text": KN, "words": [{"t": "x", "c": 140}]}, s, expect=422)


def test_a_pdf_original_is_sealed_in_the_vault_and_revealed_under_watermark(kv):
    s = kv.survivor()
    case = kv.post("/survivor/complaints", {**CHILD, "scan_image": PDF_URL}, s, expect=201).json()["id"]
    assert sql("SELECT mime FROM vault_files WHERE case_id = ? AND kind = 'original_scan'", (case,))[0]["mime"] == "application/pdf"
    officer = kv.staff("kavitha.rao")
    kv.post(f"/police/cases/{case}/accept", {}, officer, expect=200)
    rv = kv.post(f"/police/cases/{case}/reveals", {"field": "original_scan", "task": "record_statement",
                                                   "reason": "Need to read her handwritten page"}, officer, expect=201).json()
    if rv["status"] != "approved":
        kv.post(f"/police/reveals/{rv['id']}/decide", {"approve": True}, kv.staff("prakash.reddy"), expect=200)
    out = kv.get(f"/police/reveals/{rv['id']}/value", officer, expect=200).json()
    assert out["data_url"] == PDF_URL and "KA-4412" in out["watermark"]


def test_a_file_that_only_claims_to_be_a_pdf_is_refused(kv):
    fake = "data:application/pdf;base64," + base64.b64encode(b"<html>not a pdf</html>").decode()
    kv.post("/survivor/complaints", {**CHILD, "scan_image": fake}, kv.survivor(), expect=400)


def test_server_reading_is_off_unless_switched_on(kv):
    s = kv.survivor()
    assert kv.get("/survivor/ocr", s, expect=200).json() == {"server": False, "provider": None}
    kv.post("/survivor/ocr", {"image": "data:image/png;base64,iVBORw0KGgo=", "consent": True}, s, expect=404)


@pytest.fixture
def google(monkeypatch):
    monkeypatch.setattr(ocr, "OCR_PROVIDER", "google")
    monkeypatch.setattr(ocr, "GOOGLE_VISION_API_KEY", "test-key-not-real")
    sent = []

    def fake_post(url, payload):
        sent.append((url, payload))
        return {"responses": [{"fullTextAnnotation": {"text": "ನನ್ನ ಹೆಸರು ಸ್ಪಂದನಾ ಹೆಗಡೆ.", "pages": [{"blocks": [{"paragraphs": [{"words": [
            {"confidence": 0.93, "symbols": [{"text": "ನನ್ನ"}]}, {"confidence": 0.41, "symbols": [{"text": "ಹೆಸರು"}]}]}]}]}]}}]}
    monkeypatch.setattr(ocr, "_post", fake_post)
    ocr._uses.clear()
    return sent


def test_google_reader_needs_consent_and_returns_words_with_confidence(kv, google):
    s = kv.survivor()
    img = "data:image/png;base64," + base64.b64encode(b"\x89PNG\r\n\x1a\nsynthetic").decode()
    assert kv.get("/survivor/ocr", s).json() == {"server": True, "provider": "Google Cloud Vision"}
    kv.post("/survivor/ocr", {"image": img, "consent": False}, s, expect=400)
    assert google == []  # nothing sent without her consent
    out = kv.post("/survivor/ocr", {"image": img, "consent": True}, s, expect=200).json()
    assert out["text"].startswith("ನನ್ನ ಹೆಸರು") and out["words"] == [{"t": "ನನ್ನ", "c": 93}, {"t": "ಹೆಸರು", "c": 41}]
    url, payload = google[0]
    assert payload["requests"][0]["imageContext"]["languageHints"] == ["kn", "hi", "en"]
    assert payload["requests"][0]["features"] == [{"type": "DOCUMENT_TEXT_DETECTION"}]
    logged = sql("SELECT detail FROM audit_log WHERE action = 'server_ocr_used'")
    assert len(logged) == 1 and "ಸ್ಪಂದನಾ" not in logged[0]["detail"]  # audit without content
    kv.post("/survivor/ocr", {"image": PDF_URL, "consent": True}, s, expect=400)  # pages go one image at a time


def test_google_reader_is_rate_limited_per_person(kv, google, monkeypatch):
    monkeypatch.setattr(ocr, "OCR_SERVER_PAGES_PER_HOUR", 2)
    s = kv.survivor()
    img = "data:image/png;base64," + base64.b64encode(b"\x89PNG\r\n\x1a\nsynthetic").decode()
    for _ in range(2):
        kv.post("/survivor/ocr", {"image": img, "consent": True}, s, expect=200)
    kv.post("/survivor/ocr", {"image": img, "consent": True}, s, expect=429)


def test_google_failure_is_reported_without_crashing(kv, google, monkeypatch):
    def down(url, payload):
        raise TimeoutError
    monkeypatch.setattr(ocr, "_post", down)
    img = "data:image/png;base64," + base64.b64encode(b"\x89PNG\r\n\x1a\nsynthetic").decode()
    r = kv.post("/survivor/ocr", {"image": img, "consent": True}, kv.survivor(), expect=502).json()
    assert "reader on this device" in r["detail"]
