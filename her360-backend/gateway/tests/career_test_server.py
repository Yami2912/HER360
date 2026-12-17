"""Career stand-in for TESTS ONLY (the real Career needs internet and large AI models).

Uses Career's REAL saved-data routes (db_routes.py: profile, roadmaps, bookmarks, on PostgreSQL) and Career's REAL
synergy rules (synergy.py: how Healthcare and Finance context changes the pace and track). Only the AI parts
(role matching, rights search, video analysis) are replaced by fixed answers.
Run:  python career_test_server.py <port>     with DATABASE_URL set to a TEST database.
"""
import pathlib
import sys

CAREER = pathlib.Path(__file__).resolve().parents[2] / "career" / "backend"
sys.path.insert(0, str(CAREER))

from fastapi import FastAPI  # noqa: E402

from database import Base, engine  # noqa: E402  (Career's own)
from db_routes import router  # noqa: E402
from schemas import CareerRecommendRequest  # noqa: E402
from synergy import evaluate_career_synergy  # noqa: E402

app = FastAPI()
Base.metadata.create_all(bind=engine)
app.include_router(router)


@app.get("/health")
def health():
    return {"status": "ok", "service": "career-test-stand-in"}


@app.get("/api/career/skills")
def skills():
    return {"core_skills": ["Mathematics", "Writing"], "software_tools": ["Excel", "Python"]}


@app.post("/api/career/recommend")
def recommend(p: CareerRecommendRequest):
    rec = {"onet_soc_code": "15-2051.00", "title": "Data Scientists", "hybrid_score": 0.86,
           "priority_skill_gaps": ["Mathematics", "Systems Analysis"], "top_hot_tech_to_learn": ["Tableau"]}
    syn = evaluate_career_synergy(rec["title"], rec["onet_soc_code"], p.weekly_hours, rec["priority_skill_gaps"],
                                  rec["top_hot_tech_to_learn"], p.cross_module_context)
    return {"model_version": "test-stand-in", "weights": {}, "recommendations": [rec], "synergy": syn}


@app.post("/api/career/rights-assistant")
def rights(body: dict):
    return {"status": "ANSWERED", "confidence_score": 0.8, "answer": "stand-in", "citations": [{"doc_id": "MBA_SEC_5"}]}


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="127.0.0.1", port=int(sys.argv[1]))
