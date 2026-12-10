"""Central settings for the Kavach API. Paths resolve from this file, not the working directory.
Deployment settings come from environment variables (see README, "Deploy", and docs/configuration.md).

Timers, retention periods and thresholds all come from the environment. DEMO_MODE switches the defaults to the short
demo windows; any variable set explicitly wins over both.
"""
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent


def _flag(*names: str, default: str = "0") -> bool:
    for name in names:
        value = os.environ.get(name)
        if value is not None:
            return value.strip().lower() in ("1", "true", "yes", "on")
    return default in ("1", "true")


def _int(name: str, demo: int, real: int) -> int:
    value = os.environ.get(name)
    return int(value) if value not in (None, "") else (demo if DEMO_MODE else real)


# Demo mode shows simulated OTP and two-factor codes on screen instead of sending them, offers the demo accounts,
# and uses short timers. KAVACH_DEMO_MODE is the older name and still works.
# Default: on for a local run with no database configured (as before), off as soon as DATABASE_URL is set.
DEMO_MODE = _flag("DEMO_MODE", "KAVACH_DEMO_MODE", default="0" if os.environ.get("DATABASE_URL") else "1")

# Storage. DATABASE_URL is what the API connects as (no table ownership; row-level security applies).
# MIGRATION_DATABASE_URL owns the tables and runs migrations; it defaults to DATABASE_URL.
_DEV_DB = "postgresql+psycopg://kavach_app:kavach_app_dev@localhost:5433/kavach"
_DEV_OWNER_DB = "postgresql+psycopg://kavach_owner:kavach_owner_dev@localhost:5433/kavach"


def _pg_url(url: str) -> str:
    # Hosts hand out postgres:// or postgresql:// URLs; SQLAlchemy needs the driver named.
    for prefix in ("postgres://", "postgresql://"):
        if url.startswith(prefix):
            return "postgresql+psycopg://" + url[len(prefix):]
    return url


DATABASE_URL = _pg_url(os.environ.get("DATABASE_URL") or (_DEV_DB if DEMO_MODE else ""))
MIGRATION_DATABASE_URL = _pg_url(os.environ.get("MIGRATION_DATABASE_URL") or (os.environ.get("DATABASE_URL") and DATABASE_URL)
                                 or (_DEV_OWNER_DB if DEMO_MODE else ""))

# Keys. In production they come only from the environment (base64 of 32 random bytes), never from disk: a persistent
# database is unreadable without the same keys after every redeploy. In demo mode, missing keys are created as files.
KEYS_DIR = Path(os.environ.get("KAVACH_KEYS_DIR", BASE_DIR / "keys"))  # demo fallback only; never committed

# The built web app, served by the API in production (one server). Absent in development, where Vite serves it.
FRONTEND_DIST = Path(os.environ.get("KAVACH_FRONTEND_DIST", BASE_DIR.parent / "frontend" / "dist"))

# Load the demo story on start-up when the database has no complaints. Demo mode only.
LOAD_DEMO_ON_START = DEMO_MODE and _flag("LOAD_DEMO", "KAVACH_LOAD_DEMO", default="0")
DEMO_STAFF_PASSWORD = "kavach@123"  # synthetic demo accounts only
DEMO_SURVIVOR_PHONE = "9000000001"  # synthetic number

STAFF_SESSION_HOURS = _int("STAFF_SESSION_HOURS", 8, 8)
SURVIVOR_SESSION_HOURS = _int("SURVIVOR_SESSION_HOURS", 1, 1)
OTP_TTL_SECONDS = _int("OTP_TTL_SECONDS", 300, 300)
OTP_MAX_ATTEMPTS = _int("OTP_MAX_ATTEMPTS", 5, 5)

CASE_YEAR = _int("CASE_YEAR", 2026, 2026)

# Demo: 2 minutes to accept, 60 seconds per reveal. Real deployment: 2 hours to accept, 30 minutes per reveal.
ACCEPT_WINDOW_SECONDS = _int("ACCEPT_WINDOW_SECONDS", 120, 7200)
REVEAL_SECONDS = _int("REVEAL_SECONDS", 60, 1800)
# The accept-deadline sweeper: how often it looks for overdue cases (0 = only when police screens load), and how long
# after the deadline a case moves to the next eligible officer on its own (0 = never; the supervisor decides).
SWEEP_INTERVAL_SECONDS = _int("SWEEP_INTERVAL_SECONDS", 5, 30)
AUTO_REASSIGN_AFTER_SECONDS = _int("AUTO_REASSIGN_AFTER_SECONDS", 0, 0)
# Camera evidence (a still and a short clip, captured only when a device is seen) is deleted after this many days
# unless the Cyber Cell holds it. Fractions are allowed (0.5 = 12 hours).
EVIDENCE_RETENTION_DAYS = float(os.environ.get("EVIDENCE_RETENTION_DAYS") or 30)

# Password hashing (argon2id). Lower only for tests.
ARGON2_MEMORY_KIB = _int("ARGON2_MEMORY_KIB", 65536, 65536)
ARGON2_TIME_COST = _int("ARGON2_TIME_COST", 3, 3)

# Accounts. Staff join through one-time invite links that the security admin creates.
INVITE_TTL_HOURS = _int("INVITE_TTL_HOURS", 72, 72)
# The first security admin: set BOOTSTRAP_TOKEN (a long random string), open <PUBLIC_URL>/invite/<token> once, then
# remove the variable. It works only while no security admin exists. `python -m app.accounts bootstrap` does the same
# from a shell.
BOOTSTRAP_TOKEN = os.environ.get("BOOTSTRAP_TOKEN", "").strip()
PUBLIC_URL = os.environ.get("PUBLIC_URL", "http://localhost:5173").rstrip("/")  # used to print invite links

# Passkeys (WebAuthn). The relying-party ID is the site's host name (no port, never an IP address); the origins are
# the exact addresses the app is opened at.
from urllib.parse import urlparse as _urlparse  # noqa: E402
WEBAUTHN_RP_ID = os.environ.get("WEBAUTHN_RP_ID", "").strip() or (_urlparse(PUBLIC_URL).hostname or "localhost")
WEBAUTHN_ORIGINS = [o.strip().rstrip("/") for o in os.environ.get("WEBAUTHN_ORIGINS", PUBLIC_URL).split(",") if o.strip()]

# Survivor sign-in codes go out by text message. "demo" shows the code on screen and works only in demo mode.
# Real providers (Twilio or MSG91) are not connected yet; see docs/configuration.md.
SMS_PROVIDER = os.environ.get("SMS_PROVIDER", "demo" if DEMO_MODE else "").strip().lower()
OTP_SENDS_PER_HOUR = _int("OTP_SENDS_PER_HOUR", 5, 5)  # per phone number: texts cost money and can be abused
# Optional server reading of complaint pages (handwriting). Off unless both are set; the image goes to Google.
OCR_PROVIDER = os.environ.get("OCR_PROVIDER", "").strip().lower()          # "google" or empty
GOOGLE_VISION_API_KEY = os.environ.get("GOOGLE_VISION_API_KEY", "").strip()
OCR_SERVER_PAGES_PER_HOUR = _int("OCR_SERVER_PAGES_PER_HOUR", 20, 20)
# Optional English translation of Hindi/Kannada complaints for officers, via Bhashini (de-identified text only).
TRANSLATION_PROVIDER = os.environ.get("TRANSLATION_PROVIDER", "").strip().lower()   # "bhashini" or empty
BHASHINI_USER_ID = os.environ.get("BHASHINI_USER_ID", "").strip()
BHASHINI_API_KEY = os.environ.get("BHASHINI_API_KEY", "").strip()
# Bhashini's MeitY translation pipeline; its docs give no id, so this is set from the ULCA portal if it differs.
BHASHINI_PIPELINE_ID = os.environ.get("BHASHINI_PIPELINE_ID", "64392f96daac500b55c543cd").strip()
BHASHINI_CONFIG_URL = os.environ.get("BHASHINI_CONFIG_URL", "https://meity-auth.ulcacontrib.org/ulca/apis/v0/model/getModelsPipeline").strip()
