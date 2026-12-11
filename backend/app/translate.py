"""English translation of Hindi and Kannada complaints for officers, through Bhashini (the Government of India's
language service, ULCA pipeline API). Off unless TRANSLATION_PROVIDER=bhashini and the Bhashini user ID and API key
are set.

Only the version police already see is sent: her identity is replaced by tokens ([SURVIVOR_NAME], [PHONE], ...)
before anything leaves the server. Tokens are swapped for short markers the translator leaves alone and put back
afterwards; if a marker goes missing the officer is told to check the original wording. The translation is a reading
aid, shown labelled as machine translation next to the original, never the record.

Bhashini's documentation says its API keys are for proof-of-concept use; production use needs an agreement with the
Bhashini team.
"""
import json
import re
import threading
import time
import urllib.error
import urllib.request

from .config import BHASHINI_API_KEY, BHASHINI_CONFIG_URL, BHASHINI_PIPELINE_ID, BHASHINI_USER_ID, TRANSLATION_PROVIDER

CONFIG_URL = BHASHINI_CONFIG_URL
# Anything but Bhashini's own address (a local stand-in for reviews and tests) is named as such on the case sheet.
PROVIDER = "Bhashini" if "ulcacontrib.org" in CONFIG_URL or "bhashini.gov.in" in CONFIG_URL else "Bhashini stand-in"
LANGUAGES = {"hi": "Hindi", "kn": "Kannada"}
TIMEOUT = 30
CHUNK = 450              # characters per piece sent; sentences are kept whole where possible
CONFIG_TTL = 3600        # seconds a pipeline config (service id, endpoint, key) is reused
TOKEN_RE = re.compile(r"\[[A-Z_]+(?:_\d+)?\]")

_lock = threading.Lock()
_configs: dict[str, tuple[float, dict]] = {}


class TranslationUnavailable(RuntimeError):
    pass


def enabled() -> bool:
    return TRANSLATION_PROVIDER == "bhashini" and bool(BHASHINI_USER_ID and BHASHINI_API_KEY)


def _post(url: str, payload: dict, headers: dict) -> dict:
    """The one network call (replaced in tests)."""
    req = urllib.request.Request(url, data=json.dumps(payload).encode(), method="POST",
                                 headers={"Content-Type": "application/json", **headers})
    with urllib.request.urlopen(req, timeout=TIMEOUT) as res:
        return json.loads(res.read())


def _pipeline(source: str) -> dict:
    """Service id, compute URL and inference key for source -> English, cached for an hour."""
    with _lock:
        hit = _configs.get(source)
        if hit and time.monotonic() - hit[0] < CONFIG_TTL:
            return hit[1]
    data = _post(CONFIG_URL, {
        "pipelineTasks": [{"taskType": "translation", "config": {"language": {"sourceLanguage": source, "targetLanguage": "en"}}}],
        "pipelineRequestConfig": {"pipelineId": BHASHINI_PIPELINE_ID},
    }, {"userID": BHASHINI_USER_ID, "ulcaApiKey": BHASHINI_API_KEY})
    task = next(t for t in data["pipelineResponseConfig"] if t.get("taskType") == "translation")
    service = next(c["serviceId"] for c in task["config"]
                   if c["language"]["sourceLanguage"] == source and c["language"].get("targetLanguage", "en") == "en")
    endpoint = data["pipelineInferenceAPIEndPoint"]
    cfg = {"service": service, "url": endpoint["callbackUrl"],
           "header": {endpoint["inferenceApiKey"]["name"]: endpoint["inferenceApiKey"]["value"]}}
    with _lock:
        _configs[source] = (time.monotonic(), cfg)
    return cfg


def _pieces(text: str) -> list[str]:
    """Paragraphs, split further at sentence ends when long. Joined back with the same breaks."""
    out = []
    for para in text.split("\n"):
        if len(para) <= CHUNK:
            out.append(para)
            continue
        piece = ""
        for sentence in re.split(r"(?<=[.।!?])\s+", para):
            if piece and len(piece) + len(sentence) > CHUNK:
                out.append(piece)
                piece = ""
            piece = f"{piece} {sentence}".strip()
        out.append(piece)
    return out


def _protect(text: str, found: dict[str, str]) -> str:
    """Tokens -> markers ("KVT1Q"); `found` (marker -> token) is shared by all texts of one request."""
    def swap(m: re.Match) -> str:
        key = next((k for k, v in found.items() if v == m.group(0)), None) or f"KVT{len(found) + 1}Q"
        found[key] = m.group(0)
        return key
    return TOKEN_RE.sub(swap, text)


def translate(texts: dict[str, str | None], source: str) -> dict:
    """{name: English} for each non-empty text, plus "complete": False if any identity token was lost."""
    if not enabled():
        raise TranslationUnavailable("Translation is not switched on.")
    if source not in LANGUAGES:
        raise TranslationUnavailable("Only Hindi and Kannada complaints are translated.")
    names = [k for k, v in texts.items() if v and v.strip()]
    pieces, owners, tokens, sent_markers = [], [], {}, {}
    for name in names:
        protected = _protect(texts[name], tokens)
        sent_markers[name] = set(re.findall(r"KVT\d+Q", protected))
        for p in _pieces(protected):
            pieces.append(p)
            owners.append(name)
    try:
        cfg = _pipeline(source)
        sendable = [p for p in pieces if p.strip()]
        data = _post(cfg["url"], {
            "pipelineTasks": [{"taskType": "translation", "config": {
                "language": {"sourceLanguage": source, "targetLanguage": "en"}, "serviceId": cfg["service"]}}],
            "inputData": {"input": [{"source": p} for p in sendable]},
        }, cfg["header"])
        task = next(t for t in data["pipelineResponse"] if t.get("taskType") == "translation")
        targets = [o["target"] for o in task["output"]]
    except (urllib.error.URLError, TimeoutError, ValueError, KeyError, StopIteration, TypeError) as e:
        with _lock:
            _configs.pop(source, None)  # a stale endpoint or key is fetched again next time
        raise TranslationUnavailable("Bhashini could not be reached or did not answer. Try again later.") from e
    if len(targets) != len(sendable):
        raise TranslationUnavailable("Bhashini returned an incomplete translation. Try again later.")
    it = iter(targets)
    out: dict[str, list[str]] = {n: [] for n in names}
    for owner, p in zip(owners, pieces):
        out[owner].append(next(it) if p.strip() else "")
    result: dict = {}
    complete = True
    for name in names:
        english = "\n".join(out[name])
        if any(m not in english for m in sent_markers[name]):
            complete = False  # the translator dropped or changed a token: check the original wording
        for key, token in tokens.items():
            english = english.replace(key, token)
        result[name] = english
    result["complete"] = complete
    return result
