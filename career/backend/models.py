from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func

from database import Base


class CareerProfile(Base):
    __tablename__ = "career_profiles"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, unique=True, index=True, nullable=False)
    summary_text = Column(Text, nullable=False)
    core_skills = Column(JSONB, nullable=False, default=list)
    software_tools = Column(JSONB, nullable=False, default=list)
    preferred_major_groups = Column(JSONB, nullable=False, default=list)
    work_mode = Column(String(50), nullable=False, default="Remote / Hybrid")
    weekly_hours = Column(Integer, nullable=False, default=8)
    updated_at = Column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class SavedRoadmap(Base):
    __tablename__ = "saved_roadmaps"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, index=True, nullable=False)
    onet_soc_code = Column(String(20), nullable=False)
    title = Column(String(255), nullable=False)
    hybrid_score = Column(Float, nullable=False)
    roadmap_data = Column(JSONB, nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    progress_items = relationship(
        "RoadmapProgress",
        back_populates="roadmap",
        cascade="all, delete-orphan",
    )


class RoadmapProgress(Base):
    __tablename__ = "roadmap_progress"
    __table_args__ = (
        UniqueConstraint(
            "roadmap_id", "phase_index", "action_index", name="uq_roadmap_step"
        ),
    )

    id = Column(Integer, primary_key=True, index=True)
    roadmap_id = Column(
        Integer, ForeignKey("saved_roadmaps.id", ondelete="CASCADE"), nullable=False
    )
    phase_index = Column(Integer, nullable=False)
    action_index = Column(Integer, nullable=False)
    is_completed = Column(Boolean, nullable=False, default=False)
    updated_at = Column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    roadmap = relationship("SavedRoadmap", back_populates="progress_items")


class RightsBookmark(Base):
    __tablename__ = "rights_bookmarks"
    __table_args__ = (
        UniqueConstraint("user_id", "doc_id", name="uq_user_rights_bookmark"),
    )

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, index=True, nullable=False)
    doc_id = Column(String(100), nullable=False)
    act_name = Column(String(255), nullable=False)
    section = Column(String(120), nullable=False)
    source_url = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())