"""Sending survivor sign-in codes by text message.

One function, send_code(), with a provider chosen by SMS_PROVIDER:
  demo   the code is returned to the screen instead of being sent. Only allowed in demo mode.
  (none) sign-in by phone is switched off: the survivor is told to call the helpline.
Twilio and MSG91 adapters plug in here once a provider is chosen (India needs DLT-registered sender IDs and
templates for either). Codes are never written to logs.
"""
from dataclasses import dataclass

from .config import DEMO_MODE, SMS_PROVIDER


class SmsUnavailable(RuntimeError):
    pass


@dataclass
class Sent:
    shown_code: str | None  # only the demo provider shows the code on screen


def provider() -> str | None:
    if SMS_PROVIDER == "demo":
        return "demo" if DEMO_MODE else None  # never show codes on screen outside demo mode
    return None  # Twilio / MSG91: not connected yet


def send_code(phone: str, code: str) -> Sent:
    """Send a sign-in code to a 10-digit Indian mobile number."""
    name = provider()
    if name == "demo":
        return Sent(shown_code=code)
    raise SmsUnavailable("Text messages are not set up yet.")
