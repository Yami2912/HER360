from typing import Any, Dict, List, Optional
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from database import get_db
from models import CareerProfile, RightsBookmark, RoadmapProgress, SavedRoadmap

router = APIRouter(prefix="/api/career", tags=["Career Persistence (PostgreSQL)"])


# ---------- Pydantic Schemas ----------

class CareerProfileUpsert(BaseModel):
    user_id: int
    summary_text: str
    core_skills: List[str] = Field(default_factory=list)
    software_tools: List[str] = Field(default_factory=list)
    preferred_major_groups: List[str] = Field(default_factory=list)
    work_mode: str = "Remote / Hybrid"
    weekly_hours: int = Field(default=8, ge=1, le=60)


class SaveRoadmapRequest(BaseModel):
    user_id: int
    onet_soc_code: str
    title: str
    hybrid_score: float
    roadmap_data: Any  # Accepts the restart_roadmap list/dict from Feature A


class ProgressUpdateRequest(BaseModel):
    phase_index: int = Field(..., ge=0)
    action_index: int = Field(..., ge=0)
    is_completed: bool


class BookmarkCreateRequest(BaseModel):
    user_id: int
    doc_id: str
    act_name: str
    section: str
    source_url: Optional[str] = None


# ---------- 1. Career Profile Endpoints ----------

@router.post("/profile")
def upsert_career_profile(payload: CareerProfileUpsert, db: Session = Depends(get_db)):
    profile = (
        db.query(CareerProfile)
        .filter(CareerProfile.user_id == payload.user_id)
        .first()
    )
    if profile:
        profile.summary_text = payload.summary_text
        profile.core_skills = payload.core_skills
        profile.software_tools = payload.software_tools
        profile.preferred_major_groups = payload.preferred_major_groups
        profile.work_mode = payload.work_mode
        profile.weekly_hours = payload.weekly_hours
    else:
        profile = CareerProfile(**payload.model_dump())
        db.add(profile)

    db.commit()
    db.refresh(profile)
    return {
        "status": "saved",
        "id": profile.id,
        "user_id": profile.user_id,
        "work_mode": profile.work_mode,
        "weekly_hours": profile.weekly_hours,
        "updated_at": profile.updated_at,
    }


@router.get("/profile/{user_id}")
def get_career_profile(user_id: int, db: Session = Depends(get_db)):
    profile = db.query(CareerProfile).filter(CareerProfile.user_id == user_id).first()
    if not profile:
        raise HTTPException(status_code=404, detail="Career profile not found")
    return {
        "id": profile.id,
        "user_id": profile.user_id,
        "summary_text": profile.summary_text,
        "core_skills": profile.core_skills,
        "software_tools": profile.software_tools,
        "preferred_major_groups": profile.preferred_major_groups,
        "work_mode": profile.work_mode,
        "weekly_hours": profile.weekly_hours,
        "updated_at": profile.updated_at,
    }


# ---------- 2. Saved Roadmaps & Progress Endpoints ----------

@router.post("/roadmaps/save")
def save_roadmap(payload: SaveRoadmapRequest, db: Session = Depends(get_db)):
    roadmap = SavedRoadmap(**payload.model_dump())
    db.add(roadmap)
    db.commit()
    db.refresh(roadmap)
    return {
        "status": "saved",
        "roadmap_id": roadmap.id,
        "user_id": roadmap.user_id,
        "title": roadmap.title,
        "created_at": roadmap.created_at,
    }


@router.get("/roadmaps/{user_id}")
def list_user_roadmaps(user_id: int, db: Session = Depends(get_db)):
    roadmaps = (
        db.query(SavedRoadmap)
        .filter(SavedRoadmap.user_id == user_id)
        .order_by(SavedRoadmap.created_at.desc())
        .all()
    )
    results = []
    for rm in roadmaps:
        progress = [
            {
                "phase_index": p.phase_index,
                "action_index": p.action_index,
                "is_completed": p.is_completed,
                "updated_at": p.updated_at,
            }
            for p in rm.progress_items
        ]
        results.append(
            {
                "roadmap_id": rm.id,
                "user_id": rm.user_id,
                "onet_soc_code": rm.onet_soc_code,
                "title": rm.title,
                "hybrid_score": rm.hybrid_score,
                "roadmap_data": rm.roadmap_data,
                "progress": progress,
                "created_at": rm.created_at,
            }
        )
    return {"user_id": user_id, "count": len(results), "roadmaps": results}


@router.patch("/roadmaps/{roadmap_id}/progress")
def update_roadmap_progress(
    roadmap_id: int, payload: ProgressUpdateRequest, db: Session = Depends(get_db)
):
    roadmap = db.query(SavedRoadmap).filter(SavedRoadmap.id == roadmap_id).first()
    if not roadmap:
        raise HTTPException(status_code=404, detail="Saved roadmap not found")

    step = (
        db.query(RoadmapProgress)
        .filter(
            RoadmapProgress.roadmap_id == roadmap_id,
            RoadmapProgress.phase_index == payload.phase_index,
            RoadmapProgress.action_index == payload.action_index,
        )
        .first()
    )
    if step:
        step.is_completed = payload.is_completed
    else:
        step = RoadmapProgress(
            roadmap_id=roadmap_id,
            phase_index=payload.phase_index,
            action_index=payload.action_index,
            is_completed=payload.is_completed,
        )
        db.add(step)

    db.commit()
    db.refresh(step)
    return {
        "status": "updated",
        "roadmap_id": roadmap_id,
        "phase_index": step.phase_index,
        "action_index": step.action_index,
        "is_completed": step.is_completed,
    }


@router.delete("/roadmaps/{roadmap_id}")
def delete_roadmap(roadmap_id: int, db: Session = Depends(get_db)):
    roadmap = db.query(SavedRoadmap).filter(SavedRoadmap.id == roadmap_id).first()
    if not roadmap:
        raise HTTPException(status_code=404, detail="Saved roadmap not found")
    db.delete(roadmap)
    db.commit()
    return {"status": "deleted", "roadmap_id": roadmap_id}


# ---------- 3. Rights Bookmarks Endpoints (Privacy-Safe) ----------

@router.post("/rights/bookmarks")
def add_rights_bookmark(payload: BookmarkCreateRequest, db: Session = Depends(get_db)):
    existing = (
        db.query(RightsBookmark)
        .filter(
            RightsBookmark.user_id == payload.user_id,
            RightsBookmark.doc_id == payload.doc_id,
        )
        .first()
    )
    if existing:
        return {"status": "already_bookmarked", "bookmark_id": existing.id}

    bookmark = RightsBookmark(**payload.model_dump())
    db.add(bookmark)
    db.commit()
    db.refresh(bookmark)
    return {
        "status": "bookmarked",
        "bookmark_id": bookmark.id,
        "doc_id": bookmark.doc_id,
        "act_name": bookmark.act_name,
        "section": bookmark.section,
    }


@router.get("/rights/bookmarks/{user_id}")
def get_rights_bookmarks(user_id: int, db: Session = Depends(get_db)):
    bookmarks = (
        db.query(RightsBookmark)
        .filter(RightsBookmark.user_id == user_id)
        .order_by(RightsBookmark.created_at.desc())
        .all()
    )
    return {
        "user_id": user_id,
        "count": len(bookmarks),
        "bookmarks": [
            {
                "bookmark_id": b.id,
                "doc_id": b.doc_id,
                "act_name": b.act_name,
                "section": b.section,
                "source_url": b.source_url,
                "created_at": b.created_at,
            }
            for b in bookmarks
        ],
    }