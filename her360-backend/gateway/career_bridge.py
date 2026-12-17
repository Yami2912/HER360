"""Career through the gateway: /career/...

Career's saved-data routes take a whole-number user_id from the request and do not check who is asking. Here the app
never sends it: the gateway gives every account one Career number (gateway/links.py) and fills it in. Career itself is
unchanged.

  GET  /career/skills
  POST /career/recommend            career matches; Healthcare + Finance context is added automatically
  POST /career/rights-assistant     workplace-rights question
  POST /career/analyze-video        interview video (multipart: file, target_role, feature_a_skill_match_pct, preferred_language)
  POST /career/me/profile    GET /career/me/profile
  POST /career/me/roadmaps   GET /career/me/roadmaps   PATCH /career/me/roadmaps/{id}/progress   DELETE /career/me/roadmaps/{id}
  POST /career/me/bookmarks  GET /career/me/bookmarks
  GET  /career/me/coordinator       Career's Coordinator result
"""
from fastapi import APIRouter, Body, Depends, File, Form, HTTPException, UploadFile

from gateway import links
from gateway.accounts import current_user
from gateway.cross_module import career_context, career_coordinator
from gateway.services import call, ok_or_raise

router = APIRouter(prefix="/career", tags=["career (via gateway)"])


@router.get("/skills")
def skills(uid: str = Depends(current_user)):
    return ok_or_raise(*call("career", "GET", "/api/career/skills"))


@router.post("/recommend")
def recommend(body: dict = Body(...), uid: str = Depends(current_user)):
    body = dict(body)
    if body.get("cross_module_context") is None:          # the app may send its own; otherwise it comes from the modules
        body["cross_module_context"] = career_context(uid)
    out = ok_or_raise(*call("career", "POST", "/api/career/recommend", json=body))
    links.save_output(uid, "career_recommend", out)
    return {**out, "cross_module_context_used": body["cross_module_context"], "coordinator": career_coordinator(uid)}


@router.post("/rights-assistant")
def rights(body: dict = Body(...), uid: str = Depends(current_user)):
    out = ok_or_raise(*call("career", "POST", "/api/career/rights-assistant", json=body))
    links.save_output(uid, "career_rights", out)
    career_coordinator(uid)
    return out


@router.post("/analyze-video")
async def analyze_video(file: UploadFile = File(...), target_role: str = Form("Data Analyst"),
                        feature_a_skill_match_pct: float = Form(84.0), preferred_language: str = Form("auto"),
                        uid: str = Depends(current_user)):
    content = await file.read()
    out = ok_or_raise(*call("career", "POST", "/api/career/analyze-video", timeout=600,
                            files={"file": (file.filename, content, file.content_type or "video/mp4")},
                            data={"target_role": target_role, "feature_a_skill_match_pct": str(feature_a_skill_match_pct),
                                  "preferred_language": preferred_language}))
    links.save_output(uid, "career_video", out)
    career_coordinator(uid)
    return out


# ---------- saved data: the gateway fills in this account's Career number ----------
@router.post("/me/profile")
def save_profile(body: dict = Body(...), uid: str = Depends(current_user)):
    return ok_or_raise(*call("career", "POST", "/api/career/profile", json={**body, "user_id": links.career_number(uid)}))


@router.get("/me/profile")
def get_profile(uid: str = Depends(current_user)):
    return ok_or_raise(*call("career", "GET", f"/api/career/profile/{links.career_number(uid)}"))


@router.post("/me/roadmaps")
def save_roadmap(body: dict = Body(...), uid: str = Depends(current_user)):
    return ok_or_raise(*call("career", "POST", "/api/career/roadmaps/save", json={**body, "user_id": links.career_number(uid)}))


@router.get("/me/roadmaps")
def list_roadmaps(uid: str = Depends(current_user)):
    return ok_or_raise(*call("career", "GET", f"/api/career/roadmaps/{links.career_number(uid)}"))


def _my_roadmap(uid, roadmap_id):
    mine = list_roadmaps(uid).get("roadmaps") or []
    if roadmap_id not in {r.get("id") or r.get("roadmap_id") for r in mine}:
        raise HTTPException(404, "roadmap not found")


@router.patch("/me/roadmaps/{roadmap_id}/progress")
def roadmap_progress(roadmap_id: int, body: dict = Body(...), uid: str = Depends(current_user)):
    _my_roadmap(uid, roadmap_id)
    return ok_or_raise(*call("career", "PATCH", f"/api/career/roadmaps/{roadmap_id}/progress", json=body))


@router.delete("/me/roadmaps/{roadmap_id}")
def delete_roadmap(roadmap_id: int, uid: str = Depends(current_user)):
    _my_roadmap(uid, roadmap_id)
    return ok_or_raise(*call("career", "DELETE", f"/api/career/roadmaps/{roadmap_id}"))


@router.post("/me/bookmarks")
def save_bookmark(body: dict = Body(...), uid: str = Depends(current_user)):
    return ok_or_raise(*call("career", "POST", "/api/career/rights/bookmarks", json={**body, "user_id": links.career_number(uid)}))


@router.get("/me/bookmarks")
def list_bookmarks(uid: str = Depends(current_user)):
    return ok_or_raise(*call("career", "GET", f"/api/career/rights/bookmarks/{links.career_number(uid)}"))


@router.get("/me/coordinator")
def coordinator(uid: str = Depends(current_user)):
    out = career_coordinator(uid)
    if out is None:
        raise HTTPException(404, "no Career results yet: use /career/recommend, /career/rights-assistant or /career/analyze-video")
    return out
