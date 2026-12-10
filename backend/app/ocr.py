"""Optional server-side reading of a complaint page with Google Cloud Vision (better on handwriting than the on-device
reader). Off unless OCR_PROVIDER=google and GOOGLE_VISION_API_KEY are set. The person must tick a box that says the
page image goes to Google; each request carries that consent and is refused without it.

The image is sent to Google, read, and the text returned to her browser. Kavach keeps neither the image nor the text
from this step (her final complaint is stored as usual when she sends it). Each use is audit-logged without content,
and limited to OCR_SERVER_PAGES_PER_HOUR pages per person.
"""
import base64
import json
import threading
import time
import urllib.error
import urllib.request

from .config import GOOGLE_VISION_API_KEY, OCR_PROVIDER, OCR_SERVER_PAGES_PER_HOUR

VISION_URL = "https://vision.googleapis.com/v1/images:annotate"
LANGUAGE_HINTS = ["kn", "hi", "en"]
TIMEOUT = 30

_lock = threading.Lock()
_uses: dict[int, list[float]] = {}


class OcrUnavailable(RuntimeError):
    pass


def enabled() -> bool:
    return OCR_PROVIDER == "google" and bool(GOOGLE_VISION_API_KEY)


def info() -> dict:
    return {"server": enabled(), "provider": "Google Cloud Vision" if enabled() else None}


def allow(user_id: int) -> bool:
    """Pages per person per hour: the service costs money per page and could be used to read other documents."""
    now = time.monotonic()
    with _lock:
        recent = [t for t in _uses.get(user_id, []) if now - t < 3600]
        if len(recent) >= OCR_SERVER_PAGES_PER_HOUR:
            _uses[user_id] = recent
            return False
        _uses[user_id] = recent + [now]
        return True


def _post(url: str, payload: dict) -> dict:
    """The one network call (replaced in tests)."""
    req = urllib.request.Request(url, data=json.dumps(payload).encode(), headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=TIMEOUT) as res:
        return json.loads(res.read())


def words_of(annotation: dict) -> list[dict]:
    """Words with confidence 0-100, from Vision's page > block > paragraph > word > symbol tree."""
    out = []
    for page in annotation.get("pages", []):
        for block in page.get("blocks", []):
            for para in block.get("paragraphs", []):
                for word in para.get("words", []):
                    text = "".join(s.get("text", "") for s in word.get("symbols", []))
                    if text.strip():
                        out.append({"t": text, "c": round(100 * float(word.get("confidence", 0)))})
    return out


def read_with_google(image: bytes) -> dict:
    if not enabled():
        raise OcrUnavailable("Server reading is not switched on.")
    payload = {"requests": [{
        "image": {"content": base64.b64encode(image).decode()},
        "features": [{"type": "DOCUMENT_TEXT_DETECTION"}],
        "imageContext": {"languageHints": LANGUAGE_HINTS},
    }]}
    try:
        data = _post(f"{VISION_URL}?key={GOOGLE_VISION_API_KEY}", payload)
    except (urllib.error.URLError, TimeoutError, ValueError) as e:
        raise OcrUnavailable("The reading service could not be reached. Try again, or use the reader on this device.") from e
    res = (data.get("responses") or [{}])[0]
    if res.get("error"):
        raise OcrUnavailable("The reading service could not read this page.")
    annotation = res.get("fullTextAnnotation") or {}
    return {"text": annotation.get("text", ""), "words": words_of(annotation)}
