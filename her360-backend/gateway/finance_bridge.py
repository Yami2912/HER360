"""Finance through the gateway: /finance/...

Finance's own routes take a profile number or document number from the URL and do not check who is asking. Here the
app never sends those numbers: "me" routes fill in the logged-in user's own Finance profile, and a document can only
be opened by the account that uploaded it. Finance itself is unchanged.

  POST /finance/me/profile                       create (or replace) my Finance profile; age comes from my account
  GET  /finance/me/recommendations               schemes ranked for me
  POST /finance/me/documents                     upload a document (multipart, field "file")
  GET  /finance/me/documents/{id}                one of MY documents
  POST /finance/me/documents/{id}/flags/{fid}/resolve
  POST /finance/me/readiness/evaluate            my readiness for selected schemes
  GET  /finance/me/readiness-report
  GET  /finance/me/coordinator                   Finance's Coordinator result (uses Career's signals)
  GET  /finance/opportunities                    the scheme catalogue (same for everyone)
"""
from typing import Optional

from fastapi import APIRouter, Body, Depends, File, HTTPException, Request, UploadFile

from gateway import links
from gateway.accounts import age_from_dob, current_user, engine, users
from gateway.cross_module import career_coordinator
from gateway.services import call, finance_adapter, ok_or_raise
from sqlalchemy import select

router = APIRouter(prefix="/finance", tags=["finance (via gateway)"])


def _profile(uid):
    pid = links.latest(uid, "finance_profile")
    if pid is None:
        raise HTTPException(404, "no Finance profile yet: create it with POST /finance/me/profile")
    return pid


@router.get("/opportunities")
def opportunities(request: Request, uid: str = Depends(current_user)):
    return ok_or_raise(*call("finance", "GET", "/api/opportunities", params=dict(request.query_params)))


@router.post("/me/profile")
def create_profile(body: dict = Body(...), uid: str = Depends(current_user)):
    """Finance has no 'edit profile' route, so saving again creates a new profile and that one becomes mine."""
    body = dict(body)
    if "age" not in body:
        with engine.begin() as c:
            acc = c.execute(select(users).where(users.c.id == uid)).first()
        body["age"] = age_from_dob(acc.date_of_birth) if acc else None
    body.setdefault("profile_name", uid)
    out = ok_or_raise(*call("finance", "POST", "/api/profiles", json=body))
    links.add(uid, "finance_profile", out["profile_id"])
    return out


@router.get("/me/profile")
def my_profile(uid: str = Depends(current_user)):
    return {"user_id": uid, "finance_profile_id": int(_profile(uid))}


@router.get("/me/recommendations")
def recommendations(request: Request, uid: str = Depends(current_user)):
    return ok_or_raise(*call("finance", "GET", f"/api/recommendations/{_profile(uid)}", params=dict(request.query_params)))


@router.post("/me/documents")
async def upload_document(file: UploadFile = File(...), uid: str = Depends(current_user)):
    content = await file.read()
    out = ok_or_raise(*call("finance", "POST", f"/api/profiles/{_profile(uid)}/documents",
                            files={"file": (file.filename, content, file.content_type or "application/octet-stream")}))
    doc_id = out.get("document_id") or out.get("id") or (out.get("document") or {}).get("id")
    if doc_id is not None:
        links.add(uid, "finance_document", doc_id)
    return out


def _my_document(uid, document_id):
    if not links.owns(uid, "finance_document", document_id):
        raise HTTPException(404, "document not found")


@router.get("/me/documents/{document_id}")
def get_document(document_id: int, uid: str = Depends(current_user)):
    _my_document(uid, document_id)
    return ok_or_raise(*call("finance", "GET", f"/api/documents/{document_id}"))


@router.post("/me/documents/{document_id}/flags/{flag_id}/resolve")
def resolve_flag(document_id: int, flag_id: int, body: Optional[dict] = Body(default=None), uid: str = Depends(current_user)):
    _my_document(uid, document_id)
    return ok_or_raise(*call("finance", "POST", f"/api/documents/{document_id}/flags/{flag_id}/resolve", json=body or {}))


@router.post("/me/readiness/evaluate")
def readiness_evaluate(body: dict = Body(default={}), uid: str = Depends(current_user)):
    return ok_or_raise(*call("finance", "POST", f"/api/profiles/{_profile(uid)}/readiness/evaluate", json=body))


@router.get("/me/readiness-report")
def readiness_report(request: Request, uid: str = Depends(current_user)):
    return ok_or_raise(*call("finance", "GET", f"/api/profiles/{_profile(uid)}/readiness-report",
                             params=dict(request.query_params)))


def finance_coordinator(uid):
    """Finance's Coordinator result for this user, or None if she has no Finance profile yet."""
    pid = links.latest(uid, "finance_profile")
    if pid is None:
        return None
    s, recs = call("finance", "GET", f"/api/recommendations/{pid}")
    s2, ready = call("finance", "GET", f"/api/profiles/{pid}/readiness-report")
    out = finance_adapter.to_coordinator_format(recommendations_result=recs if s < 400 else None,
                                                readiness_result=ready if s2 < 400 else None,
                                                career_context=links.get_output(uid, "career_coordinator")
                                                or career_coordinator(uid))
    links.save_output(uid, "finance_coordinator", out)
    return out


@router.get("/me/coordinator")
def coordinator(uid: str = Depends(current_user)):
    out = finance_coordinator(uid)
    if out is None:
        raise HTTPException(404, "no Finance profile yet")
    return out
