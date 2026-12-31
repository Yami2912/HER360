"""
HER360 Safety API: FastAPI router (v1). Every route is under /safety and returns the shared HER360 envelope.

The team backend adds it with two lines:
    from safety.backend.safety_api import router
    app.include_router(router)
Run alone for the demo (from the repo root):  uvicorn safety.backend.safety_app:app --reload

Storage: walks live in memory for the demo; the team backend will persist them in PostgreSQL.
Sending: DEMO mode uses the stub notifier (prints and stores messages). Real emergency numbers are never messaged.
"""
from __future__ import annotations

import os
import pathlib
from typing import Dict, Optional

import numpy as np
from fastapi import APIRouter, Body, File, Form, Query, UploadFile
from fastapi.responses import HTMLResponse

from .auto_trip import AutoTrips
from .drivers import EmergencyNumberBlocked, StubNotifier, is_emergency_number
from .help_content import HELPLINES, REPORT_GUIDES, f4_takedown_notice, f4_triage, image_abuse_steps, report_steps
from .live import LiveDetector, match_help_words
from .schemas import (
    AutoModeRequest,
    ContactsRequest,
    GeoFix,
    ImageAbuseTriageRequest,
    PinRequest,
    SosRequest,
    SpeechRequest,
    TakedownNoticeRequest,
    Warning_,
    WalkStartRequest,
    envelope,
)
from .scorer import AudioScorer, ModelNotLoaded, decode_audio
from .walk import SafetyService, walk_view

router = APIRouter(prefix="/safety", tags=["safety"])

NOTIFIER = StubNotifier()
_scorer: Optional[AudioScorer] = None
_scorer_error: Optional[str] = None


_live: Optional[LiveDetector] = None
TAILS: Dict[str, np.ndarray] = {}      # last 0.5 s of each walk's previous audio chunk (in memory, never saved)
TAIL_S = 0.5
BG_MAX_S = 600                         # background calibration uses at most 10 minutes (spread over a longer file)


def get_scorer() -> Optional[AudioScorer]:
    global _scorer, _scorer_error
    if _scorer is None and _scorer_error is None:
        try:
            _scorer = AudioScorer()
        except (ModelNotLoaded, FileNotFoundError) as e:
            _scorer_error = str(e)
    return _scorer


def get_live() -> Optional[LiveDetector]:
    global _live
    sc = get_scorer()
    if sc is not None and (_live is None or _live.scorer is not sc):
        _live = LiveDetector(sc)
    return _live if sc is not None else None


def reset(model_dir: Optional[str] = None, clock=None) -> SafetyService:
    """Used by tests and the demo to start clean (optionally with another model folder or a fake clock)."""
    global _scorer, _scorer_error, SERVICE, _live
    _scorer, _scorer_error, _live = None, None, None
    TAILS.clear(); AUTO.guards.clear()
    if model_dir:
        os.environ["HER360_SAFETY_MODEL_DIR"] = model_dir
    NOTIFIER.outbox.clear(); NOTIFIER.messages.clear(); CONTACTS.clear()
    sc = get_scorer()
    kw = {"clock": clock} if clock else {}
    SERVICE = SafetyService(NOTIFIER, rule=sc.rule if sc else None, **kw)
    return SERVICE


SERVICE = SafetyService(NOTIFIER)
AUTO = AutoTrips(lambda: SERVICE)
CONTACTS: dict = {}          # user_id -> saved trusted contacts (memory for the demo; PostgreSQL in the team backend)


def _walk_env(w, feature="safety_walk", warnings=None, extra=None):
    res = walk_view(w, SERVICE)
    if extra and not w.silent_alert:
        res = {**res, **extra}
    return envelope(feature, "success", "sufficient", res, warnings, user_id=w.user_id)


def _not_found(walk_id: str):
    return envelope("safety_walk", "error", "not_applicable", {"walk_id": walk_id},
                    [Warning_(code="WALK_NOT_FOUND", message="No walk with this id.")])


@router.get("/health")
def health():
    sc = get_scorer()
    return {"status": "ok", "audio_model_loaded": sc is not None,
            "audio_model": sc.info() if sc else None, "audio_model_error": _scorer_error,
            "notifier": NOTIFIER.name, "demo_mode": NOTIFIER.name == "stub"}


@router.post("/audio/score")
async def score_audio(file: UploadFile = File(...)):
    """Score one audio file (wav/flac/ogg). Returns per-window danger scores and whether the calibrated alarm rule
    would fire. The audio is not stored."""
    sc = get_scorer()
    if sc is None:
        return envelope("safety_audio", "error", "not_applicable", {},
                        [Warning_(code="MODEL_NOT_LOADED", message="Audio model not available on the server.")])
    try:
        scores = sc.score_bytes(await file.read())
    except Exception:
        return envelope("safety_audio", "error", "insufficient", {},
                        [Warning_(code="AUDIO_UNREADABLE", message="Could not read the audio file.")])
    from safety.ml.alarm import alarm_times
    from safety.ml.audio_features import HOP_S, WIN_S
    alarms = alarm_times(scores, sc.rule)
    dur = (len(scores) - 1) * HOP_S + WIN_S
    warnings = [Warning_(code="DETECTOR_NOT_PROOF", message="Sound-based detection can miss danger and can raise "
                                                            "false alarms; it is one signal, not proof.")]
    if dur < 3:
        warnings.append(Warning_(code="SHORT_AUDIO", message="Under 3 s of audio: the vote rule may not be able to fire."))
    return envelope("safety_audio", "success", "sufficient" if dur >= 3 else "limited", {
        "window_scores": [round(s, 4) for s in scores], "alarm_times_s": alarms, "would_alert": bool(alarms),
        "duration_s": round(dur, 2), **sc.info()}, warnings)


def _contacts_for(user_id: str, given):
    return list(given) if given else list(CONTACTS.get(user_id, []))


AUTO.contacts_for = lambda uid: _contacts_for(uid, None)
AUTO.can_listen = lambda: get_scorer() is not None


def _no_contacts(feature: str, user_id: str):
    return envelope(feature, "insufficient_data", "insufficient", {}, [Warning_(
        code="NO_CONTACTS", message="Add at least one trusted contact first (PUT /safety/contacts/{user_id}).")], user_id)


@router.put("/contacts/{user_id}")
def save_contacts(user_id: str, req: ContactsRequest):
    """Save her trusted contacts (max 5). Emergency numbers are refused: the app opens the dialler for those."""
    bad = [c.name for c in req.contacts if is_emergency_number(c.phone)]
    if bad:
        return envelope("safety_contacts", "error", "not_applicable", {}, [Warning_(
            code="EMERGENCY_NUMBER_NOT_A_CONTACT", message="112/100/181 and other emergency numbers cannot be saved as "
                                                           "contacts; HER360 opens the dialler for them instead.")], user_id)
    CONTACTS[user_id] = list(req.contacts)
    return envelope("safety_contacts", "success", "sufficient", {"count": len(req.contacts),
                    "contacts": [c.model_dump() for c in req.contacts]}, user_id=user_id)


@router.get("/contacts/{user_id}")
def get_contacts(user_id: str):
    cs = CONTACTS.get(user_id, [])
    return envelope("safety_contacts", "success" if cs else "insufficient_data", "sufficient" if cs else "insufficient",
                    {"count": len(cs), "contacts": [c.model_dump() for c in cs]}, user_id=user_id)


@router.post("/walk/start")
def walk_start(req: WalkStartRequest):
    sc = get_scorer()
    contacts = _contacts_for(req.user_id, req.contacts)
    if not contacts:
        return _no_contacts("safety_walk", req.user_id)
    try:
        w = SERVICE.start_walk(req.user_id, req.destination_label, req.eta_minutes, contacts, req.start_fix,
                               listen_audio=req.listen_audio and sc is not None, display_name=req.display_name,
                               safety_pin=req.safety_pin, duress_pin=req.duress_pin,
                               checkin_every_min=req.checkin_every_min, destination_fix=req.destination_fix)
    except ValueError as e:
        return envelope("safety_walk", "error", "not_applicable", {}, [Warning_(code="BAD_PIN_SETUP", message=str(e))],
                        req.user_id)
    warnings = [] if (sc or not req.listen_audio) else [
        Warning_(code="AUDIO_OFF", message="Sound detection is unavailable; the walk uses the arrival check only.")]
    return _walk_env(w, warnings=warnings)


# ---------- automatic mode: she sets it up once, trips start and end by themselves ----------
def _auto_env(user_id: str, warnings=None):
    g = AUTO.guards.get(user_id)
    w = AUTO.trip(g) if g else None
    return envelope("safety_auto", "success", "sufficient", {
        "automatic": g is not None, "travelling": w is not None,
        "listen": bool(w and w.state == "active" and w.listen_audio),      # the phone keeps the microphone off otherwise
        "safe_places": len(g.safe_places) if g else 0, "pin_required": bool(g and g.pin_hash),
        "walk": walk_view(w, SERVICE) if w else None}, warnings, user_id)


@router.put("/auto/{user_id}")
def auto_on(user_id: str, req: AutoModeRequest):
    """One-time setup. After this the phone only sends its location; walks start and end by themselves."""
    if not _contacts_for(user_id, None):
        return _no_contacts("safety_auto", user_id)
    try:
        AUTO.turn_on(user_id, req.display_name, req.safe_places, req.safety_pin, req.duress_pin, req.checkin_every_min)
    except ValueError as e:
        code = "AUTO_ALREADY_ON" if user_id in AUTO.guards else "BAD_PIN_SETUP"
        return envelope("safety_auto", "error", "not_applicable", {}, [Warning_(code=code, message=str(e))], user_id)
    return _auto_env(user_id)


@router.get("/auto/{user_id}")
def auto_status(user_id: str):
    return _auto_env(user_id)


@router.post("/auto/{user_id}/location")
def auto_location(user_id: str, fix: GeoFix):
    """The phone's background location. Starts a walk when she travels, ends it when she is back or settled."""
    g = AUTO.guards.get(user_id)
    if g is None:
        return _auto_env(user_id, [Warning_(code="AUTO_OFF", message="Automatic mode is off. Send the setup again.")])
    AUTO.on_fix(g, fix)
    return _auto_env(user_id)


@router.post("/auto/{user_id}/off")
def auto_off(user_id: str, body: Optional[PinRequest] = Body(default=None)):
    """Turn automatic mode off. Needs her safety PIN if she set one, so nobody else can switch it off."""
    if not AUTO.turn_off(user_id, _pin(body)):
        return _auto_env(user_id, [Warning_(code="PIN_WRONG", message="That PIN did not match.")])
    return _auto_env(user_id)


@router.get("/walk/{walk_id}")
def walk_status(walk_id: str):
    try:
        return _walk_env(SERVICE.tick(walk_id))
    except KeyError:
        return _not_found(walk_id)


@router.post("/walk/{walk_id}/audio")
async def walk_audio(walk_id: str, file: UploadFile = File(...)):
    """Phone or demo client sends the latest few seconds of audio; it is scored and dropped."""
    try:
        w = SERVICE.get(walk_id)
    except KeyError:
        return _not_found(walk_id)
    live = get_live()
    if live is None or not w.listen_audio:
        return _walk_env(SERVICE.tick(walk_id), warnings=[Warning_(code="AUDIO_OFF", message="Sound detection is off.")])
    try:
        chunk = decode_audio(await file.read())
    except Exception:
        return _walk_env(SERVICE.tick(walk_id), warnings=[Warning_(code="AUDIO_UNREADABLE", message="Could not read audio.")])
    # short chunks (the live page sends 1 s): prepend the previous 0.5 s so windows keep a 0.5 s hop across chunks
    y = np.concatenate([TAILS.get(walk_id, np.zeros(0, np.float32)), chunk]) if len(chunk) < 3 * 16000 else chunk
    TAILS[walk_id] = chunk[-int(TAIL_S * 16000):]
    r = live.score(w.user_id, y)
    w.rule = live.profile(w.user_id).rule
    w = SERVICE.add_scores(walk_id, r["combined"].tolist())
    return _walk_env(w, extra={"live": _peak(r, w.rule)})


def _peak(r: Dict, rule) -> Dict:
    return {**{k: (round(v, 3) if isinstance(v, float) else v) for k, v in r["peak"].items()},
            "threshold": round(rule.threshold, 3), "vote": f"{rule.k}/{rule.n}"}


@router.post("/walk/{walk_id}/speech")
def walk_speech(walk_id: str, req: SpeechRequest):
    """What the phone's speech recogniser heard. A help word ("help", "bachao", "chhodo", ...) starts the countdown."""
    try:
        SERVICE.get(walk_id)
    except KeyError:
        return _not_found(walk_id)
    phrase = match_help_words(req.text)
    w = SERVICE.help_word(walk_id, phrase) if phrase else SERVICE.tick(walk_id)
    return _walk_env(w)             # never echo which word: the screen must not say why a countdown started


# ---------- personal calibration (background + her own screams) and practice scoring ----------
def _no_live(user_id: str = None):
    return envelope("safety_personal", "error", "not_applicable", {}, [Warning_(
        code="MODEL_NOT_LOADED", message=f"No detector loaded: {_scorer_error or 'copy the notebook export into safety/models/'}")],
        user_id)


@router.post("/personal/{user_id}/background")
async def personal_background(user_id: str, file: UploadFile = File(...)):
    """30-120 s of the place she is in, with no screaming. Sets her alarm threshold just above it."""
    live = get_live()
    if live is None:
        return _no_live(user_id)
    try:
        y = decode_audio(await file.read())
    except Exception as e:
        return envelope("safety_personal", "error", "not_applicable", {}, [Warning_(code="AUDIO_UNREADABLE",
                        message=str(e)[:200])], user_id)
    if len(y) > BG_MAX_S * 16000:        # long recordings (a whole walk): 20 evenly spread 30-s slices = 10 minutes
        n, step = 30 * 16000, len(y) // 20
        y = np.concatenate([y[i:i + n] for i in range(0, len(y) - n + 1, step)][:20])
    if len(y) < 10 * 16000:
        return envelope("safety_personal", "insufficient_data", "insufficient", {}, [Warning_(
            code="TOO_SHORT", message="Record at least 10 seconds of background (30-60 s is better).")], user_id)
    return envelope("safety_personal", "success", "sufficient", live.calibrate_background(user_id, y), user_id=user_id)


@router.post("/personal/{user_id}/scream")
async def personal_scream(user_id: str, file: UploadFile = File(...)):
    """One recording of her scream (1-5 s). Repeat 3-5 times."""
    live = get_live()
    if live is None:
        return _no_live(user_id)
    res = live.enroll_scream(user_id, decode_audio(await file.read()))
    return envelope("safety_personal", "success", "sufficient", res, user_id=user_id)


@router.get("/personal/{user_id}")
def personal_get(user_id: str):
    live = get_live()
    return _no_live(user_id) if live is None else envelope("safety_personal", "success", "sufficient",
                                                            live.profile(user_id).to_dict(), user_id=user_id)


@router.delete("/personal/{user_id}")
def personal_reset(user_id: str):
    live = get_live()
    return _no_live(user_id) if live is None else envelope("safety_personal", "success", "sufficient",
                                                            live.reset(user_id), user_id=user_id)


@router.post("/live/score")
async def live_score(user_id: str = Form(...), file: UploadFile = File(...)):
    """Practice mode: scores a chunk without a walk (for the live meter while rehearsing)."""
    live = get_live()
    if live is None:
        return _no_live(user_id)
    chunk = decode_audio(await file.read())
    key = "practice:" + user_id                      # keep the 0.5 s overlap between practice chunks too
    y = np.concatenate([TAILS.get(key, np.zeros(0, np.float32)), chunk]) if len(chunk) < 3 * 16000 else chunk
    TAILS[key] = chunk[-int(TAIL_S * 16000):]
    r = live.score(user_id, y)
    rule = live.profile(user_id).rule
    return envelope("safety_live", "success", "sufficient", {**_peak(r, rule),
                    "would_alarm": int((r["combined"] >= rule.threshold).sum()) >= rule.k}, user_id=user_id)


@router.get("/demo", response_class=HTMLResponse)
def demo_page():
    """Live demo page: microphone -> backend every second; help words via the browser's speech recogniser."""
    return (pathlib.Path(__file__).parent / "demo_web" / "index.html").read_text(encoding="utf-8")


@router.get("/demo/outbox")
def demo_outbox():
    """DEMO ONLY: the messages the stub notifier 'sent' (nothing leaves this machine)."""
    return envelope("safety_demo_outbox", "success", "not_applicable", {"messages": list(NOTIFIER.messages[-10:])})


@router.post("/walk/{walk_id}/location")
def walk_location(walk_id: str, fix: GeoFix):
    try:
        return _walk_env(SERVICE.update_location(walk_id, fix))
    except KeyError:
        return _not_found(walk_id)


def _pin(body: Optional[PinRequest]) -> Optional[str]:
    return body.pin if body else None


def _pin_env(w, before_tries: int):
    """Same envelope; adds PIN_WRONG only when a wrong PIN was just entered (never reveals duress)."""
    warn = [Warning_(code="PIN_WRONG", message="That PIN did not match.")] if w.pin_tries > before_tries else None
    return _walk_env(w, warnings=warn)


@router.post("/walk/{walk_id}/cancel")
def walk_cancel(walk_id: str, body: Optional[PinRequest] = Body(default=None)):
    """Cancel a countdown ("I'm fine"). If she set a PIN, send it; her duress PIN looks the same but alerts contacts."""
    try:
        tries = SERVICE.get(walk_id).pin_tries
        return _pin_env(SERVICE.cancel_countdown(walk_id, _pin(body)), tries)
    except KeyError:
        return _not_found(walk_id)


@router.post("/walk/{walk_id}/checkin")
def walk_checkin(walk_id: str, body: Optional[PinRequest] = Body(default=None)):
    """Answer a silent check-in ("I'm OK")."""
    try:
        tries = SERVICE.get(walk_id).pin_tries
        return _pin_env(SERVICE.checkin_ok(walk_id, _pin(body)), tries)
    except KeyError:
        return _not_found(walk_id)


@router.post("/walk/{walk_id}/arrived")
def walk_arrived(walk_id: str, body: Optional[PinRequest] = Body(default=None)):
    try:
        w = SERVICE.get(walk_id)
        before = w.state
        w = SERVICE.arrived(walk_id, _pin(body))
        if w.state == before and not w.silent_alert and w.pin_hash and before != "ended":
            return _walk_env(w, warnings=[Warning_(code="PIN_WRONG", message="That PIN did not match.")])
        return _walk_env(w)
    except KeyError:
        return _not_found(walk_id)


@router.post("/walk/{walk_id}/sos")
def walk_sos(walk_id: str):
    try:
        return _walk_env(SERVICE.sos(walk_id), feature="safety_sos")
    except KeyError:
        return _not_found(walk_id)
    except EmergencyNumberBlocked as e:
        return envelope("safety_sos", "error", "not_applicable", {}, [Warning_(code="EMERGENCY_NUMBER_BLOCKED", message=str(e))])


@router.post("/sos")
def sos(req: SosRequest):
    contacts = _contacts_for(req.user_id, req.contacts)
    if not contacts:
        return _no_contacts("safety_sos", req.user_id)
    try:
        w = SERVICE.sos_now(req.user_id, contacts, req.fix, display_name=req.display_name)
    except EmergencyNumberBlocked as e:
        return envelope("safety_sos", "error", "not_applicable", {},
                        [Warning_(code="EMERGENCY_NUMBER_BLOCKED", message=str(e))], user_id=req.user_id)
    return _walk_env(w, feature="safety_sos")


@router.get("/help/image-abuse")
def help_image_abuse(age: Optional[int] = Query(default=None, ge=10, le=100)):
    return envelope("safety_image_abuse_help", "success", "not_applicable", image_abuse_steps(age),
                    [Warning_(code="NEEDS_EXPERT_REVIEW", message="Draft guidance; to be reviewed by a legal expert.")])
@router.post("/f4/triage")
def f4_image_abuse_triage(req: ImageAbuseTriageRequest):
    """F4 Pillar 1: Situation-aware triage, StopNCII 18+ eligibility check, IT Rules 2026 timelines & platform links."""
    res = f4_triage(
        age=req.age,
        situation=req.situation,
        platform=req.platform,
        has_original_copy=req.has_original_copy,
    )
    return envelope(
        "safety_image_abuse_triage",
        "success",
        "not_applicable",
        res,
        [Warning_(code="NEEDS_EXPERT_REVIEW", message="Draft guidance; to be reviewed by a legal expert.")],
    )


@router.post("/f4/takedown-notice")
def f4_image_abuse_takedown_notice(req: TakedownNoticeRequest):
    """F4 Pillar 2: Ready-to-send 2-hour takedown notice draft + NCRP evidence checklist (zero image uploads)."""
    res = f4_takedown_notice(
        platform=req.platform,
        situation=req.situation,
        offending_url_or_handle=req.offending_url_or_handle,
        age=req.age,
        incident_date=req.incident_date,
        complainant_label=req.complainant_label,
    )
    return envelope(
        "safety_image_abuse_notice",
        "success",
        "not_applicable",
        res,
        [Warning_(code="NEEDS_EXPERT_REVIEW", message="Draft legal notice template; verify before formal submission.")],
    )

@router.get("/help/report")
def help_report(situation: Optional[str] = Query(default=None), age: Optional[int] = Query(default=None, ge=10, le=100)):
    """F5: what to do and where to report. Without `situation`, lists the situations to choose from."""
    if situation is None:
        return envelope("safety_report_help", "success", "not_applicable", {
            "situations": [{"key": k, "title": v["title"]} for k, v in REPORT_GUIDES.items()]})
    try:
        res = report_steps(situation, age)
    except KeyError:
        return envelope("safety_report_help", "error", "not_applicable", {"situations": list(REPORT_GUIDES)},
                        [Warning_(code="UNKNOWN_SITUATION", message="Pick one of the listed situations.")])
    return envelope("safety_report_help", "success", "not_applicable", res,
                    [Warning_(code="NEEDS_EXPERT_REVIEW", message="Draft guidance; to be reviewed by a legal expert.")])


@router.get("/helplines")
def helplines():
    return envelope("safety_helplines", "success", "not_applicable", {"helplines": HELPLINES},
                    [Warning_(code="VERIFY_NUMBERS", message="Numbers checked Dec 2026; verify before release.")])


@router.get("/context/{user_id}")
def context(user_id: str):
    """Coarse signal for other modules (see integration/safety_coordinator_adapter.py)."""
    ctx = SERVICE.safety_context(user_id)
    if ctx.get("status") == "paused":
        return envelope("safety_context", "paused", "not_applicable", {}, [Warning_(code="PAUSED", message="Paused.")], user_id)
    return envelope("safety_context", "success", "limited", {k: v for k, v in ctx.items() if k != "status"},
                    [Warning_(code="COMMUTE_RISK_PENDING", message="Area risk (F3) not built yet.")], user_id)
