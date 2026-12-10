"""Camera guard suite (11 server checks, from the revised report): police data only for a session whose camera
reported "on" in the last 45 seconds, camera alerts with their severities, and one alert per minute per session."""
import time

from app import camera
from tests.helpers import token_key


def _police_paths(kv):
    return ["/police/summary", "/police/cases", "/police/reveals", "/police/copies", f"/police/cases/{kv.ids['a']}"]


def _event(kv, token, kind, score=None):
    return kv.post("/police/camera/event", {"kind": kind, "page": "/police/cases", "score": score}, token, expect=200).json()


def _camera_alerts(kv):
    return [a for a in kv.get("/security/alerts", kv.staff("anita.desai"), expect=200).json() if a["kind"] == "camera"]


def test_police_data_is_refused_without_a_camera_signal(story):
    kavitha = story.staff("kavitha.rao", camera=False)
    for path in _police_paths(story):
        r = story.get(path, kavitha, expect=428)
        assert r.json()["detail"] == "Turn on your camera to see case information."
    story.get("/police/officers", story.staff("prakash.reddy", camera=False), expect=428)


def test_a_heartbeat_opens_police_data(story):
    kavitha = story.staff("kavitha.rao", camera=False)
    r = story.post("/police/camera/heartbeat", {"detector": "ready"}, kavitha, expect=200)
    assert r.json() == {"ok": True, "ttl": 45}
    for path in _police_paths(story):
        story.get(path, kavitha, expect=200)


def test_a_heartbeat_older_than_45_seconds_no_longer_counts(story):
    kavitha = story.staff("kavitha.rao")
    story.get("/police/cases", kavitha, expect=200)
    with camera._lock:
        camera._beats[token_key(kavitha)] = time.monotonic() - 46
    story.get("/police/cases", kavitha, expect=428)


def test_another_browser_needs_its_own_camera(story):
    first = story.staff("kavitha.rao")
    second = story.staff("kavitha.rao", camera=False)
    story.get("/police/cases", first, expect=200)
    story.get("/police/cases", second, expect=428)


def test_camera_lost_stops_data_at_once_and_alerts_medium(story):
    kavitha = story.staff("kavitha.rao")
    assert _event(story, kavitha, "lost") == {"ok": True, "alert": True}
    story.get("/police/cases", kavitha, expect=428)
    (alert,) = _camera_alerts(story)
    assert alert["severity"] == "medium"
    assert alert["detail"] == "Camera went off during a session for Insp. Kavitha Rao (KA-4412). The screen was blanked."


def test_phone_sighting_alerts_high_with_confidence(story):
    kavitha = story.staff("kavitha.rao")
    assert _event(story, kavitha, "phone", 0.87) == {"ok": True, "alert": True}
    story.get("/police/cases", kavitha, expect=200)  # a sighting blanks the screen in the browser; the camera is still on
    (alert,) = _camera_alerts(story)
    assert alert["severity"] == "high" and alert["target"] == "/police/cases"
    assert alert["detail"] == "Phone seen pointing at the screen of Insp. Kavitha Rao (KA-4412). The screen was blanked. Confidence 87%."
    assert alert["actor"]["badge"] == "KA-4412"


def test_repeat_sightings_within_a_minute_raise_one_alert(story):
    kavitha = story.staff("kavitha.rao")
    _event(story, kavitha, "phone", 0.9)
    assert _event(story, kavitha, "phone", 0.95) == {"ok": True, "alert": False}
    assert _event(story, kavitha, "phone", 0.97) == {"ok": True, "alert": False}
    assert len(_camera_alerts(story)) == 1


def test_another_session_gets_its_own_alert(story):
    first = story.staff("kavitha.rao")
    second = story.staff("kavitha.rao")
    _event(story, first, "phone", 0.9)
    assert _event(story, second, "phone", 0.9)["alert"] is True
    assert len(_camera_alerts(story)) == 2


def test_camera_denied_or_missing_alerts_low(story):
    meena = story.staff("meena.iyer", camera=False)
    rohit = story.staff("rohit.sharma", camera=False)
    _event(story, meena, "denied")
    _event(story, rohit, "no_camera")
    details = {a["detail"]: a["severity"] for a in _camera_alerts(story)}
    assert details == {
        "SI Meena Iyer (KA-4518) did not allow the camera. No case information was shown.": "low",
        "No camera found for SI Rohit Sharma (KA-4630). No case information was shown.": "low",
    }


def test_survivors_and_security_cannot_send_camera_signals(story):
    for token in (story.survivor(), story.staff("anita.desai")):
        story.post("/police/camera/heartbeat", {"detector": "ready"}, token, expect=403)
        story.post("/police/camera/event", {"kind": "phone", "score": 0.9}, token, expect=403)


def test_security_and_survivors_are_never_asked_for_a_camera(story):
    story.get("/security/summary", story.staff("anita.desai"), expect=200)
    story.get("/survivor/complaints", story.survivor(), expect=200)
