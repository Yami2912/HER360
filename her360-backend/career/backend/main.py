from contextlib import asynccontextmanager
from pathlib import Path
import shutil
import tempfile

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from sentence_transformers import SentenceTransformer

from database import Base, engine
import models  # noqa: F401
from db_routes import router as db_router
from schemas import (
    CareerRecommendRequest,
    CareerRecommendResponse,
    RightsQueryRequest,
    RightsQueryResponse,
)
from services import (
    CareerRecommenderService,
    InterviewCoachService,
    WorkplaceRightsService,
)

services_store = {}


@asynccontextmanager
async def lifespan(app: FastAPI):
    Base.metadata.create_all(bind=engine)
    app.include_router(db_router)
    # Load MiniLM once and share across Feature A and Feature B
    embed_model = SentenceTransformer("all-MiniLM-L6-v2")
    services_store["career"] = CareerRecommenderService(embed_model)
    services_store["rights"] = WorkplaceRightsService(embed_model)
    services_store["coach"] = InterviewCoachService()
    yield
    services_store.clear()


app = FastAPI(
    title="HER360 Career Module API",
    description=(
        "Feature A (Explainable Career Re-entry Recommender), "
        "Feature B (Source-Grounded Workplace Rights Assistant - India), & "
        "Feature C (Multimodal Audio-Visual Interview Coach)"
    ),
    version="2.0.0",
    lifespan=lifespan,
)

# Enable CORS for React / Next.js frontend integration
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health")
def health_check():
    return {
        "status": "ok",
        "occupations_loaded": len(services_store["career"].occ_codes_ordered),
        "legal_provisions_loaded": len(services_store["rights"].corpus_df),
        "multimodal_coach_ready": services_store["coach"].is_ready,
    }


@app.get("/api/career/skills")
def get_available_skills():
    """Returns the 35 valid O*NET core skills for frontend dropdowns/chips."""
    return {"core_skills": services_store["career"].skill_columns}


@app.post("/api/career/recommend", response_model=CareerRecommendResponse)
def recommend_careers(payload: CareerRecommendRequest):
    try:
        return services_store["career"].recommend(
            summary_text=payload.summary_text,
            core_skills=payload.core_skills,
            software_tools=payload.software_tools,
            preferred_major_groups=payload.preferred_major_groups,
            work_mode=payload.work_mode,
            weekly_hours=payload.weekly_hours,
            top_k=payload.top_k,
            cross_module_context=payload.cross_module_context,
        )
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


@app.post("/api/career/rights-assistant", response_model=RightsQueryResponse)
def query_workplace_rights(payload: RightsQueryRequest):
    try:
        return services_store["rights"].ask(query=payload.query, top_k=payload.top_k)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


@app.post("/api/career/analyze-video")
async def analyze_interview_video(
    file: UploadFile = File(..., description="Short .mp4 or .webm webcam response video"),
    target_role: str = Form("Data Analyst"),
    feature_a_skill_match_pct: float = Form(84.0),
    preferred_language: str = Form("auto", description="auto, en, hi, mr, ta, te, bn"),
):
    """Feature C: Analyzes uploaded video across Audio (1D-CNN-BiLSTM), Video (MediaPipe), and Multilingual Fluency (Whisper)."""
    suffix = Path(file.filename or "clip.mp4").suffix or ".mp4"
    tmp_path = None
    try:
        with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
            shutil.copyfileobj(file.file, tmp)
            tmp_path = tmp.name

        return services_store["coach"].analyze_video(
            video_path=tmp_path,
            target_role=target_role,
            feature_a_skill_match_pct=feature_a_skill_match_pct,
            preferred_language=preferred_language,
        )
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))
    finally:
        if tmp_path:
            Path(tmp_path).unlink(missing_ok=True)